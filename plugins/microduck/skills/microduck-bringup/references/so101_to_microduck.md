# so101-bringup → microduck-bringup

The Microduck skill keeps SO-101's four-stage shape. The hardware underneath is
different, so most commands are too.

| | SO-101 (`so101-bringup`) | Microduck (`microduck-bringup`) |
|---|---|---|
| Actuators | 6× Feetech STS3215, 1 Mbps, IDs 1–6 | 15× ROBOTIS XL330-M288-T, Dynamixel 2.0, 1 Mbps; ids 20–24 / 30–34 / 10–14, IMU board id 200 |
| Who owns the bus | your script (LeRobot / `scservo_sdk`) on `/dev/ttyACM*` | `robotd` on the duck, `/dev/ttyS2` + advisory lock. Never open it |
| Compute | your laptop | RK3566 inside the head, Rust daemons |
| How you talk to it | Python over USB serial | `robotctl` (on robot), `duckctl` (BLE from laptop), JSON-RPC on `/run/robotd.sock` |
| **Stage 0** env | LeRobot or Feetech SDK + `placo` | `duckctl` (`uv tool install duckctl`), ssh, or `scripts/duck-sim` + `microduck_rl` venv |
| **Stage 1** discovery | `calibrate.py --check`: ping 6 servos, voltage, EEPROM calibration | `bringup_check.py`: `robot.health` → `bus.missing` by joint, rail volts, temps, loop Hz, IMU |
| Fresh servos | `lerobot-setup-motors` assigns IDs | none: `robotd` adopts a factory servo (ID 1, 57 600) as the one missing joint |
| Calibration | manual middle-pose + sweep, writes EEPROM + LeRobot/Playground JSON | none by the user: factory offsets (knees `homing_offset −512`), registers asserted by `robotd` at start |
| Calibration heads-up | span 70–130 % of nominal URDF span | `--pose-check`: out-of-MJCF-range joints, knee ≈45° off, seat vs `REST_POSITION` |
| **Stage 2** cameras | enumerate USB cams, label wrist/overhead | built-in head camera (`mediad`) + 8×8 ToF (`tofd`) + IMUs: `robotctl monitor` keys `c`, `t` |
| **Stage 3** smoke test | `wave.py`: unfold via pre-park, wave, gripper flutter, fold to rest, torque off | `hello_duck.py`: `robot.init` stand-up, `robot.do yes`, beak flap, head look-around, head home; **stays standing** |
| Speed cap | 1.00 rad/s | head ≤ 0.8 rad/s in our scripts; whole-body motion is `robotd`'s ramp and policies |
| Teardown | fold to `rest_pose`, torque off by the script | a person holds the duck, then `sudo robotctl robot relax --yes` |
| Gripper | `gripper` 0–100 % | `mouth` (the beak), 0..1 open → −5°..+30° |
| Live REPL | `so101_repl_adapter.py` | `microduck_repl_adapter.py`: arm `head` (4 joints), grip = beak, `emote()` |
| Sim | MuJoCo Playground `so101` | `scripts/duck-sim` (real daemons + MuJoCo body from `microduck_rl`) |

## Why not reuse the SO-101 scripts?

`calibrate.py` and `wave.py` speak Feetech SCS on a USB adapter the laptop owns.
The duck's servos speak Dynamixel 2.0 on a UART inside the robot, and a root
daemon owns that UART. A second writer would corrupt its 50 Hz sync reads, and
the duck could fall. The robot API is the only sanctioned path in, so the
Microduck stages are written against it.

## Robot-gate cells

If this host also runs a Graft `robot-gate` cell for an SO-101 (`:8785`, signed
`ROBOT.md`), the two robots are independent. The Microduck skill never touches
the SO-101's serial port. robot-gate does not own or gate the duck.
