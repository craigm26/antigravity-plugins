"""Mocked unit tests for microduck-bringup. No robot, no network, no sim.

    python3 -m unittest discover -s plugins/microduck/skills/microduck-bringup/tests -v

Socket tests run an in-process fake robotd (scripts/fake_robotd.py) and are skipped where
Python has no AF_UNIX. Transport tests for duckctl/ssh mock `subprocess.run`.
"""

from __future__ import annotations

import argparse
import contextlib
import io
import json
import math
import os
import pathlib
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

SCRIPTS = pathlib.Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import bringup_check as bc  # noqa: E402
import duck_rpc as dr  # noqa: E402
import fake_robotd as fr  # noqa: E402
import hello_duck as hd  # noqa: E402

HAS_UNIX = hasattr(socket, "AF_UNIX")
_REAL_SLEEP = time.sleep


def healthy(**over):
    h = {
        "healthy": True,
        "battery": {"volts": 7.7, "percent": 68.8},
        "motors": {"hottest": "left_knee", "max_c": 40.0, "mean_c": 34.0},
        "control_loop": {"target_hz": 50.0, "achieved_hz": 49.9, "ticks": 10, "missed": 0,
                         "last_tick_age_ms": 2},
        "bus": {"consecutive_errors": 0, "startup_failures": 0},
        "imu": {"ready": True, "stale_blocks": 0},
    }
    h.update(over)
    return h


class ConstantsTest(unittest.TestCase):

    def test_tables_agree(self):
        self.assertEqual(len(dr.JOINT_NAMES), dr.NUM_JOINTS)
        self.assertEqual(len(dr.JOINT_IDS), dr.NUM_JOINTS)
        self.assertEqual(len(set(dr.JOINT_IDS)), dr.NUM_JOINTS)
        self.assertEqual(dr.JOINT_NAMES[dr.MOUTH_INDEX], "mouth")
        self.assertEqual([dr.JOINT_NAMES[i] for i in dr.HEAD_INDICES],
                         ["neck_pitch", "head_pitch", "head_yaw", "head_roll"])
        for kid in dr.KNEE_IDS:
            self.assertIn("knee", dr.joint_of(kid))
        self.assertNotIn(dr.FACTORY_ID, dr.JOINT_IDS)
        self.assertEqual(set(dr.JOINT_RANGES), set(dr.JOINT_NAMES))

    def test_home_pose_inside_ranges(self):
        for name, q in zip(dr.JOINT_NAMES, dr.DEFAULT_POSITION):
            lo, hi = dr.JOINT_RANGES[name]
            self.assertTrue(lo <= q <= hi, name)

    def test_battery_percent(self):
        self.assertEqual(dr.battery_percent(dr.BATTERY_FULL_V), 100.0)
        self.assertEqual(dr.battery_percent(dr.BATTERY_EMPTY_V), 0.0)
        self.assertEqual(dr.battery_percent(5.0), 0.0)
        self.assertEqual(dr.battery_percent(float("nan")), 0.0)
        self.assertAlmostEqual(dr.battery_percent(7.4), 50.0)

    def test_health_block_found_when_wrapped(self):
        wrapped = {"robot": healthy(), "software": {"updaterd": {"healthy": True}}}
        self.assertEqual(dr.robot_health_block(wrapped)["battery"]["volts"], 7.7)


class SummarizeHealthTest(unittest.TestCase):

    def test_healthy_is_ready(self):
        s = bc.summarize_health(healthy())
        self.assertTrue(s["ready"], s)
        self.assertEqual(s["blockers"], [])

    def test_missing_servos_named(self):
        s = bc.summarize_health(healthy(healthy=False, degraded=True, reason="x",
                                        bus={"consecutive_errors": 0, "startup_failures": 0,
                                             "missing": [23, 24]}))
        self.assertFalse(s["ready"])
        self.assertTrue(any("23 (left_knee)" in b and "24 (left_ankle)" in b for b in s["blockers"]))

    def test_all_missing_is_power(self):
        s = bc.summarize_health(healthy(bus={"consecutive_errors": 0, "startup_failures": 0,
                                             "missing": list(dr.JOINT_IDS)}))
        self.assertTrue(any("servo power off" in b for b in s["blockers"]))

    def test_bus_never_up(self):
        s = bc.summarize_health(healthy(bus={"consecutive_errors": 0, "startup_failures": 3}))
        self.assertTrue(any("ttyS2" in b for b in s["blockers"]))

    def test_power_and_heat(self):
        self.assertFalse(bc.summarize_health(healthy(battery={"volts": 5.0, "percent": 0}))["ready"])
        low = bc.summarize_health(healthy(battery={"volts": 6.4, "percent": 0}))
        self.assertTrue(low["ready"])
        self.assertTrue(low["warnings"])
        self.assertFalse(bc.summarize_health(healthy(motors={"hottest": "k", "max_c": 66, "mean_c": 60}))["ready"])
        self.assertTrue(bc.summarize_health(healthy(motors={"hottest": "k", "max_c": 58, "mean_c": 50}))["warnings"])

    def test_slow_loop_blocks(self):
        s = bc.summarize_health(healthy(control_loop={"target_hz": 50.0, "achieved_hz": 40.0, "missed": 9}))
        self.assertFalse(s["ready"])

    def test_state_style_loop_key(self):
        s = bc.summarize_health(healthy(control_loop=None, loop={"hz": 49.0}))
        self.assertTrue(s["ready"])


