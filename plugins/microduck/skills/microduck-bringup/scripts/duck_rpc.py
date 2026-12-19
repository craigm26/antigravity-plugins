#!/usr/bin/env python3
"""Tiny, dependency-free client for a Pollen Robotics Microduck's `robotd`.

The Microduck's motor bus (/dev/ttyS2, 1 Mbps, Dynamixel protocol 2.0, 15x XL330 + the
`imu_to_dxl` board at id 200) is owned by `robotd`. Nothing in this skill ever opens that
port. Every call goes through the documented robot API instead, over one of three
transports:

* ``--socket PATH``  JSON-RPC 2.0, NDJSON, over a Unix socket. ``/run/robotd.sock`` on the
  robot, ``~/.cache/duck-sim/duck.sock`` for `scripts/duck-sim`, or a socket forwarded from
  the robot with ``ssh -N -L /tmp/duck.sock:/run/robotd.sock microduck@<ip>``.
* ``--ble NAME``     shells out to ``duckctl --name NAME call <method>``. Bluetooth refuses
  teleop, ``robot.relax``, ``robot.subscribe`` and ``robot.stop`` by design.
* ``--ssh HOST``     shells out to ``ssh HOST robotctl ...`` (read-only commands and
  ``robot do``; anything that needs ``sudo`` is printed for the user to run).

Constants below are copied from pollen-robotics/microduck (duck-ipc-proto, duck-control
model.rs) and microduck_rl (robot_walk.xml). Re-check them against the robot's release if
the API version moves (``robot.modelApi``).

CLI:
    python3 duck_rpc.py --socket ~/.cache/duck-sim/duck.sock call robot.health
    python3 duck_rpc.py --ble duck-c51b call robot.health
    python3 duck_rpc.py --socket /tmp/duck.sock state      # one robot.state frame
"""

from __future__ import annotations

import argparse
import itertools
import json
import math
import os
import shlex
import shutil
import socket
import subprocess
import sys
import time
from typing import Any, Iterable

# ── The robot, as data (pollen-robotics/microduck @ API v79) ────────────────────────────

JOINT_NAMES: tuple[str, ...] = (
    "left_hip_yaw", "left_hip_roll", "left_hip_pitch", "left_knee", "left_ankle",
    "neck_pitch", "head_pitch", "head_yaw", "head_roll", "mouth",
    "right_hip_yaw", "right_hip_roll", "right_hip_pitch", "right_knee", "right_ankle",
)
JOINT_IDS: tuple[int, ...] = (
    20, 21, 22, 23, 24,  # left leg
    30, 31, 32, 33, 34,  # neck, head, mouth
    10, 11, 12, 13, 14,  # right leg
)
NUM_JOINTS = 15
MOUTH_INDEX = 9
HEAD_INDICES = (5, 6, 7, 8)  # neck_pitch, head_pitch, head_yaw, head_roll
IMU_DXL_ID = 200
BAUD_RATE = 1_000_000
FACTORY_ID, FACTORY_BAUD_RATE = 1, 57_600
KNEE_IDS = (13, 23)
KNEE_HOMING_OFFSET_COUNTS = -512  # = -45 deg; the only non-zero homing_offset
CURRENT_LIMIT_MA = 1000
BATTERY_FULL_V, BATTERY_EMPTY_V = 8.2, 6.6  # NP-F550 2S, under load
DEFAULT_SOCKET = "/run/robotd.sock"
SIM_SOCKET = os.path.expanduser("~/.cache/duck-sim/duck.sock")

# Home pose (trunk CoM over the ankles); every policy observes joints relative to it.
DEFAULT_POSITION: tuple[float, ...] = (
    0.0, -0.0873, -0.4579, -0.0049, 0.4530,
    0.3491, 0.3491, 0.0, 0.0, 0.0,
    0.0, 0.0873, 0.4579, 0.0049, -0.4530,
)
# Where a seated robot settles with torque off (recorded on one robot; a heads-up reference).
REST_POSITION: tuple[float, ...] = (
    0.3129, 0.4050, -0.2338, 1.5493, 0.5522,
    0.9572, 1.4787, -0.0129, -0.0522, -0.0121,
    0.0353, -0.5660, 0.2853, -1.4696, -0.4096,
)
MOUTH_CLOSED, MOUTH_OPEN = math.radians(-5.0), math.radians(30.0)

