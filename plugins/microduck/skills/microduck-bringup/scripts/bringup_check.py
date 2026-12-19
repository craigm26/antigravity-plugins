#!/usr/bin/env python3
"""Microduck bring-up check, stages 0-1: read-only. Never moves the robot, never touches torque.

What it does:
  1. Reaches robotd over --socket / --sim / --ble / --ssh (or reads a saved --from-json).
  2. Reads `robot.health` and turns it into a verdict: the 15 XL330 servos by joint name
     (bus.missing -> which joint is unplugged), servo-rail voltage and pack %, hottest motor,
     control loop rate, IMU readiness.
  3. Optionally (--pose-check) takes one `robot.state` frame and compares the joints to the
     limp seated REST pose or the standing home pose, flagging the classic "knee reads 45 deg
     off" (missing homing_offset -512 on ids 13/23) and joints outside their MJCF range.
  4. Optionally (--save) writes a small workspace config (transport, robot name, verdict).

Exit code: 0 ready, 1 blocked (fix before Stage 3), 2 could not reach the robot.

Examples:
    python3 bringup_check.py --sim --pose-check
    python3 bringup_check.py --ble duck-c51b
    python3 bringup_check.py --ssh microduck@192.168.1.42 --pose-check --save config/microduck.json
    python3 bringup_check.py --from-json health.json --state-json state.json
"""

from __future__ import annotations

import argparse
import json
import math
import os
import pathlib
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import duck_rpc as dr  # noqa: E402

TEMP_WARN_C = 55.0
TEMP_BLOCK_C = 65.0  # XL330 default Temperature Limit is 70 C; leave margin for a bring-up
POSE_TOL_RAD = math.radians(15.0)
KNEE_OFFSET_RAD = math.radians(45.0)
# A limp, seated duck rests past some of the sim's joint ranges (REST_POSITION's hip rolls sit
# ~10 deg outside the MJCF +-22 deg), so only a joint well beyond its range is flagged.
RANGE_SLACK_RAD = math.radians(20.0)


def summarize_health(raw: dict) -> dict:
    h = dr.robot_health_block(raw) or raw or {}
    blockers: list[str] = []
    warnings: list[str] = []
    notes: list[str] = []

    healthy = h.get("healthy")
    if healthy is False:
        why = h.get("reason") or "no reason given"
        (warnings if h.get("degraded") else blockers).append(
            f"robotd reports {'degraded' if h.get('degraded') else 'unhealthy'}: {why}")

    bus = h.get("bus") or {}
    missing = [int(i) for i in bus.get("missing") or []]
    if bus.get("startup_failures"):
        blockers.append(
            f"motor bus never came up ({bus['startup_failures']} attempts): servo power is off, "
            "the battery is out, or something else holds /dev/ttyS2 (`fuser -v /dev/ttyS2`; "
            "a serial-getty on UART2 hides every servo).")
    if missing:
        if len(missing) >= dr.NUM_JOINTS:
            blockers.append("all 15 servos silent: servo power off / battery not seated.")
        else:
            named = ", ".join(f"{i} ({dr.joint_of(i) or '?'})" for i in missing)
            blockers.append(f"servos not answering: {named}. Check that leg/head cable chain.")
    if bus.get("consecutive_errors"):
        warnings.append(f"{bus['consecutive_errors']} consecutive failed bus reads right now.")

    batt = h.get("battery") or {}
    volts = batt.get("volts")
    if volts is not None:
        pct = batt.get("percent", dr.battery_percent(volts))
        if volts < 5.5:
            blockers.append(f"servo rail {volts:.2f} V: far below a 2S pack. Bench supply or dying pack.")
        elif volts < dr.BATTERY_EMPTY_V:
            warnings.append(
                f"servo rail {volts:.2f} V ({pct:.0f}%): under the 6.6 V sag floor. A 5 V bench "
                "supply reads 0% by design; on a pack, charge it before standing up.")
        elif volts < 7.0:
            warnings.append(f"battery low: {volts:.2f} V ({pct:.0f}%).")
        else:
            notes.append(f"battery {volts:.2f} V ({pct:.0f}%).")
    else:
        notes.append("battery: not read yet.")

    motors = h.get("motors") or {}
    max_c = motors.get("max_c")
    if max_c is not None:
        msg = f"hottest servo {motors.get('hottest', '?')} at {max_c:.0f} C (mean {motors.get('mean_c', float('nan')):.0f} C)."
        if max_c >= TEMP_BLOCK_C:
            blockers.append(msg + " Let it cool before Stage 3.")
        elif max_c >= TEMP_WARN_C:
            warnings.append(msg)
        else:
            notes.append(msg)

    loop = h.get("control_loop") or h.get("loop") or {}
    target = loop.get("target_hz") or 50.0
    achieved = loop.get("achieved_hz", loop.get("hz"))
    if achieved is not None:
        if achieved < 0.9 * target:
            blockers.append(f"control loop at {achieved:.1f} Hz of {target:.0f} Hz (missed {loop.get('missed', '?')}).")
        else:
            notes.append(f"control loop {achieved:.1f}/{target:.0f} Hz, missed {loop.get('missed', 0)}.")

    imu = h.get("imu") or {}
    if imu:
        if imu.get("ready") is False:
            warnings.append("body IMU (imu_to_dxl, id 200) not ready yet: the fall verdict is blind.")
        if imu.get("stale_blocks"):
            notes.append(f"IMU stale blocks: {imu['stale_blocks']}.")

    if h.get("cpu_temp_c") is not None:
        notes.append(f"board {h['cpu_temp_c']:.0f} C.")

    return {
        "ready": not blockers,
        "blockers": blockers,
        "warnings": warnings,
        "notes": notes,
        "missing_ids": missing,
        "battery_v": volts,
        "raw_health_found": bool(dr.robot_health_block(raw)),
    }


