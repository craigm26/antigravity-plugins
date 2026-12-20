# Microduck Safety & Bus-Ownership Rules

These rules apply whenever you inspect, script, or drive a Pollen Robotics Microduck,
real or simulated.

-   **`robotd` owns the motor bus.** Never open `/dev/ttyS2` or any Dynamixel port on
    the duck. Never point Feetech, LeRobot, `scservo_sdk`, `dynamixel_sdk` or
    `rustypot` scripts at it. Never stop `robotd` or run standalone `robotd init`
    unless the user asks for it. Talk to the duck only through `robotctl`,
    `duckctl`, or JSON-RPC on the robotd socket.
-   **Moving calls need a person watching.** `robot.init` moves every joint (2 s
    ramp). `robot.do`, `robot.enable`, `robot.rebootMotors`, head, beak and twist
    intents also move the robot. Before you send any of them, confirm that the
    duck is on its stand or a clear floor and that someone is looking at it. Use
    `--execute --on-stand` / `--i-am-watching` only after the user confirms.
-   **Never relax a standing duck yourself.** `robot.relax` cuts torque and the
    duck collapses. Leave it standing, then tell the user to hold it and run
    `sudo robotctl robot relax --yes`. On abort, send `robot.stop`; it keeps the
    duck standing.
-   **Ask before changing the robot.** That covers policy load/update/reset,
    `update.*` (apply, pin, rollback, reset to golden), `robotctl configure`,
    impact-guard settings, wifi, identity, `sudo` commands, and registers.
    Read-only commands (`version`, `health`, `monitor`, `policy list`) need no
    approval.
-   **Keep it honest.** Software checks here are diagnostics, not a safety
    function. The duck has no hardware E-stop. Holding Select on the gamepad
    cuts torque and powers off; pulling the pack is the last resort. Battery
    percent comes from the servo rail and sags under load.
-   **Privacy.** Never paste the duck's pairing PIN, setup code, Hugging Face
    token or wifi password into chat. Let the user enter them in their own
    terminal (`DUCK_PIN` env var, `duckctl` prompts). Telemetry is anonymous and
    on by default; mention that it can be switched off if the user asks about
    data.
-   **Coexisting cells.** If this host runs a Graft `robot-gate` SO-101 cell,
    leave its serial port and gate alone. The Microduck is a separate robot, and
    this plugin never routes duck commands through, or around, robot-gate.