# Joint ranges (rad) from microduck_rl robot_walk.xml; mouth from model.rs.
JOINT_RANGES: dict[str, tuple[float, float]] = {
    "left_hip_yaw": (-0.4363, 0.5236), "left_hip_roll": (-0.3840, 0.3840),
    "left_hip_pitch": (-1.5708, 1.5708), "left_knee": (-1.5708, 1.5708),
    "left_ankle": (-1.5708, 1.5708),
    "neck_pitch": (-1.5708, 1.0472), "head_pitch": (-1.5708, 1.5708),
    "head_yaw": (-2.9671, 2.9671), "head_roll": (-0.4363, 0.4363),
    "mouth": (MOUTH_CLOSED, MOUTH_OPEN),
    "right_hip_yaw": (-0.5236, 0.4363), "right_hip_roll": (-0.3840, 0.3840),
    "right_hip_pitch": (-1.5708, 1.5708), "right_knee": (-1.5708, 1.5708),
    "right_ankle": (-1.5708, 1.5708),
}

EMOTIONS = (
    "angry", "curious", "defiant", "devastated", "excited", "impatient", "laugh",
    "mmh", "mock", "no", "sad", "yes", "yes_fast",
)
# Refused by btd before they reach a daemon (error code 14).
BLE_REFUSED = frozenset({
    "robot.move", "robot.head", "robot.look", "robot.pose", "robot.mouth", "robot.stop",
    "robot.relax", "robot.subscribe", "update.pin", "update.resetToGolden",
    "system.pairingPin", "system.setPairingPin",
})
# Methods that move the robot. Callers must have a human watching it.
MOVING_METHODS = frozenset({
    "robot.init", "robot.enable", "robot.do", "robot.move", "robot.head", "robot.look",
    "robot.pose", "robot.mouth", "robot.rebootMotors", "robot.relax", "robot.setMode",
    "robot.soccer", "robot.autonomous", "robot.laserTrack", "robot.shutdown", "robot.rest",
})


def joint_of(dxl_id: int) -> str | None:
    try:
        return JOINT_NAMES[JOINT_IDS.index(int(dxl_id))]
    except (ValueError, TypeError):
        return None


def battery_percent(volts: float | None) -> float:
    if volts is None or not math.isfinite(volts) or volts <= 0:
        return 0.0
    frac = (volts - BATTERY_EMPTY_V) / (BATTERY_FULL_V - BATTERY_EMPTY_V)
    return max(0.0, min(1.0, frac)) * 100.0


def find_key(obj: Any, key: str) -> Any:
    """Depth-first search for the first value stored under ``key``."""
    if isinstance(obj, dict):
        if key in obj:
            return obj[key]
        for v in obj.values():
            found = find_key(v, key)
            if found is not None:
                return found
    elif isinstance(obj, list):
        for v in obj:
            found = find_key(v, key)
            if found is not None:
                return found
    return None


def robot_health_block(obj: Any) -> dict | None:
    """Return the `robot.health` object inside whatever a client printed.

    ``robotctl health --json`` wraps the robotd answer together with updaterd's; ``duckctl``
    and the raw socket return it bare. The robotd block is the dict that has ``bus``.
    """
    if isinstance(obj, dict):
        if "bus" in obj and ("healthy" in obj or "battery" in obj or "imu" in obj):
            return obj
        for v in obj.values():
            hit = robot_health_block(v)
            if hit is not None:
                return hit
    elif isinstance(obj, list):
        for v in obj:
            hit = robot_health_block(v)
            if hit is not None:
                return hit
    return None


class RpcError(RuntimeError):
    def __init__(self, code: int | None, message: str, data: Any = None):
        super().__init__(f"[{code}] {message}" if code is not None else message)
        self.code, self.message, self.data = code, message, data


# ── Transports ─────────────────────────────────────────────────────────────────────────


