#!/usr/bin/env python3
"""Microduck "Hello World" smoke test (Stage 3): stand up, nod "yes", flap the beak, look around.

The duck-shaped equivalent of so101-bringup's wave.py. Everything goes through robotd; this
script never opens the motor bus and never cuts torque.

Plan (printed by default, run only with --execute --on-stand):
  0. health gate         robot.health must have no blockers (bringup_check.py logic)
  1. stand up            robot.init: torque on, ~2 s ramp to the home pose. MOVES EVERY JOINT.
  2. "yes"               robot.do {"skill": "yes"}: shipped emotion, head nod + beak + voice
  3. beak flap           robot.mouth open 0 -> 0.6 -> 0, three times          (socket only)
  4. look around         robot.head, cosine-eased, <= 0.8 rad/s, yaw +-0.35   (socket only)
  5. back to home head   neck 0.349, head_pitch 0.349, yaw 0, roll 0          (socket only)
The robot is left STANDING with torque on. Putting it away is a person's job:
  hold the duck (or put it on its stand), then on the robot: sudo robotctl robot relax --yes

Ctrl-C at any point sends robot.stop (velocity to zero, still standing) and re-centres the head.

Transports: --sim / --socket (all steps), --ble NAME (steps 0-2; Bluetooth refuses head and
mouth teleop by design), --ssh (prints the commands instead; init needs sudo on the robot).

Examples:
    python3 hello_duck.py --sim                                  # dry run: print the plan
    python3 hello_duck.py --sim --execute --on-stand             # duck-sim
    python3 hello_duck.py --ble duck-c51b --execute --on-stand   # real duck over Bluetooth
    python3 hello_duck.py --socket /tmp/duck.sock --execute --on-stand --emotion curious
"""

from __future__ import annotations

import argparse
import math
import os
import signal
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bringup_check as bc  # noqa: E402
import duck_rpc as dr  # noqa: E402

HOME_HEAD = (dr.DEFAULT_POSITION[5], dr.DEFAULT_POSITION[6], 0.0, 0.0)
HEAD_KEYS = ("neck_pitch", "head_pitch", "head_yaw", "head_roll")
HEAD_RANGES = [dr.JOINT_RANGES[k] for k in HEAD_KEYS]
MAX_HEAD_SPEED = 0.8  # rad/s, under the robotics-planning-and-control 1.0 rad/s ceiling
TICK = 0.02           # 50 Hz, robotd's loop rate
MARGIN = math.radians(5.0)


def clamp_head(q):
    return tuple(max(lo + MARGIN, min(hi - MARGIN, v)) for v, (lo, hi) in zip(q, HEAD_RANGES))


def head_glide(cli, start, goal, speed=MAX_HEAD_SPEED, stop_flag=lambda: False):
    """Cosine-eased head move with zero end velocities, streamed as robot.head notifications."""
    start, goal = clamp_head(start), clamp_head(goal)
    dist = max(abs(g - s) for s, g in zip(start, goal))
    if dist < 1e-4:
        return goal
    # Peak speed of a cosine ease is (pi/2) * dist / T.
    duration = max(0.3, (math.pi / 2.0) * dist / speed)
    steps = max(2, int(duration / TICK))
    for k in range(1, steps + 1):
        if stop_flag():
            break
        a = 0.5 - 0.5 * math.cos(math.pi * k / steps)
        q = [s + a * (g - s) for s, g in zip(start, goal)]
        cli.notify("robot.head", {**dict(zip(HEAD_KEYS, q)), "alpha": 1.0})
        time.sleep(TICK)
    return goal


