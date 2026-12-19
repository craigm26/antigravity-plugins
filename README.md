# Antigravity Plugin Marketplace (`craigm26/antigravity-plugins`)

Public plugin marketplace of **Antigravity** plugins (skills, rules, MCP servers, and interactive Side-Pane MCP Apps) built by [Craig Merry](https://craigmerry.com).

- **Browse the Marketplace Catalog:** https://craigm26.github.io/antigravity-plugins/
- **Machine-Readable Registry:** [`marketplace.json`](./marketplace.json) & [`.claude-plugin/marketplace.json`](./.claude-plugin/marketplace.json)

## One-Line Install

Install all plugins:
```bash
curl -fsSL https://raw.githubusercontent.com/craigm26/antigravity-plugins/main/install.sh | bash
```

Install a single plugin:
```bash
# RT Lab · Superconductivity
curl -fsSL https://raw.githubusercontent.com/craigm26/antigravity-plugins/main/install.sh | bash -s -- --plugin rtlab

# Robot-MD & OpenCastor
curl -fsSL https://raw.githubusercontent.com/craigm26/antigravity-plugins/main/install.sh | bash -s -- --plugin robot-md

# GraftFork
curl -fsSL https://raw.githubusercontent.com/craigm26/antigravity-plugins/main/install.sh | bash -s -- --plugin graftfork

# Microduck Bring-Up (Pollen Robotics Microduck)
curl -fsSL https://raw.githubusercontent.com/craigm26/antigravity-plugins/main/install.sh | bash -s -- --plugin microduck
```

## Available Plugins

| Plugin | Category | Interactive MCP App | Highlights |
| :--- | :--- | :--- | :--- |
| **[`rtlab`](./plugins/rtlab)** | Science | **RT Lab Workbench** (`aux_pane`, `global`) | **[Matter for Humanity](https://matterforhumanity.org)** & RT Lab workbench: pure-NumPy Eliashberg solver, 27,187-spectrum Alexandria Atlas, live PBE hull checks, 6 kill gates, 5 humanitarian materials tracks, bulk Colab/Docker/HPC compute donation + R2 upload dropbox, local `.tgz` bundle judge, adversarial `rtlab-skeptic` subagent; no material is claimed as found — any discovery goes toward development & licensing benefiting humanity through humanitarian and physical-world (environmental) funds |
| **[`robot-md`](./plugins/robot-md)** | Robotics & Physical AI | **Robot-MD Console** (`aux_pane`, `global`) | Live SO-ARM101 Feetech STS3215 telemetry, `ROBOT.md` 403 bounds verification, `robot_doctor` fault isolation, latching `fleet_estop` |
| **[`graftfork`](./plugins/graftfork)** | Developer Tools | **GraftFork Inspector** (`aux_pane`, `global`) | Local git fork divergence inspector, `0 wrong moves` test-gate rules, quick links to `graftfork.com` & Claude Connector Directory |
| **[`microduck`](./plugins/microduck)** | Robotics & Physical AI | No (skill + rules) | Pollen Robotics Microduck bring-up in the SO-101 pattern: duckctl / ssh / robotd-socket transports, read-only bus, battery, thermal and knee-offset check, stand-up + "yes" nod + beak smoke test, `robot-repl` head adapter, fake robotd + 28 mocked tests. Never opens the servo bus. Proposed upstream in [google-deepmind/robotics-antigravity-plugin#21](https://github.com/google-deepmind/robotics-antigravity-plugin/issues/21); not yet run on a physical duck |

## Requirements
- Python 3.10+ with `mcp` (`pip install mcp`)
- For `rtlab`: `numpy` (`pip install mcp numpy` — no `scipy` required)
- For `microduck`: Python 3.10+ only (stdlib; `numpy` for the REPL adapter), plus `duckctl` (`uv tool install duckctl`), ssh, or Pollen's `duck-sim`
- Optional for live SO-ARM101 hardware telemetry: `pip install castor-hal so-arm101-actuator`