class SocketClient:
    """JSON-RPC 2.0 over NDJSON on a Unix socket (the robot's own client contract)."""

    transport = "socket"

    def __init__(self, path: str = DEFAULT_SOCKET, timeout: float = 5.0):
        self.path = os.path.expanduser(path)
        self.timeout = timeout
        self._ids = itertools.count(1)
        self._buf = b""
        if not hasattr(socket, "AF_UNIX"):
            raise ConnectionError(
                "this Python has no Unix-socket support (some Windows builds); use --ble "
                "(duckctl) or --ssh, or run under WSL."
            )
        self._sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self._sock.settimeout(timeout)
        try:
            self._sock.connect(self.path)
        except OSError as e:
            self._sock.close()
            raise ConnectionError(
                f"cannot reach robotd at {self.path}: {e}. On a robot it is /run/robotd.sock; "
                f"for duck-sim {SIM_SOCKET}; from a laptop forward it with "
                "`ssh -N -L /tmp/duck.sock:/run/robotd.sock microduck@<ip>`."
            ) from e

    # context manager
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    def close(self) -> None:
        try:
            self._sock.close()
        except OSError:
            pass

    def _send(self, msg: dict) -> None:
        self._sock.sendall((json.dumps(msg, separators=(",", ":")) + "\n").encode())

    def _readline(self, deadline: float) -> dict:
        while b"\n" not in self._buf:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError("robotd did not answer in time")
            self._sock.settimeout(remaining)
            chunk = self._sock.recv(65536)
            if not chunk:
                raise ConnectionError("robotd closed the connection")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        line = line.strip()
        if not line:
            return {}
        return json.loads(line)

    def call(self, method: str, params: dict | None = None, timeout: float | None = None) -> Any:
        rid = next(self._ids)
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": rid, "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)
        deadline = time.monotonic() + (timeout or self.timeout)
        while True:
            reply = self._readline(deadline)
            if reply.get("id") != rid:
                continue  # a notification (e.g. robot.state) or someone else's answer
            if "error" in reply:
                err = reply["error"] or {}
                raise RpcError(err.get("code"), err.get("message", "error"), err.get("data"))
            return reply.get("result")

    def notify(self, method: str, params: dict | None = None) -> None:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

    def health(self) -> dict:
        return self.call("robot.health")

    def state_once(self, hz: int = 10, timeout: float = 3.0) -> dict:
        """Subscribe, return the first `robot.state` frame. Uses a private connection."""
        sub = SocketClient(self.path, timeout=timeout)
        try:
            sub.call("robot.subscribe", {"hz": hz}, timeout=timeout)
            deadline = time.monotonic() + timeout
            while True:
                msg = sub._readline(deadline)
                if msg.get("method") == "robot.state":
                    return msg.get("params") or {}
        finally:
            sub.close()


class DuckctlClient:
    """`duckctl` over Bluetooth LE. One command is one connection (a few seconds each)."""

    transport = "ble"

    def __init__(self, name: str | None, timeout: float = 90.0, exe: str | None = None):
        self.name = name
        self.timeout = timeout
        self.exe = exe or shutil.which("duckctl")
        if self.exe is None:
            uvx = shutil.which("uvx")
            if uvx is None:
                raise FileNotFoundError(
                    "duckctl not found. Install with `uv tool install duckctl` "
                    "(or run via `uvx duckctl`)."
                )
            self._base = [uvx, "duckctl"]
        else:
            self._base = [self.exe]

    def _run(self, args: list[str]) -> Any:
        cmd = list(self._base)
        if self.name:
            cmd += ["--name", self.name]
        cmd += args
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout)
        out = proc.stdout.strip()
        if proc.returncode != 0:
            raise RpcError(proc.returncode, (proc.stderr.strip() or out or "duckctl failed")[-800:])
        try:
            return json.loads(out) if out else None
        except json.JSONDecodeError:
            return out

    def call(self, method: str, params: dict | None = None, timeout: float | None = None) -> Any:
        if method in BLE_REFUSED:
            raise RpcError(14, f"{method} is not available over Bluetooth (refused by btd)")
        args = ["call", method]
        if params:
            args.append(json.dumps(params, separators=(",", ":")))
        return self._run(args)

    def notify(self, method: str, params: dict | None = None) -> None:
        raise RpcError(14, f"{method}: streaming intents are not available over Bluetooth")

    def health(self) -> dict:
        return self._run(["health"])

    def state_once(self, hz: int = 10, timeout: float = 3.0) -> dict:
        raise RpcError(14, "robot.subscribe is not available over Bluetooth; use --socket or --ssh")

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


