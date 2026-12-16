# RT Lab · Matter for Humanity (`rtlab`)

Antigravity plugin and interactive MCP App for **[Matter for Humanity](https://matterforhumanity.org)** (open materials compute commons across 5 humanitarian & environmental tracks), its flagship room-temperature superconductivity notebook **[RT Lab](https://craigmerry.com/rtlab/)**, and **[`craigm26/rtlab-runs`](https://github.com/craigm26/rtlab-runs)** — turning spare cloud CPU credits, volunteer machines, and partner HPC clusters into independently reproduced Quantum ESPRESSO physics.

> **Radical scientific honesty:** No room-temperature, ambient-pressure superconductor is claimed or demonstrated here. RT Lab has made **zero experimental measurements**. Every solver value is a computer model (`computed_here` or `synthetic_model`), and passing computational gates only earns a more expensive calculation.

> **Public-benefit mission:** No material is claimed as found. Any discovery from this project will go toward development and licensing dedicated to benefiting humanity through **humanitarian** and **physical-world (environmental)** funds. Donors are not paid and the lab takes no payments.

## One-Line Install

```bash
curl -fsSL https://raw.githubusercontent.com/craigm26/antigravity-plugins/main/install.sh | bash -s -- --plugin rtlab
```

Or install every plugin in [`craigm26/antigravity-plugins`](https://github.com/craigm26/antigravity-plugins):

```bash
curl -fsSL https://raw.githubusercontent.com/craigm26/antigravity-plugins/main/install.sh | bash
```

**Requirements:** Python 3.10+ with `mcp` and `numpy` (`pip install mcp numpy`). No `scipy` required — the Eliashberg eigenvalue solver runs in pure NumPy.

## Interactive MCP App: RT Lab Workbench (`ui://rtlab/workbench.html`)

Open the interactive **RT Lab Workbench** directly inside Antigravity's Side Pane (`aux_pane`) or Full-Page view (`global`) by asking Antigravity to open it or calling `open_rtlab_workbench`:

1. **Eliashberg Solver Lab:** Switch between published RT Lab spectra (`MgB₂`, `Mg₂IrH₆`, `Li₂AuH₆`, `LiMgAuH₆`, `Mg₂RhH₆`, `Ca₂IrH₆`, `Al`), a 293 K demand preset, or custom 2-mode sliders ($\omega_H, \lambda_H, \omega_F, \lambda_F, \mu^*$). Displays full isotropic linearized Eliashberg $T_c$, Allen–Dynes $T_c$, $\mu^*$ sensitivity, **293 K gap**, and an interactive $\alpha^2 F(\omega)$ spectrum plot. Attach snapshots to chat or launch an adversarial Skeptic + Literature review directly from the pane.
2. **Alexandria Atlas (27,187 Spectra):** Filter all 27,187 dynamically stable Alexandria PBEsol electron–phonon spectra (`job x1210-07`, CC BY 4.0) by formula, hydrogen content, $\lambda$, $\omega_{\log}$, fast-mode share ($\ge 100\text{ meV}$), and the 30 shaded-bar boron–carbon frameworks, with live PBE convex-hull lookup (`rtlab_pbe_hull_check`).
3. **Runs & Donate Compute:** Live `rtlab-runs` board with **5-track humanitarian materials filtering** (`superconductors`, `batteries`, `climate-catalysts`, `clean-magnets`, `clean-solar`), confirmation progress, per-job tolerances (`0.002` MgB₂ grids, `0.01` crystal jobs, `5.0 cm⁻¹` unstable soft modes, plus general `property` SCF+NSCF+DOS recipes), anti-stampede job picker, 1-click Auto-Donor Colab link, bulk dropbox upload link (`submit.craigmerry.com` / `submit.matterforhumanity.org`), and monthly Colab credit + bulk batch CLI calculator under fail-closed spending guards.
4. **Gates & Ledger:** Interactive 6-gate `criteria_rule` evaluator plus searchable `claims.json` and append-only `corrections.json` browser showing `active`, `superseded`, and `withdrawn` status badges clearly.

## MCP Tool Catalog (`rtlab_workbench`)

| Tool | Purpose |
| :--- | :--- |
| `open_rtlab_workbench` | Opens the interactive RT Lab Workbench MCP App (`aux_pane` & `global`) on any tab (`solver`, `atlas`, `runs`, `gates`). |
| `rtlab_solve_eliashberg` | Pure-NumPy isotropic linearized Eliashberg + Allen–Dynes solver, multi-$\mu^*$ sweep (`0.08–0.15`), spectral moments, and 293 K gap. Refuses verdict on withdrawn `srnh4b6c6`. |
| `rtlab_query_atlas` | Filters all 27,187 Alexandria PBEsol spectra (`in_bar_only=True` returns the 30 fast-mode boron–carbon entries) plus a compact 48×25 density grid. |
| `rtlab_check_gates` | Evaluates all 6 reconciled `criteria_rule` deterministic rejection gates in strict order (`metal`, `relaxed`, `stable`, `spectrum_valid`, `hydrogen_carries`, `strong_coupling`). |
| `rtlab_query_ledger` | Searches `claims.json`, `corrections.json`, `materials.json`, and `gates.json`, loudly flagging `superseded` (with `superseded_by`) and `withdrawn` records. |
| `rtlab_runs_board` | Fetches live/cached `board.json`, `times.json`, and 5-track `tracks.json` (filterable by `track`), per-job tolerances, anti-stampede pick, Auto-Donor Colab + bulk dropbox URLs, and monthly credit estimates. |
| `rtlab_judge_bundle` | Tamper-resistant local `.tgz` bundle verifier (byte-for-byte input rebuild, $\alpha^2 F$ re-integration, unstable soft-mode check, anti-copy fingerprints — never executes bundle contents). |
| `rtlab_pbe_hull_check` | Queries Alexandria OPTIMADE `/pbe/v1` to report PBE convex hull distances & decomposition phases, exposing PBEsol-only false-stability traps. |
| `rtlab_prepare_contribution` | Drafts operator-reviewed commands or GitHub issue markdown (`donate_colab` single/batch, `donate_local`, `donate_hpc`, `critique`, `propose_job` with optional `track`). Pre-checks `corrections.json`; **never submits unattended**. |

App-only UI helpers (`visibility: ["app"]`): `app_get_spectrum_detail` and `app_atlas_slice` power live side-pane updates without cluttering model context.

## Bundled Skills, Subagent & Always-On Rules

- **Skills (`skills/`):**
  - `rtlab-explore` — quantitative hypothesis testing with Eliashberg, Atlas 27,187, PBE hull checks, and the 6 kill gates.
  - `rtlab-science-compose` — flagship multi-plugin workflows combining RT Lab with Antigravity's official Science plugins (`scientific-literature`, `chemistry`, `science-overview`, `cad`).
  - `rtlab-donate-runs` — safe operator-approved compute donation (Auto-Donor Colab, monthly `rtlab-donate` CLI, local CPU/Docker) and pre-submission bundle judging.
  - `rtlab-audit-claims` — auditing `claims.json`, `corrections.json`, and `manifest.json` and drafting evidence-grounded critiques.
- **Read-Only Subagent (`agents/rtlab-skeptic.md`):** `rtlab-skeptic` stress-tests hypotheses, claims, and job proposals against Gao et al. 2025 counter-evidence, PBE vs PBEsol hull traps, smearing/mesh convergence, anharmonic/ZPE caveats, MLIP failures, and all 6 kill gates.
- **Always-On Rules (`rules/AGENTS.md`):** Enforces zero room-temperature claims, strict evidence-class separation, ledger-status hygiene, published-materials-only privacy, zero unattended submissions, and fail-closed Colab quota guards.

## Composing with Antigravity Science Plugins

Pair `rtlab` with Antigravity's official **Science** plugins from the Agent Marketplace:

- **Literature -> Pre-Registered Job (`scientific-literature` + `rtlab` + `rtlab-skeptic`):** Pull a new arXiv/Nature/PRB/JACS ambient-pressure superconductor claim, check it against the 27,187-spectrum Atlas and Alexandria `/pbe/v1` hull, run Eliashberg $\mu^*$ sweeps, stress-test with `rtlab-skeptic`, and draft a falsifiable `propose_job` issue for operator review.
- **Automated Claim & DOI Audit (`scientific-literature` + `rtlab`):** Cross-check `claims.json` DOIs against primary papers and recompute bundled $\alpha^2 F$ spectra in NumPy to verify or critique RT Lab's public record.
- **Framework & Hydrogen Motif Screening (`chemistry` + `rtlab`):** Pair bonding/cage-guest analysis (boron–carbon clathrates, $\mathrm{MH_6}$ octahedra, borohydrides) with Atlas fast-mode distributions and 2-mode Eliashberg sensitivity.
- **Multi-Agent Research Swarms:** Split literature scouting, PBE hull triage, Eliashberg sweeps, and `rtlab-skeptic` adversarial review across parallel agents with one operator-approved handoff.

## Public-Benefit Mission

No room-temperature superconductor is claimed as found. Any discovery from this project will go toward development and licensing dedicated to benefiting humanity through **humanitarian** and **physical-world (environmental)** funds. Donors are not paid and the lab takes no payments.

## Zero-Unattended-Submission & Privacy Guarantees

- **Zero unattended submissions:** No MCP tool or skill ever opens a GitHub issue, submits a PR, or launches a paid Colab runtime without explicit human operator review and execution.
- **Published materials only:** The server reads only public RT Lab data (`craigmerry.com/rtlab/data/` and `craigm26/rtlab-runs`, or a local public checkout) and never accesses or transmits unpublished or private candidate materials.
- **Fail-closed Colab protection:** Donation commands enforce `rtlab-donate`'s hard guards (`--floor >= 10` units, `<= 1` unit/job, `<= 2` units/day, `--monthly-units` cap, GPU refusal, dynamic timeouts, VM deadman timer, 30-min watchdog, zero purchase paths). Each donor runs strictly on their own Google account or local CPU/Docker hardware.

## Links

- **Matter for Humanity Portal:** https://matterforhumanity.org (`/donate/`, `/tracks/`, `/board/`, `/partners/`, `/mission/`)
- **RT Lab Physics Notebook:** https://craigmerry.com/rtlab/
- **Bulk Run Upload Dropbox:** https://submit.craigmerry.com (alias: https://submit.matterforhumanity.org)
- **Donated Runs & HPC Templates:** https://github.com/craigm26/rtlab-runs
- **Marketplace Catalog:** https://craigm26.github.io/antigravity-plugins/
