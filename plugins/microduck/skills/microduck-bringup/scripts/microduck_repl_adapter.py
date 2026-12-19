#!/usr/bin/env python3
"""`robot-repl` adapter for a Pollen Robotics Microduck: the head is the "arm", the beak the "gripper".

Served by robotics-planning-and-control's robot-repl, so the robotd connection stays live
across turns:

    REPL=~/.gemini/config/plugins/robotics-planning-and-control/skills/robot-repl/scripts/robot_repl.py
    python3 $REPL serve --adapter <this file> --socket .robot_repl.sock \
        --adapter-args '{"robotd_socket": "~/.cache/duck-sim/duck.sock"}'
    python3 $REPL wait --socket .robot_repl.sock --timeout 15
    python3 $REPL eval --socket .robot_repl.sock --code 'move_q("head", [0.35, 0.35, 0.3, 0.0])'
    python3 $REPL eval --socket .robot_repl.sock --code 'grip("head", 1.0); grip("head", 0.0)'
    python3 $REPL eval --socket .robot_repl.sock --code 'emote("curious")'
    python3 $REPL stop --socket .robot_repl.sock

Arm "head" joints (radians, wire order 5..8): neck_pitch, head_pitch, head_yaw, head_roll.
Gripper = beak, 0 closed .. 1 open (robot.mouth). No fk/ik: use move_q, or robot.look on the
duck itself. `park()` returns the head to the home pose; `close()` only disconnects. It never
relaxes the robot (that drops a standing duck) - a person does that with
`sudo robotctl robot relax --yes` while holding it.

Needs a socket transport (the robot's /run/robotd.sock, duck-sim's, or an ssh-forwarded one):
Bluetooth refuses head and beak teleop. The duck must be standing (robot.init) for the head
to follow.
"""

from __future__ import annotations

import os
import pathlib
import sys
import threading
import time
from typing import Any

import numpy as np

_THIS_DIR = pathlib.Path(os.path.abspath(__file__)).parent
sys.path.insert(0, str(_THIS_DIR))
import duck_rpc as dr  # noqa: E402


def _find_robot_repl() -> pathlib.Path:
    env = os.environ.get("ROBOT_REPL_SCRIPTS")
    candidates = [pathlib.Path(env).expanduser()] if env else []
    plugins_dir = _THIS_DIR.parents[3]  # .../plugins
    for plugin in ("robotics-planning-and-control", "robotics"):
        candidates.append(plugins_dir / plugin / "skills" / "robot-repl" / "scripts")
    for c in candidates:
        if (c / "robot_repl.py").is_file():
            return c
    raise ImportError(
        "robot_repl.py not found. Install Google's robotics-planning-and-control plugin, or set "
        "ROBOT_REPL_SCRIPTS to the folder holding robot_repl.py."
    )


_RR = _find_robot_repl()
if str(_RR) not in sys.path:
    sys.path.insert(0, str(_RR))
from robot_repl import ArmAdapter, ReplConfig  # noqa: E402

HEAD_KEYS = ("neck_pitch", "head_pitch", "head_yaw", "head_roll")
HOME_HEAD = np.array([dr.DEFAULT_POSITION[i] for i in dr.HEAD_INDICES], dtype=np.float64)
_MARGIN = np.radians(5.0)
_LO = np.array([dr.JOINT_RANGES[k][0] for k in HEAD_KEYS]) + _MARGIN
_HI = np.array([dr.JOINT_RANGES[k][1] for k in HEAD_KEYS]) - _MARGIN