class SshClient:
    """`ssh HOST robotctl ...` for read-only checks and `robot do` (no sudo, no tty)."""

    transport = "ssh"

    def __init__(self, host: str, timeout: float = 30.0):
        self.host = host
        self.timeout = timeout
        if shutil.which("ssh") is None:
            raise FileNotFoundError("ssh not found on PATH")

    def _ssh(self, remote: str) -> str:
        cmd = ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=8", self.host, remote]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=self.timeout)
        if proc.returncode != 0 and not proc.stdout.strip():
            raise RpcError(proc.returncode, (proc.stderr.strip() or "ssh failed")[-800:])
        return proc.stdout

    def health(self) -> dict:
        # Exits non-zero when unhealthy but still prints the JSON.
        return json.loads(self._ssh("robotctl health --json"))

    def state_once(self, hz: int = 10, timeout: float = 5.0) -> dict:
        out = self._ssh(f"timeout {max(2, int(timeout))} robotctl monitor --json --hz {int(hz)} | head -n 1")
        line = out.strip().splitlines()[0] if out.strip() else ""
        if not line:
            raise RpcError(None, "robotctl monitor printed nothing")
        return json.loads(line)

    def call(self, method: str, params: dict | None = None, timeout: float | None = None) -> Any:
        if method == "robot.health":
            return self.health()
        if method == "robot.do":
            skill = (params or {}).get("skill")
            return self._ssh(f"robotctl robot do {shlex.quote(str(skill))}").strip()
        raise RpcError(
            None,
            f"{method} over --ssh is not automated (it may need sudo). Run it on the robot, "
            "or forward the socket: ssh -N -L /tmp/duck.sock:/run/robotd.sock " + self.host,
        )

    def notify(self, method: str, params: dict | None = None) -> None:
        self.call(method, params)

    def close(self) -> None:
        pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        pass


def add_transport_args(p: argparse.ArgumentParser) -> None:
    g = p.add_mutually_exclusive_group()
    g.add_argument("--socket", help="robotd Unix socket (robot, duck-sim, or ssh-forwarded)")
    g.add_argument("--sim", action="store_true", help=f"shorthand for --socket {SIM_SOCKET}")
    g.add_argument("--ble", metavar="NAME", help="robot name for duckctl (Bluetooth LE)")
    g.add_argument("--ssh", metavar="HOST", help="e.g. microduck@192.168.1.42")


def open_client(args: argparse.Namespace):
    if getattr(args, "ble", None):
        return DuckctlClient(args.ble)
    if getattr(args, "ssh", None):
        return SshClient(args.ssh)
    path = args.socket or (SIM_SOCKET if getattr(args, "sim", False) else None)
    if path is None:
        path = DEFAULT_SOCKET if os.path.exists(DEFAULT_SOCKET) else SIM_SOCKET
    return SocketClient(path)


def _main(argv: Iterable[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    add_transport_args(p)
    sub = p.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("call", help="one JSON-RPC request")
    c.add_argument("method")
    c.add_argument("params", nargs="?", default=None, help="JSON object")
    c.add_argument("--i-am-watching", action="store_true",
                   help="required for methods that move the robot")
    sub.add_parser("state", help="print one robot.state frame")
    sub.add_parser("joints", help="print the joint table (id, name, position, target)")
    args = p.parse_args(list(argv) if argv is not None else None)

    with open_client(args) as cli:
        if args.cmd == "call":
            if args.method in MOVING_METHODS and not args.i_am_watching:
                print(f"refusing {args.method}: it moves the robot. Re-run with --i-am-watching "
                      "once a person is looking at the duck (on its stand, or held).", file=sys.stderr)
                return 2
            params = json.loads(args.params) if args.params else None
            print(json.dumps(cli.call(args.method, params), indent=2))
        elif args.cmd == "state":
            print(json.dumps(cli.state_once(), indent=2))
        else:
            st = cli.state_once()
            joints = find_key(st, "joints") or []
            targets = find_key(st, "targets") or []
            print(f"{'id':>3}  {'joint':<16} {'pos_deg':>8} {'tgt_deg':>8}")
            for i, name in enumerate(JOINT_NAMES):
                pos = joints[i] if i < len(joints) else float("nan")
                tgt = targets[i] if i < len(targets) else float("nan")
                print(f"{JOINT_IDS[i]:>3}  {name:<16} {math.degrees(pos):8.1f} {math.degrees(tgt):8.1f}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(_main())
    except (RpcError, ConnectionError, TimeoutError, FileNotFoundError) as e:
        print(f"error: {e}", file=sys.stderr)
        sys.exit(1)