class PoseCheckTest(unittest.TestCase):

    def test_rest_pose_is_ok(self):
        p = bc.pose_check({"joints": list(dr.REST_POSITION)})
        self.assertTrue(p["ok"], p["flags"])
        self.assertIn("rest", p["reference"])

    def test_home_pose_is_ok(self):
        p = bc.pose_check({"joints": list(dr.DEFAULT_POSITION)})
        self.assertTrue(p["ok"])
        self.assertIn("home", p["reference"])

    def test_knee_offset_detected(self):
        for idx in (3, 13):  # left_knee (23), right_knee (13)
            j = list(dr.DEFAULT_POSITION)
            j[idx] += math.radians(45)
            p = bc.pose_check({"joints": j})
            self.assertFalse(p["ok"])
            self.assertTrue(any("homing_offset" in f for f in p["flags"]))

    def test_slipped_horn_detected(self):
        j = list(dr.DEFAULT_POSITION)
        j[8] = 1.4  # head_roll far past +-0.44
        p = bc.pose_check({"joints": j})
        self.assertFalse(p["ok"])

    def test_wrong_length(self):
        self.assertFalse(bc.pose_check({"joints": [0.0] * 3})["ok"])


class TransportMockTest(unittest.TestCase):

    def test_ble_refuses_teleop_without_running(self):
        with mock.patch("shutil.which", return_value="/usr/bin/duckctl"), \
             mock.patch("subprocess.run") as run:
            cli = dr.DuckctlClient("duck-test")
            for m in ("robot.relax", "robot.head", "robot.mouth", "robot.subscribe"):
                with self.assertRaises(dr.RpcError) as cm:
                    cli.call(m)
                self.assertEqual(cm.exception.code, 14)
            run.assert_not_called()

    def test_ble_call_builds_command(self):
        done = subprocess.CompletedProcess([], 0, stdout=json.dumps(healthy()), stderr="")
        with mock.patch("shutil.which", return_value="/usr/bin/duckctl"), \
             mock.patch("subprocess.run", return_value=done) as run:
            cli = dr.DuckctlClient("duck-test")
            self.assertTrue(cli.call("robot.health")["healthy"])
            cli.call("robot.do", {"skill": "yes"})
            argv = run.call_args.args[0]
            self.assertEqual(argv[:4], ["/usr/bin/duckctl", "--name", "duck-test", "call"])
            self.assertEqual(argv[4], "robot.do")
            self.assertEqual(json.loads(argv[5]), {"skill": "yes"})

    def test_ssh_health_and_refusal(self):
        done = subprocess.CompletedProcess([], 1, stdout=json.dumps({"robot": healthy()}), stderr="")
        with mock.patch("shutil.which", return_value="/usr/bin/ssh"), \
             mock.patch("subprocess.run", return_value=done) as run:
            cli = dr.SshClient("microduck@duck.local")
            self.assertTrue(bc.summarize_health(cli.health())["ready"])
            self.assertIn("robotctl health --json", run.call_args.args[0][-1])
            with self.assertRaises(dr.RpcError):
                cli.call("robot.init")  # needs sudo: never automated over ssh

    def test_cli_guard_refuses_moving_methods(self):
        fake = mock.MagicMock()
        fake.__enter__.return_value = fake
        with mock.patch.object(dr, "open_client", return_value=fake), \
             contextlib.redirect_stderr(io.StringIO()):
            rc = dr._main(["--sim", "call", "robot.init"])  # pylint: disable=protected-access
        self.assertEqual(rc, 2)
        fake.call.assert_not_called()


