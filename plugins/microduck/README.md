# Microduck Bring-Up (Antigravity plugin)

This plugin brings up a [Pollen Robotics Microduck](https://github.com/pollen-robotics/microduck).
It follows the same staged pattern as the `so101-bringup` skill in Google's
**robotics-planning-and-control** plugin, adapted for a robot whose own daemon
(`robotd`) owns the motor bus.

| Stage | SO-101 | Microduck |
|---|---|---|
| 0 | LeRobot / Feetech SDK env | `duckctl` (BLE), ssh + `robotctl`, or `scripts/duck-sim` |
| 1 | ping 6 STS3215, calibrate | `bringup_check.py`: 15 XL330 by joint, battery, temps, loop, IMU, knee-offset check |
| 2 | cameras | head camera, 8×8 ToF, IMU via `robotctl monitor` |
| 3 | `wave.py` | `hello_duck.py`: stand up, "yes" emotion, beak flap, look around |

## Install

```sh
curl -fsSL https://raw.githubusercontent.com/craigm26/antigravity-plugins/main/install.sh | bash -s -- --plugin microduck
```

Antigravity picks it up from `~/.gemini/config/plugins/microduck/` on the next turn. Then ask:
*"Bring up my Microduck over Bluetooth and tell me if it's ready to stand."*

## Contents

- `skills/microduck-bringup/SKILL.md`: the staged procedure.
- `skills/microduck-bringup/scripts/`
  - `duck_rpc.py`: stdlib client for the socket (JSON-RPC), duckctl (BLE) and ssh transports, plus the robot's constants.
  - `bringup_check.py`: read-only Stage 0–1 verdict. Exit code 0 = ready, 1 = blocked, 2 = unreachable.
  - `hello_duck.py`: Stage 3 smoke test. It is a dry run unless you pass `--execute --on-stand`.
  - `microduck_repl_adapter.py`: `robot-repl` adapter. The arm is the head and the gripper is the beak.
  - `fake_robotd.py`: a fake daemon for testing the scripts without a duck. It has no physics.
- `skills/microduck-bringup/tests/`: 28 mocked unit tests (`python3 -m unittest discover -s skills/microduck-bringup/tests`).
- `rules/AGENTS.md`: always-on rules. robotd owns the bus, a person watches every motion, the agent never relaxes a standing duck, and changes need approval.

## Requirements

- Python 3.10 or later. `numpy` is needed only for the REPL adapter.
- One of these:
  - a duck plus `duckctl` (`uv tool install duckctl`),
  - ssh access to the duck,
  - a `microduck` + `microduck_rl` checkout for `scripts/duck-sim`.
- Optional: Google's `robotics-planning-and-control` plugin, for `robot-repl`.

## Quick test without a duck

```sh
S=~/.gemini/config/plugins/microduck/skills/microduck-bringup/scripts
python3 $S/fake_robotd.py --socket /tmp/fake-duck.sock &
python3 $S/bringup_check.py --socket /tmp/fake-duck.sock --pose-check
python3 $S/hello_duck.py --socket /tmp/fake-duck.sock --execute --on-stand
```

A proposal to include this skill in Google DeepMind's robotics plugin is open at
[google-deepmind/robotics-antigravity-plugin#21](https://github.com/google-deepmind/robotics-antigravity-plugin/issues/21).

Constants come from upstream at robot API v79: joint names and ids, home and
rest poses, ranges, and battery span. Re-check them after a major Microduck
release.
