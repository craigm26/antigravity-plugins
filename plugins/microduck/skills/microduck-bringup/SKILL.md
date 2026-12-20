---
name: microduck-bringup
description: >-
  Guides Pollen Robotics Microduck bring-up (25 cm RL biped, 15 Dynamixel
  XL330 servos, robotd on an RK3566), templated on so101-bringup's stages:
  reach the duck over duckctl/Bluetooth, ssh or the robotd socket (Stage 0),
  read-only servo-bus, battery, thermal, IMU and joint-offset check (Stage 1),
  optional camera/ToF check (Stage 2), and a Hello World stand-up + "yes" nod +
  beak flap smoke test (Stage 3), on hardware or pollen's duck-sim. Use only
  when setting up, checking, or first-driving a Microduck. Don't use for
  SO-101 arms (use so101-bringup), Open Duck Mini, or RL policy training.
metadata:
  publisher: community
  companion_of: robotics-planning-and-control
  upstream: https://github.com/pollen-robotics/microduck
---

# Microduck Hardware Bring-Up

Bring up a **Pollen Robotics Microduck** (alpha): 15× ROBOTIS XL330-M288-T on one
1 Mbps Dynamixel 2.0 UART (`/dev/ttyS2`), the `imu_to_dxl` board at id 200, and a
2S NP-F550 pack. Everything runs on the duck. **`robotd` owns the motor bus**, so
this skill never opens a serial port. It drives the robot only through the
documented robot API (`robotctl`, `duckctl`, JSON-RPC on `/run/robotd.sock`).
The stages follow
[`so101-bringup`](../../../robotics-planning-and-control/skills/so101-bringup/SKILL.md);
[so101_to_microduck.md](references/so101_to_microduck.md) maps each step.

Scripts (stdlib only, plus `numpy` for the REPL adapter) take one transport flag:
`--sim` (duck-sim), `--socket PATH`, `--ble NAME` (duckctl), or `--ssh HOST`.

1.  **Stage 0: Reach the duck & check the software**
    -   **No duck yet / dry run first**: run pollen's simulator, which runs the
        real daemons against a MuJoCo body:
        `scripts/duck-sim` from a `pollen-robotics/microduck` checkout, with
        `microduck_rl` and its venv next to it (or `DUCK_SIM_RL`). Its socket is
        `~/.cache/duck-sim/duck.sock`, so every script here takes `--sim`. See
        [simulation.md](references/simulation.md). With neither available, the bundled
        [`fake_robotd.py`](scripts/fake_robotd.py) serves just enough of the API
        to test these scripts. It does no physics.
    -   **Real duck**: get `duckctl` on the laptop (`uv tool install duckctl`, or
        `uvx duckctl`). Run `duckctl scan` to list ducks with their IP addresses.
        Then run `duckctl --name <duck> health` and `duckctl --name <duck> version`.
        The PIN comes from `DUCK_PIN` and defaults to `000000`; on the robot,
        `robotctl system pin` shows the real one.
    -   **Over the network** (`ssh microduck@$(duckctl ip)`, or `duckctl ssh`):
        run `robotctl version` first. A daemon still serving old code after an
        update looks exactly like a bug. Then run `robotctl health`.
    -   For head and beak teleop, `robot.subscribe` and the REPL, forward the
        socket. Bluetooth refuses these by design (error 14):
        `ssh -N -L /tmp/duck.sock:/run/robotd.sock microduck@<ip>`, then `--socket /tmp/duck.sock`.

2.  **Stage 1: Bus, power & joint-offset check (read-only, torque untouched)**
    -   Run [`bringup_check.py`](scripts/bringup_check.py) `--pose-check` with the
        duck **seated and limp**, or standing after a Start. It reads
        `robot.health` and reports these items:
        -   **Bus**: `bus.missing` ids named by joint. Ids are left leg 20–24,
            neck/head/beak 30–34, right leg 10–14, knees 13/23. All 15 silent
            means servo power is off. Some silent means a cable chain.
            `startup_failures > 0` means the bus never came up; check
            `fuser -v /dev/ttyS2` for a `serial-getty` on UART2.
        -   **Power**: servo-rail volts and pack % (6.6 V empty, 8.2 V full,
            under load). A 5 V bench supply reads 0 % by design.
        -   **Thermals**: hottest servo. The script warns at 55 °C and blocks
            at 65 °C.
        -   **Loop and IMU**: the loop must reach at least 90 % of 50 Hz, and
            the IMU must be `ready`.
    -   **Pose check**: one `robot.state` frame is compared with the limp seated
        `REST_POSITION` or the standing home pose. It flags joints outside their
        MJCF range (slipped horn) and a **knee about 45° off**, which is a
        replacement knee without `homing_offset = -512`. Seated poses vary, so
        other differences are a non-blocking heads-up, like SO-101's span check.
    -   **No calibration step**: offsets are flashed at the factory, and
        `robotd` asserts the EEPROM registers at every start:
        `return_delay_time 0`, baud 3 (1 Mbps), `pwm_slope 255`, `shutdown 52`,
        and a 1000 mA current limit. Unlike SO-101 there is no
        `lerobot-calibrate`. Don't write registers by hand.
    -   **Replacing a servo**: fit it straight from the box (ID 1, 57 600
        baud), power on, and `robotd` adopts it as the one missing joint. Do one
        at a time. A servo in hardware error (overload, heat, shock) recovers
        with `duckctl --name <duck> reboot-motors [ids]`. Torque goes off on
        every joint first, so hold the duck.
    -   `--save config/microduck.json` records the transport, name and verdict
        for later turns. Exit codes: 0 ready, 1 blocked, 2 unreachable.