def pose_check(state: dict) -> dict:
    joints = dr.find_key(state, "joints") or []
    if len(joints) != dr.NUM_JOINTS:
        return {"ok": False, "reason": f"state frame carries {len(joints)} joints, expected 15", "rows": []}

    def rms(ref):
        return math.sqrt(sum((a - b) ** 2 for a, b in zip(joints, ref)) / dr.NUM_JOINTS)

    rest_rms, home_rms = rms(dr.REST_POSITION), rms(dr.DEFAULT_POSITION)
    ref_name, ref = ("rest (seated, limp)", dr.REST_POSITION) if rest_rms <= home_rms else ("home (standing)", dr.DEFAULT_POSITION)
    rows, flags = [], []
    for i, name in enumerate(dr.JOINT_NAMES):
        q, r = joints[i], ref[i]
        lo, hi = dr.JOINT_RANGES[name]
        d = q - r
        flag = ""
        if dr.JOINT_IDS[i] in dr.KNEE_IDS and abs(abs(d) - KNEE_OFFSET_RAD) < math.radians(12):
            flag = "KNEE 45 deg?"
            flags.append(f"{name} (id {dr.JOINT_IDS[i]}) is ~45 deg off {ref_name}: a replacement knee "
                         "without homing_offset -512. robotd asserts it at start; restart robotd with "
                         "torque off (relax) and re-check.")
        elif q < lo - RANGE_SLACK_RAD or q > hi + RANGE_SLACK_RAD:
            flag = "OUT OF RANGE"
            flags.append(f"{name} (id {dr.JOINT_IDS[i]}) reads {math.degrees(q):.0f} deg, well outside "
                         f"[{math.degrees(lo):.0f}, {math.degrees(hi):.0f}]: slipped horn or wrong offset.")
        elif abs(d) > POSE_TOL_RAD:
            flag = "check"
        rows.append((dr.JOINT_IDS[i], name, math.degrees(q), math.degrees(r), math.degrees(d), flag))
    soft = [r for r in rows if r[5] == "check"]
    if soft and ref is dr.REST_POSITION:
        flags.append(f"{len(soft)} joint(s) differ >15 deg from the reference seat; seated poses vary, "
                     "so treat as a heads-up unless one joint stands alone.")
    return {"ok": not any(r[5] in ("OUT OF RANGE", "KNEE 45 deg?") for r in rows),
            "reference": ref_name, "rest_rms_deg": math.degrees(rest_rms),
            "home_rms_deg": math.degrees(home_rms), "rows": rows, "flags": flags}