def build_repl_config(
    *,
    robotd_socket: str | None = None,
    max_vel_rad_s: float = 0.8,
    temp_warn_c: float = 55.0,
    temp_max_c: float = 65.0,
) -> ReplConfig:
    path = os.path.expanduser(robotd_socket) if robotd_socket else (
        dr.DEFAULT_SOCKET if os.path.exists(dr.DEFAULT_SOCKET) else dr.SIM_SOCKET)
    cmd = dr.SocketClient(path, timeout=5.0)   # requests + head/mouth notifications
    lock = threading.Lock()
    latest: dict[str, Any] = {"state": None, "t": 0.0, "mouth": 0.0}
    stop_evt = threading.Event()

    def _subscriber():
        while not stop_evt.is_set():
            try:
                sub = dr.SocketClient(path, timeout=3.0)
                sub.call("robot.subscribe", {"hz": 25})
                while not stop_evt.is_set():
                    msg = sub._readline(time.monotonic() + 3.0)  # pylint: disable=protected-access
                    if msg.get("method") == "robot.state":
                        with lock:
                            latest["state"], latest["t"] = msg.get("params") or {}, time.monotonic()
            except Exception:  # noqa: BLE001 - reconnect on any hiccup
                time.sleep(0.5)

    threading.Thread(target=_subscriber, name="microduck-state", daemon=True).start()
    t0 = time.monotonic()
    while latest["state"] is None and time.monotonic() - t0 < 3.0:
        time.sleep(0.05)
    if latest["state"] is None:
        stop_evt.set()
        cmd.close()
        raise ConnectionError(f"no robot.state frames from {path} within 3 s")

    def _joints() -> list[float]:
        with lock:
            st = latest["state"] or {}
        return list(dr.find_key(st, "joints") or [0.0] * dr.NUM_JOINTS)

    def read_q() -> np.ndarray:
        j = _joints()
        return np.array([j[i] for i in dr.HEAD_INDICES], dtype=np.float64)

    def cmd_q(q) -> None:
        q = np.clip(np.asarray(q, dtype=np.float64), _LO, _HI)
        with lock:
            cmd.notify("robot.head", {**dict(zip(HEAD_KEYS, map(float, q))), "alpha": 1.0})

    def read_grip() -> float:
        m = _joints()[dr.MOUTH_INDEX]
        return float(np.clip((m - dr.MOUTH_CLOSED) / (dr.MOUTH_OPEN - dr.MOUTH_CLOSED), 0.0, 1.0))

    def cmd_grip(open_frac: float) -> None:
        o = float(np.clip(open_frac, 0.0, 1.0))
        with lock:
            cmd.notify("robot.mouth", {"open": o})
            latest["mouth"] = o

    def park() -> None:
        # Glide from the *measured* head pose back to home, <= 0.5 rad/s.
        start = read_q()
        dist = float(np.max(np.abs(HOME_HEAD - start)))
        steps = max(2, int(((np.pi / 2) * dist / 0.5) / 0.02))
        for k in range(1, steps + 1):
            a = 0.5 - 0.5 * np.cos(np.pi * k / steps)
            cmd_q(start + a * (HOME_HEAD - start))
            time.sleep(0.02)
        cmd_grip(0.0)

    def abort() -> None:
        try:
            with lock:
                cmd.call("robot.stop", timeout=2.0)
        except Exception:  # noqa: BLE001
            pass

    def close() -> None:
        stop_evt.set()
        cmd.close()

    def read_temp():
        try:
            with lock:
                h = cmd.call("robot.health", timeout=2.0)
            m = (dr.robot_health_block(h) or {}).get("motors") or {}
            return {m.get("hottest", "max"): float(m["max_c"])} if "max_c" in m else None
        except Exception:  # noqa: BLE001
            return None

    # Duck-level helpers injected into the REPL namespace.
    def emote(name: str = "yes") -> Any:
        if name not in dr.EMOTIONS:
            raise ValueError(f"unknown emotion {name!r}; shipped: {', '.join(dr.EMOTIONS)}")
        with lock:
            return cmd.call("robot.do", {"skill": name}, timeout=10.0)

    def health() -> dict:
        with lock:
            return cmd.call("robot.health")

    def stand_up() -> Any:
        """robot.init: torque on, 2 s ramp to home. Moves every joint - a person must be watching."""
        with lock:
            return cmd.call("robot.init", timeout=10.0)

    def duck_state() -> dict:
        with lock:
            return dict(latest["state"] or {})

    head = ArmAdapter(
        read_q=read_q, cmd_q=cmd_q, read_grip=read_grip, cmd_grip=cmd_grip,
        park=park, close=close, abort=abort, read_temp=read_temp,
        max_vel_rad_s=float(min(max_vel_rad_s, 1.0)), dt_s=0.02, home_q=HOME_HEAD.copy(),
        grip_wait_s=0.3, grip_open_value=1.0, grip_closed_value=0.0,
        temp_warn_c=temp_warn_c, temp_max_c=temp_max_c,
    )
    return ReplConfig(
        arms={"head": head},
        cameras={},
        extra_ns={"duck": cmd, "emote": emote, "health": health, "stand_up": stand_up,
                  "duck_state": duck_state, "JOINT_NAMES": dr.JOINT_NAMES, "EMOTIONS": dr.EMOTIONS},
    )