def plan_text(args, transport) -> str:
    socket_only = transport == "socket"
    lines = [
        f"Hello-duck plan via {transport} (emotion: {args.emotion})",
        "  0. health gate (robot.health)",
        "  1. stand up: robot.init (~2 s ramp, every joint moves)",
        f"  2. robot.do {{\"skill\": \"{args.emotion}\"}}",
        f"  3. beak flap x3 (robot.mouth){'' if socket_only else '   [skipped: not over ' + transport + ']'}",
        f"  4. look around, yaw +-{args.yaw:.2f} rad @ <= {MAX_HEAD_SPEED} rad/s{'' if socket_only else '   [skipped]'}",
        f"  5. head back to home{'' if socket_only else '   [skipped]'}",
        "  Leaves the duck standing. To put it away, hold it, then: sudo robotctl robot relax --yes",
    ]
    return "\n".join(lines)


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    dr.add_transport_args(p)
    p.add_argument("--execute", action="store_true", help="actually move the robot")
    p.add_argument("--on-stand", action="store_true",
                   help="you confirm a person is watching and the duck is on its stand / clear floor")
    p.add_argument("--emotion", default="yes", choices=dr.EMOTIONS)
    p.add_argument("--yaw", type=float, default=0.35, help="look-around yaw amplitude, rad (max 0.6)")
    p.add_argument("--skip-init", action="store_true", help="the duck is already standing (Ready)")
    args = p.parse_args()
    args.yaw = max(0.0, min(0.6, args.yaw))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(line_buffering=True)  # keep stdout/stderr in order when piped

    if args.ssh:
        print(plan_text(args, "ssh"))
        print("\nOver ssh, run these on the robot yourself (init needs sudo):")
        print("  robotctl health")
        print("  sudo robotctl robot init          # duck on its stand: every joint moves")
        print(f"  robotctl robot do {args.emotion}")
        print("  robotctl quack")
        print("  # put away: hold the duck, then  sudo robotctl robot relax --yes")
        print("For the head and beak steps, forward the socket and use --socket:")
        print(f"  ssh -N -L /tmp/duck.sock:/run/robotd.sock {args.ssh}")
        return 0

    try:
        cli = dr.open_client(args)
    except (ConnectionError, FileNotFoundError) as e:
        print(f"cannot reach the duck: {e}", file=sys.stderr)
        return 2

    print(plan_text(args, cli.transport))
    if not args.execute:
        print("\nDry run. Add --execute --on-stand to move the robot.")
        cli.close()
        return 0
    if not args.on_stand:
        print("\nRefusing: --execute needs --on-stand (a person watching, duck on its stand or clear floor).",
              file=sys.stderr)
        cli.close()
        return 2

    stopping = {"flag": False}

    def on_signal(signum, _frame):
        stopping["flag"] = True
        print(f"\nsignal {signum}: stopping (robot.stop), the duck stays standing", file=sys.stderr)

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    head = HOME_HEAD
    moved = False  # only clean up a robot this run actually started moving
    try:
        with cli:
            # 0. health gate
            summary = bc.summarize_health(cli.health())
            for b in summary["blockers"]:
                print(f"  [BLOCKER] {b}")
            for w in summary["warnings"]:
                print(f"  [warn] {w}")
            if not summary["ready"]:
                print("Health gate failed; fix the blockers (bringup_check.py) and re-run.", file=sys.stderr)
                return 1
            print("0. health gate passed")
            moved = True

            # 1. stand up
            if not args.skip_init and not stopping["flag"]:
                print("1. robot.init: standing up (2 s ramp)...")
                cli.call("robot.init", timeout=10)
                time.sleep(2.8)

            # 2. emotion
            if not stopping["flag"]:
                print(f"2. robot.do {args.emotion}")
                try:
                    cli.call("robot.do", {"skill": args.emotion}, timeout=10)
                except dr.RpcError as e:
                    print(f"   refused: {e.message}. If it names the policy, press Start on the pad "
                          "or call robot.enable {\"on\": true} first.", file=sys.stderr)
                time.sleep(4.0)  # shipped emotions run ~2-4 s; another request is dropped until it ends

            if cli.transport == "socket" and not stopping["flag"]:
                # 3. beak flap
                print("3. beak flap")
                for _ in range(3):
                    if stopping["flag"]:
                        break
                    cli.notify("robot.mouth", {"open": 0.6})
                    time.sleep(0.25)
                    cli.notify("robot.mouth", {"open": 0.0})
                    time.sleep(0.25)
                # 4. look around
                print("4. look around")
                n, pitch = HOME_HEAD[0], HOME_HEAD[1]
                for yaw in (args.yaw, -args.yaw, 0.0):
                    if stopping["flag"]:
                        break
                    head = head_glide(cli, head, (n, pitch, yaw, 0.0), stop_flag=lambda: stopping["flag"])
                    time.sleep(0.3)
            elif cli.transport != "socket":
                print("3-5. head and beak teleop skipped (not available over Bluetooth). "
                      f"`duckctl --name {args.ble} quack` for the voice.")
    finally:
        # Re-centre the head and zero velocity on any exit; never relax.
        if cli.transport == "socket" and moved:
            try:
                with dr.SocketClient(cli.path) as c2:
                    if head != HOME_HEAD:
                        head_glide(c2, head, HOME_HEAD, speed=0.5)
                    c2.notify("robot.mouth", {"open": 0.0})
                    c2.call("robot.stop")
                    print("5. head home, robot.stop sent")
            except Exception as e:  # noqa: BLE001
                print(f"cleanup: {e}", file=sys.stderr)

    print("\nDone. The duck is standing with torque on. To put it away: hold it, then on the robot\n"
          "  sudo robotctl robot relax --yes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