def print_report(summary: dict, pose: dict | None, transport: str) -> None:
    status = "READY for Stage 3" if summary["ready"] and (pose is None or pose["ok"]) else "BLOCKED"
    print(f"Microduck bring-up check via {transport}: {status}")
    for label, key in (("BLOCKER", "blockers"), ("warn", "warnings"), ("ok", "notes")):
        for line in summary[key]:
            print(f"  [{label}] {line}")
    if pose is not None:
        if not pose["rows"]:
            print(f"  [pose] skipped: {pose.get('reason')}")
            return
        print(f"\n  Pose vs {pose['reference']}  (rms rest {pose['rest_rms_deg']:.1f} deg, home {pose['home_rms_deg']:.1f} deg)")
        print(f"  {'id':>3} {'joint':<16} {'now':>7} {'ref':>7} {'diff':>7}")
        for dxl, name, q, r, d, flag in pose["rows"]:
            print(f"  {dxl:>3} {name:<16} {q:7.1f} {r:7.1f} {d:7.1f}  {flag}")
        for f in pose["flags"]:
            print(f"  [pose] {f}")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    dr.add_transport_args(p)
    p.add_argument("--from-json", help="offline: a saved robot.health / `robotctl health --json` file")
    p.add_argument("--state-json", help="offline: a saved robot.state / `robotctl monitor --json` line")
    p.add_argument("--pose-check", action="store_true", help="also compare one joint snapshot to rest/home")
    p.add_argument("--save", metavar="PATH", help="write a workspace config JSON (e.g. config/microduck.json)")
    p.add_argument("--json", action="store_true", help="print the verdict as JSON")
    args = p.parse_args()

    transport = "file"
    state = None
    if args.from_json:
        raw = json.loads(pathlib.Path(args.from_json).read_text())
        if args.state_json:
            text = pathlib.Path(args.state_json).read_text().strip()
            try:
                state = json.loads(text)  # one pretty-printed frame
            except json.JSONDecodeError:
                state = json.loads(text.splitlines()[0])  # `robotctl monitor --json` JSONL
    else:
        try:
            cli = dr.open_client(args)
        except (ConnectionError, FileNotFoundError) as e:
            print(f"cannot reach the duck: {e}", file=sys.stderr)
            return 2
        transport = cli.transport
        with cli:
            try:
                raw = cli.health()
            except (dr.RpcError, TimeoutError, ConnectionError) as e:
                print(f"robot.health failed: {e}", file=sys.stderr)
                return 2
            if args.pose_check:
                try:
                    state = cli.state_once()
                except (dr.RpcError, TimeoutError, ConnectionError) as e:
                    print(f"(pose check skipped: {e})", file=sys.stderr)

    summary = summarize_health(raw)
    pose = pose_check(state) if state is not None else None

    if args.json:
        out = dict(summary)
        if pose is not None:
            out["pose"] = {k: v for k, v in pose.items()}
        print(json.dumps(out, indent=2))
    else:
        print_report(summary, pose, transport)

    if args.save:
        cfg = {
            "robot": "pollen-robotics/microduck (alpha)",
            "transport": transport,
            "socket": args.socket or (dr.SIM_SOCKET if args.sim else None),
            "ble_name": args.ble,
            "ssh_host": args.ssh,
            "checked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "ready": summary["ready"] and (pose is None or pose["ok"]),
            "battery_v": summary["battery_v"],
            "missing_ids": summary["missing_ids"],
            "joint_ids": dict(zip(dr.JOINT_NAMES, dr.JOINT_IDS)),
            "home_pose_rad": dict(zip(dr.JOINT_NAMES, dr.DEFAULT_POSITION)),
        }
        path = pathlib.Path(args.save)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cfg, indent=2) + "\n")
        print(f"\nsaved {path}")

    ok = summary["ready"] and (pose is None or pose["ok"])
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
