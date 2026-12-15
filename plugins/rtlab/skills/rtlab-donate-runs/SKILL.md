---
name: rtlab-donate-runs
description: >-
  Safely donate Quantum ESPRESSO compute runs to the public RT Lab board (craigm26/rtlab-runs)
  using Google Colab compute units (Auto-Donor notebook or quota-guarded rtlab-donate CLI) or
  free local CPU/Docker. Use when inspecting open donor jobs, estimating monthly Colab credit
  usage, verifying local .tgz bundles with rtlab_judge_bundle, or preparing operator-approved
  donation commands.
---

# Safe RT Lab Compute Donation Runbook

Help users contribute verified, independent Quantum ESPRESSO calculations on **published materials only** to [`craigm26/rtlab-runs`](https://github.com/craigm26/rtlab-runs), while strictly respecting fail-closed Colab spending guards and operator approval.

> **Public-benefit mission:** No room-temperature superconductor is claimed as found. Any discovery from this project will go toward development and licensing dedicated to benefiting humanity through **humanitarian** and **physical-world (environmental)** funds. Donors are not paid and the lab takes no payments.

> **Hard safety rules:**
> - **Never submit unattended.** Always present commands, drafts, or submission links to the human operator first.
> - **Never use another person's Colab account** or handle their Google/GitHub passwords or OAuth tokens. The operator signs into `colab` and `gh` themselves.
> - **Never bypass `rtlab-donate` quota guards** or run on GPUs (the QE build is CPU-only; GPUs burn units for zero speedup).
> - **Published materials only.** Never submit private candidates or copied/modified bundles.

## Step 1: Check the Live Board & Anti-Stampede Recommendation

Call `rtlab_runs_board(pick_recommended=True, monthly_units=20.0, machine="cpu-highmem", floor_units=10.0)` (or open `open_rtlab_workbench(tab="runs")`) to inspect:

- Live job states (`open`, `needs a second run`, `disputed`, `confirmed`, `confirmed unstable`) and measured/estimated runtimes from `times.json`.
- Anti-stampede `recommended_job` (prioritizes jobs needing runs without piling every donor onto the same one).
- Per-job confirmation tolerances:
  - **MgB₂ electron-grid jobs (`mgb2-grid-*`):** `agree_within = 0.002` in every $\lambda$ smearing row.
  - **Crystal-recipe jobs (e.g., `li2bh6-0gpa-q2`):** `agree_within = 0.01` in every $\lambda$ smearing row when dynamically stable, or `5.0 cm⁻¹` on the softest phonon mode when dynamically unstable (`< -20 cm⁻¹`, excluding the 3 $\Gamma$ acoustic modes -> `confirmed unstable`).
- Monthly Colab credit estimate (runs/month and CPU-hours/month under the hard `2 units/day` / `60 units/month` daily-cap ceiling).

Remind the user what **confirmed** means: two **independent donor accounts** agreed within the job's declared tolerance. Two runs from the same GitHub account never confirm each other, and confirmation checks numerical reproducibility of the recipe — not that the recipe is the right physics.

## Step 2: Choose One of Three Donation Paths

Use `rtlab_prepare_contribution` to generate exact, operator-ready instructions and commands:

### Path A: 1-Click Auto-Donor Colab Notebook (Zero Local Install)
- Call `rtlab_prepare_contribution(kind="donate_colab", job=...)` or direct the operator to the Auto-Donor notebook:
  `https://colab.research.google.com/github/craigm26/rtlab-runs/blob/main/notebooks/auto-donor.ipynb`
- Picks a needed job fitting the chosen time budget, SHA-256-verifies `run.py` and job pins, runs QE 7.4 on CPU (High-RAM is $\sim 2\times$ faster), downloads `<job>-<hash>.tgz`, prints a prefilled submission link (`submit-run.yml`), and **auto-disconnects the VM** so idle billing stops immediately.
- Asks for no password, token, or Google Drive access and transmits nothing on its own.

### Path B: Automated Monthly Expiring Colab Credits (`rtlab-donate`)
Best when the operator has Google AI Pro / Ultra or Colab Pro compute units that expire monthly:

1. Call `rtlab_prepare_contribution(kind="donate_colab", monthly_units=..., floor_units=..., machine="cpu-highmem", board_name=...)` to generate safely shell-quoted setup commands:
   ```bash
   pipx install git+https://github.com/craigm26/rtlab-runs.git
   pip install google-colab-cli && colab usage   # operator signs in directly
   gh auth login                                 # operator signs in directly
   rtlab-donate wizard                           # or rtlab-donate setup --monthly-units N --floor 10 --machine cpu-highmem --name "..."
   rtlab-donate timer                            # daily auto-run + 30-min watchdog (systemd/launchd/cron)
   rtlab-donate status                           # inspect spending, remaining runs, open jobs
   ```
2. **Verify and never weaken these fail-closed spending guards:**
   - Refuses to start if Colab balance is below `--floor` (**hard minimum: 10 units**).
   - Hard limits of **$\le 1$ unit per job** and **$\le 2$ units per day**, plus the user's `--monthly-units` cap.
   - Refuses GPU runtimes; computes dynamic per-job timeouts from `times.json`.
   - Arms an on-VM self-shutdown deadman timer plus a 30-minute local `watchdog`.
   - Has **no code path** that purchases compute units.
   - Syncs live `board.json`, `times.json`, and SHA-256-pinned notebooks from GitHub automatically.

### Path C: Free Local CPU or Docker Runner (No Colab Subscription Needed)
Call `rtlab_prepare_contribution(kind="donate_local", job=..., board_name=...)` for zero-Colab local donation:

```bash
# Any OS with Docker (auto-picks a needed job and writes <job>-<hash>.tgz into ./out):
docker build -t rtlab-runner https://github.com/craigm26/rtlab-runs.git
docker run --rm -v "$PWD/out:/out" rtlab-runner auto

# Native Linux with Quantum ESPRESSO on PATH:
rtlab-donate auto --local                     # inspect bundle first; add --submit only when operator approves
```

## Step 3: Judge Any Local Bundle Before Submission (`rtlab_judge_bundle`)

Before the operator attaches a `.tgz` bundle to `submit-run.yml` or opens a 2-file PR (`runs/<job>/<file>.tgz` + `runs/<job>/<file>.json`), always validate it locally:

- Call `rtlab_judge_bundle(bundle_path="/path/to/<job>-<hash>.tgz")`.
- Confirm:
  - Inputs match the committed job recipe **byte for byte**.
  - Raw `a2F.dos*` re-integrates consistently with QE's `lambda` table (for stable runs), or softest mode `< -20 cm⁻¹` is cleanly reported (for unstable crystal runs).
  - Known-answer benchmark jobs pass their declared tolerance.
  - Zero untrusted files from the bundle are executed during verification, and anti-copy fingerprints confirm genuine independent computation.

## Step 4: Operator Handoff

Present the judged verdict (λ table or softest phonon mode), estimated unit cost (if Colab), and exact submission link or `--submit` command to the operator. Remind the operator that no material is claimed as found, donors are not paid and the lab takes no payments, and any discovery will go toward development and licensing dedicated to benefiting humanity through humanitarian and physical-world (environmental) funds. Wait for explicit human confirmation before executing any run or submission step.
