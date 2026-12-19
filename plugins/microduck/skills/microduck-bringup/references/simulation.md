# Microduck in simulation

## pollen's duck-sim (recommended: real daemons, MuJoCo body)

From a `pollen-robotics/microduck` checkout, with `pollen-robotics/microduck_rl`
and its venv beside it (or `DUCK_SIM_RL=/path/to/microduck_rl`):

```sh
scripts/duck-sim                # builds the daemons, opens a MuJoCo window, duck stands up
scripts/duck-sim status         # health, and whether it is standing
scripts/duck-sim ctl health     # any robotctl command, aimed at the sim duck
scripts/duck-sim monitor        # joints, IMU, ToF, sticks
scripts/duck-sim drive          # walk forward 8 s (args: vx vyaw, default 0.15 0)
scripts/duck-sim log | simlog   # robotd's log | the MuJoCo side
scripts/duck-sim down
```

-   robotd socket: `~/.cache/duck-sim/duck.sock` (link to the duck `ctl` talks to;
    per-duck `duck-a.sock`). ToF: `duck-a-tof.sock`. Body: TCP 7801.
-   Every script in this skill takes `--sim` for that socket.
-   `scripts/duck-sim boot N` runs N ducks under real systemd in `systemd-nspawn`
    containers (needs `sudo`, `systemd-container`, `mmdebstrap`). Use it for
    updater, provisioning or multi-duck work, not bring-up.
-   Needs a Rust toolchain (`cargo build` runs on its own). For a camera off
    Linux it also needs `brew install gstreamer libnice-gstreamer`.
-   Not modelled: the radios, the encoder, and some hardware faults. A bug there
    only shows on a robot.

## Just the model (MuJoCo / Studio)

`microduck_rl/src/mjlab_microduck/robot/microduck/` has `scene.xml`,
`robot_walk.xml`, `robot_allcollisions*.xml` and roller variants, plus
`joints_properties.xml`. The fitted XL330 actuator class is `chosen_actuator`:
kp 0.55, forcerange ±0.96, damping 0.053, armature 0.0018. To look at the duck
in Antigravity's MuJoCo Studio pane, load `scene.xml` with the
`robotics-simulation` plugin's `mujoco-studio-sidecar` skill. Policies are
trained with `mjlab` (MuJoCo Warp) + PPO and exported to ONNX. That is
`microduck_rl`'s job, not bring-up's.

## fake_robotd.py (no physics, script tests only)

```sh
python3 scripts/fake_robotd.py --socket /tmp/fake-duck.sock [--missing 23,24] [--knee-bug] [--battery 5.0]
python3 scripts/bringup_check.py --socket /tmp/fake-duck.sock --pose-check
python3 scripts/hello_duck.py --socket /tmp/fake-duck.sock --execute --on-stand
```