3.  **Stage 2: Sensors (optional)**
    -   The camera (`mediad`, 1280×720) and the 8×8 VL53L8CX ToF (`tofd`) show
        in `robotctl monitor` with keys `c` and `t`. In the ToF grid, `·` means
        free space and `x` means the sensor could not measure. Upright,
        projected gravity reads about `[0, 0, -1]`, which is what `fallen` is
        judged from.
    -   Record a run with `robotctl monitor --json --hz 50 > run.jsonl`. It has
        joint vectors in wire order, `impact_guard`, and `loop.hz`.

4.  **Stage 3: "Hello World" smoke test ([`hello_duck.py`](scripts/hello_duck.py))**
    -   The default run is a dry run that prints the plan. `--execute --on-stand`
        does the following:
        1.  Runs the health gate.
        2.  Calls `robot.init`, which turns torque on with a 2 s ramp to home.
            **Every joint moves**, so the duck must be on its stand or a clear
            floor with a person watching.
        3.  Calls `robot.do yes` (or `--emotion curious|laugh|…`, any of the 13
            shipped emotions).
        4.  Flaps the beak 3 times.
        5.  Looks around: cosine-eased head yaw ±0.35 rad at ≤ 0.8 rad/s.
        6.  Returns the head to home.
    -   Over `--ble` only steps 0–2 run. Over `--ssh` it prints the `robotctl`
        lines to run, because `init` needs `sudo` on the robot.
    -   Ctrl-C sends `robot.stop` (velocity zeroed, still standing) and
        re-centres the head.
    -   **It never relaxes.** `robot.relax` drops a standing duck, so a person
        holds it and runs `sudo robotctl robot relax --yes` themselves.
        Bluetooth refuses `relax` on purpose.
    -   **Interactive REPL ([`microduck_repl_adapter.py`](scripts/microduck_repl_adapter.py))**:
        serve it with
        [`robot-repl`](../../../robotics-planning-and-control/skills/robot-repl/SKILL.md)
        `--adapter <skill_dir>/scripts/microduck_repl_adapter.py --adapter-args '{"robotd_socket": "<sock>"}'`.
        Arm `head` is `[neck_pitch, head_pitch, head_yaw, head_roll]`, `grip()`
        is the beak (0 closed, 1 open), and `emote()`, `health()`,
        `stand_up()` and `duck_state()` are also available. `park()` returns
        the head to home and never cuts torque.

## Microduck Notes & Limits

-   **Bus owner**: `robotd` holds `/dev/ttyS2` plus an advisory lock. Two
    writers on one UART corrupt each other's replies. Never stop `robotd` or run
    standalone `robotd init` (`systemctl stop robotd && … robotd init && …`)
    unless the user asks. Never use the Feetech/LeRobot SO-101 tools on it:
    wrong servos, wrong protocol.
-   **Head limits (rad)**: neck_pitch [-1.57, 1.05], head_pitch ±1.57,
    head_yaw ±2.97, head_roll ±0.44. Beak travel is -5° to +30°. Scripts keep a
    5° margin and stay at or under 0.8 rad/s.
-   **Home pose** (`DEFAULT_POSITION`): neck_pitch and head_pitch at
    0.349 rad, legs about ±0.46 at the hip pitch and ±0.45 at the ankle. Every
    policy observes joints relative to it.
-   **Policies**: walking and the other skills are ONNX networks from
    `microduck_rl` (MuJoCo + PPO, 50 Hz). Use `robotctl policy list` /
    `policy check`. Loading or updating policies, `update.*`, `configure`, and
    impact-guard settings change the robot, so ask first. Telemetry (PostHog,
    anonymous) is on by default; tell the user it can be switched off in the
    app's Settings.
-   **Picking up**: a duck lifted mid-walk pauses its policy after about 0.2 s,
    and resumes when it is set down on its feet.
