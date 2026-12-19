#!/usr/bin/env python3
"""A fake `robotd` on a Unix socket, for testing this skill's scripts with no duck and no sim.

It speaks the same NDJSON JSON-RPC 2.0 as the real daemon for the handful of methods the
bring-up uses (robot.health, robot.subscribe -> robot.state, robot.init, robot.relax,
robot.do, robot.head, robot.mouth, robot.stop, robot.modelApi). It is NOT a simulator: for
physics use pollen-robotics/microduck `scripts/duck-sim` (MuJoCo + the real daemons).

    python3 fake_robotd.py --socket /tmp/fake-duck.sock                     # healthy, seated, limp
    python3 fake_robotd.py --socket /tmp/fake-duck.sock --missing 23,24     # left knee+ankle unplugged
    python3 fake_robotd.py --socket /tmp/fake-duck.sock --knee-bug --battery 5.0
"""

from __future__ import annotations

import argparse
import json
import math
import os
import socket
import socketserver
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import duck_rpc as dr  # noqa: E402


class Duck:
    def __init__(self, args):
        self.lock = threading.Lock()
        self.joints = list(dr.REST_POSITION)
        if args.knee_bug:
            self.joints[3] += math.radians(45)  # left knee adopted without homing_offset
        self.targets = list(self.joints)
        self.limp = True
        self.args = args
        self.missing = [int(x) for x in args.missing.split(",") if x.strip()] if args.missing else []
        self.log: list[str] = []
        self._ramp = None  # (t0, start, goal, duration)

    def tick(self):
        with self.lock:
            if self._ramp:
                t0, start, goal, dur = self._ramp
                a = min(1.0, (time.monotonic() - t0) / dur)
                e = 0.5 - 0.5 * math.cos(math.pi * a)
                self.targets = [s + e * (g - s) for s, g in zip(start, goal)]
                if a >= 1.0:
                    self._ramp = None
            if not self.limp:
                self.joints = [q + 0.5 * (t - q) for q, t in zip(self.joints, self.targets)]

    def health(self):
        return {
            "healthy": not self.missing,
            "degraded": bool(self.missing),
            **({"reason": f"servos {self.missing} silent"} if self.missing else {}),
            "battery": {"volts": self.args.battery, "percent": dr.battery_percent(self.args.battery)},
            "motors": {"hottest": "left_knee", "max_c": self.args.temp, "mean_c": self.args.temp - 6},
            "cpu_temp_c": 48.0,
            "control_loop": {"target_hz": 50.0, "achieved_hz": 49.9, "ticks": 123456, "missed": 0,
                             "last_tick_age_ms": 3},
            "bus": {"consecutive_errors": 0, "startup_failures": 0, **({"missing": self.missing} if self.missing else {})},
            "imu": {"ready": True, "stale_blocks": 0},
        }

    def state(self):
        with self.lock:
            return {
                "t": time.monotonic(),
                "movement": {"requested": [0, 0, 0], "applied": [0, 0, 0], "limited_by": []},
                "head": [self.targets[i] for i in dr.HEAD_INDICES],
                "policy": "none" if self.limp else "stand",
                "safety": {"fallen": False, "limp": self.limp},
                "loop": {"hz": 49.9, "missed": 0},
                "joints": list(self.joints),
                "targets": list(self.targets),
            }

    def handle(self, method, params):
        p = params or {}
        self.log.append(method)
        if method == "robot.health":
            return self.health()
        if method == "robot.modelApi":
            return {"api": 79}
        if method == "robot.init":
            if self.missing:
                raise ValueError(f"bus incomplete: {self.missing}")
            with self.lock:
                self.limp = False
                self._ramp = (time.monotonic(), list(self.joints), list(dr.DEFAULT_POSITION), 2.0)
            return {"ok": True}
        if method == "robot.relax":
            with self.lock:
                self.limp, self._ramp = True, None
            return {"ok": True}
        if method == "robot.do":
            if self.limp:
                raise ValueError("robot is limp: init first")
            if p.get("skill") not in dr.EMOTIONS:
                raise ValueError(f"unknown skill {p.get('skill')!r}; have {', '.join(dr.EMOTIONS)}")
            return {"ok": True}
        if method == "robot.stop":
            return {"ok": True}
        if method == "robot.head":
            if not self.limp:
                with self.lock:
                    for i, k in zip(dr.HEAD_INDICES, ("neck_pitch", "head_pitch", "head_yaw", "head_roll")):
                        lo, hi = dr.JOINT_RANGES[dr.JOINT_NAMES[i]]
                        self.targets[i] = max(lo, min(hi, float(p.get(k, self.targets[i]))))
            return None
        if method == "robot.mouth":
            if not self.limp:
                with self.lock:
                    o = max(0.0, min(1.0, float(p.get("open", 0.0))))
                    self.targets[dr.MOUTH_INDEX] = dr.MOUTH_CLOSED + o * (dr.MOUTH_OPEN - dr.MOUTH_CLOSED)
            return None
        raise KeyError(method)


def make_handler(duck: Duck):
    class Handler(socketserver.StreamRequestHandler):
        def send(self, obj):
            self.wfile.write((json.dumps(obj) + "\n").encode())
            self.wfile.flush()

        def handle(self):
            sub_hz = None
            last = 0.0
            self.connection.settimeout(0.02)
            buf = b""
            while True:
                try:
                    chunk = self.connection.recv(65536)
                    if not chunk:
                        return
                    buf += chunk
                except socket.timeout:
                    pass
                except OSError:
                    return
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    msg = json.loads(line)
                    mid, method = msg.get("id"), msg.get("method")
                    try:
                        if method == "robot.subscribe":
                            sub_hz = int((msg.get("params") or {}).get("hz") or 10)
                            res = {"accepted": True, "walk": None, "stand": None}
                        else:
                            res = duck.handle(method, msg.get("params"))
                        if mid is not None:
                            self.send({"jsonrpc": "2.0", "id": mid, "result": res})
                    except KeyError:
                        if mid is not None:
                            self.send({"jsonrpc": "2.0", "id": mid,
                                       "error": {"code": -32601, "message": f"method not found: {method}"}})
                    except ValueError as e:
                        if mid is not None:
                            self.send({"jsonrpc": "2.0", "id": mid, "error": {"code": 1, "message": str(e)}})
                if sub_hz and time.monotonic() - last >= 1.0 / sub_hz:
                    last = time.monotonic()
                    try:
                        self.send({"jsonrpc": "2.0", "method": "robot.state", "params": duck.state()})
                    except OSError:
                        return

    return Handler


class Server(socketserver.ThreadingMixIn, socketserver.UnixStreamServer):
    daemon_threads = True


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--socket", default="/tmp/fake-duck.sock")
    p.add_argument("--missing", default="", help="comma-separated Dynamixel ids that do not answer")
    p.add_argument("--battery", type=float, default=7.7)
    p.add_argument("--temp", type=float, default=38.0, help="hottest servo, C")
    p.add_argument("--knee-bug", action="store_true", help="left knee reads 45 deg off")
    args = p.parse_args()
    if os.path.exists(args.socket):
        os.unlink(args.socket)
    duck = Duck(args)

    def ticker():
        while True:
            duck.tick()
            time.sleep(0.02)

    threading.Thread(target=ticker, daemon=True).start()
    with Server(args.socket, make_handler(duck)) as srv:
        print(f"fake robotd on {args.socket}", flush=True)
        try:
            srv.serve_forever()
        finally:
            os.unlink(args.socket)


if __name__ == "__main__":
    main()