class HeadGlideTest(unittest.TestCase):

    def test_speed_cap_and_clamp(self):
        sent = []
        cli = mock.MagicMock()
        cli.notify.side_effect = lambda m, p: sent.append(p)
        with mock.patch.object(hd.time, "sleep"):
            hd.head_glide(cli, hd.HOME_HEAD, (0.35, 0.35, 5.0, 0.0))
        yaws = [p["head_yaw"] for p in sent]
        self.assertLessEqual(max(yaws), dr.JOINT_RANGES["head_yaw"][1] - hd.MARGIN + 1e-9)
        steps = [abs(b - a) / hd.TICK for a, b in zip([0.0] + yaws, yaws)]
        self.assertLessEqual(max(steps), hd.MAX_HEAD_SPEED * 1.02)
        self.assertAlmostEqual(yaws[-1], dr.JOINT_RANGES["head_yaw"][1] - hd.MARGIN)


@unittest.skipUnless(HAS_UNIX, "needs AF_UNIX")
class FakeRobotdTest(unittest.TestCase):
    """End to end against an in-process fake robotd."""

    def start(self, **kw):
        tmp = tempfile.mkdtemp()
        path = os.path.join(tmp, "duck.sock")
        args = argparse.Namespace(socket=path, missing=kw.get("missing", ""),
                                  battery=kw.get("battery", 7.7), temp=kw.get("temp", 38.0),
                                  knee_bug=kw.get("knee_bug", False))
        duck = fr.Duck(args)
        stop = threading.Event()

        def ticker():
            while not stop.is_set():
                duck.tick()
                time.sleep(0.02)

        srv = fr.Server(path, fr.make_handler(duck))
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        threading.Thread(target=ticker, daemon=True).start()

        def cleanup():
            stop.set()
            srv.shutdown()
            srv.server_close()
            with contextlib.suppress(OSError):
                os.unlink(path)

        self.addCleanup(cleanup)
        return path, duck

    def run_main(self, module, argv):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(sys, "argv", ["x"] + argv), \
             contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            rc = module.main()
        return rc, out.getvalue() + err.getvalue()

    def test_bringup_check_ready_and_blocked(self):
        path, _ = self.start()
        rc, out = self.run_main(bc, ["--socket", path, "--pose-check"])
        self.assertEqual(rc, 0, out)
        self.assertIn("READY", out)
        path2, _ = self.start(missing="23,24", knee_bug=True)
        rc, out = self.run_main(bc, ["--socket", path2, "--pose-check"])
        self.assertEqual(rc, 1)
        self.assertIn("left_knee", out)

    def test_unreachable(self):
        rc, _ = self.run_main(bc, ["--socket", "/nonexistent/duck.sock"])
        self.assertEqual(rc, 2)

    def test_hello_dry_run_does_not_move(self):
        path, duck = self.start()
        rc, out = self.run_main(hd, ["--socket", path])
        self.assertEqual(rc, 0)
        self.assertIn("Dry run", out)
        self.assertTrue(duck.limp)
        self.assertNotIn("robot.init", duck.log)

    def test_hello_needs_on_stand(self):
        path, duck = self.start()
        rc, _ = self.run_main(hd, ["--socket", path, "--execute"])
        self.assertEqual(rc, 2)
        self.assertNotIn("robot.init", duck.log)

    def test_hello_blocked_by_health_gate(self):
        path, duck = self.start(missing="13")
        rc, _ = self.run_main(hd, ["--socket", path, "--execute", "--on-stand"])
        self.assertEqual(rc, 1)
        self.assertNotIn("robot.init", duck.log)
        self.assertNotIn("robot.stop", duck.log)

    def test_hello_full_run_never_relaxes(self):
        path, duck = self.start()
        with mock.patch.object(hd.time, "sleep", side_effect=lambda s: _REAL_SLEEP(min(s, 0.01))):
            rc, out = self.run_main(hd, ["--socket", path, "--execute", "--on-stand", "--yaw", "0.2"])
        self.assertEqual(rc, 0, out)
        for m in ("robot.health", "robot.init", "robot.do", "robot.mouth", "robot.head", "robot.stop"):
            self.assertIn(m, duck.log)
        self.assertNotIn("robot.relax", duck.log)
        self.assertFalse(duck.limp)
        _REAL_SLEEP(0.3)
        head = duck.state()["head"]
        self.assertAlmostEqual(head[2], 0.0, places=2)  # yaw re-centred

    def test_state_once(self):
        path, _ = self.start()
        with dr.SocketClient(path) as cli:
            st = cli.state_once(hz=20)
        self.assertEqual(len(st["joints"]), dr.NUM_JOINTS)


if __name__ == "__main__":
    unittest.main()
