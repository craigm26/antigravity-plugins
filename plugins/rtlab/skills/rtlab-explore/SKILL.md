---
name: rtlab-explore
description: >-
  Quantitatively explore and test room-temperature superconductivity hypotheses using the RT Lab
  Antigravity plugin. Use when opening the RT Lab Workbench MCP App, running isotropic linearized
  Eliashberg or Allen-Dynes Tc calculations, filtering the 27,187-spectrum Alexandria PBEsol Atlas,
  verifying PBE vs PBEsol convex hull stability, or evaluating DFT/DFPT outputs against RT Lab's
  6 reconciled criteria_rule kill gates.
---

# RT Lab Superconductivity Explorer

Use the bundled `rtlab_workbench` MCP server tools to quantitatively test superconductivity hypotheses, inspect published electron–phonon spectra, and confront ideas with RT Lab's 293 K / 1 bar physical demand and rejection gates.

> **Honesty invariant:** Every solver readout is a model calculation (`computed_here` or `synthetic_model`), never an experimental measurement. Crossing 293 K in the solver or passing all 6 gates does **not** identify a superconductor.

## Core Tools & Workflow

### 1. Open the Interactive Workbench (`open_rtlab_workbench`)
Launch the live Side-Pane (`aux_pane`) or Full-Page (`global`) MCP App whenever visual exploration helps the user inspect spectra, Atlas scatter density, live donated runs, or kill gates:

- `open_rtlab_workbench(tab="solver", material="mgb2")` — Eliashberg Solver Lab (presets, sliders, $\alpha^2 F(\omega)$ plot, $\mu^*$ sweep, 293 K gap readout).
- `open_rtlab_workbench(tab="atlas")` — Alexandria 27,187-spectrum Atlas scatter/density explorer & live PBE hull lookup.
- `open_rtlab_workbench(tab="runs")` — Live `rtlab-runs` board, confirmation progress, and Colab credit calculator.
- `open_rtlab_workbench(tab="gates")` — Interactive 6-gate `criteria_rule` evaluator & searchable claims/corrections ledger.

All arguments are optional (`open_rtlab_workbench()` opens the default Solver Lab).

### 2. Solve Eliashberg & Measure the 293 K Gap (`rtlab_solve_eliashberg`)
Runs RT Lab's pure-NumPy isotropic linearized Eliashberg solver alongside Allen–Dynes, multi-$\mu^*$ sensitivity (`0.08, 0.10, 0.13, 0.15`), spectral moments ($\lambda$, $\omega_{\log}$, $\omega_2$, fast-mode share $\ge 100\text{ meV}$), and the exact multiplier needed in $\lambda$ or $\omega_{\log}$ to reach 293 K.

- **Bundled published spectra & synthetic anchors:** pass `spectrum_id` in `("al", "mgb2", "mg2irh6", "li2auh6", "limgauh6", "mg2rhh6", "ca2irh6", "two_mode", "demand_293k")`.
  - Note: `spectrum_id="srnh4b6c6"` is intentionally **refused for verdict** (`withdrawn`, correction `2026-09-23-srnh4b6c6`: unrelaxed cell at $-41\text{ kbar}$ with imaginary modes to $-14.6\text{ THz}$; relaxed recompute still has soft zone-boundary modes).
- **Synthetic two-mode hypothesis test:** pass `modes=[{"omega_mev": 40.0, "coupling": 0.7}, {"omega_mev": 140.0, "coupling": 1.6}]` (plus `mu_star=0.10`) to separate low-frequency framework coupling from high-frequency light-atom/hydrogen modes.
- **Custom $\alpha^2 F(\omega)$ arrays or files:** pass `omega_mev=[...]` + `a2f=[...]`, or `file_path="/path/to/a2F.dat"`.

**Physical benchmark to keep in view:** For $T_c = 293\text{ K}$ at $\mu^* = 0.10$, a single Einstein mode requires $\lambda = 7.7$ at $60\text{ meV}$, $3.3$ at $100\text{ meV}$, $1.93$ at $150\text{ meV}$, $1.43$ at $200\text{ meV}$, and $1.18$ at $250\text{ meV}$ (unreachable below $\sim 50\text{ meV}$). Always report the full $\mu^*$ spread and distinguish `synthetic_model` from `computed_here` and `measured`.

### 3. Screen the 27,187-Spectrum Alexandria PBEsol Atlas (`rtlab_query_atlas`)
Query all 27,187 dynamically stable PBEsol electron–phonon spectra from Alexandria (`job x1210-07`, CC BY 4.0 — other people's calculations, never measurements):

- Inspect the 30 high-frequency standouts: `rtlab_query_atlas(in_bar_only=True, limit=30)` (all 30 carry $\ge 50\%$ of $\lambda \ge 0.5$ at $\ge 100\text{ meV}$, and all 30 are boron–carbon frameworks; **0** of 27,187 pass all three pre-declared bars including $\omega_2 \ge 200\text{ meV}$).
- Filter by chemistry or physics: combine `formula_query`, `elements`, `exclude_elements`, `has_h`, `min_lambda`, `min_wlog_mev`, `min_fast_share`, `max_e_above_hull`, and `sort_by`.
- Remember: raw Alexandria `a2F.dos3` files integrate to $\sim 2.08\times$ the tabulated $\lambda$; check rescaling before integrating raw files directly.

### 4. Catch PBEsol False-Stability Traps (`rtlab_pbe_hull_check`)
**Never accept a PBEsol-only `e_above_hull` as hydride stability.** Alexandria's PBEsol convex hull is much smaller and omits competing hydride decomposition phases (`RuH5`, `FeH5`, `OsH3`, `Mg2PtH6` all sit at `0 meV/atom` on PBEsol yet `140–198 meV/atom` above the PBE hull).

- Run `rtlab_pbe_hull_check(alexandria_ids=["agm001193145", ...])` to query Alexandria's public OPTIMADE `/pbe/v1` API for PBE convex hull distance and decomposition products.
- If offline/no network, report the graceful offline notice explicitly rather than assuming stability.
- Even a low PBE hull distance is not final stability for hydrides: zero-point energy (ZPE) and anharmonic phonons still matter.

### 5. Evaluate the 6 Reconciled `criteria_rule` Kill Gates (`rtlab_check_gates`)
Evaluate any DFT/DFPT record (`record_path`) or explicit scalar metrics in strict order (first failure kills the cell):

0. `metal`: `dos_at_fermi_level > 0.01` states/spin/Ry/cell
1. `relaxed`: `abs_final_stress_kbar <= 20` kbar
2. `stable`: `lowest_phonon_thz >= -0.5` THz (computed $q$-points, acoustic sum rule at $\Gamma$)
3. `spectrum_valid`: `lambda_gap_relative <= 0.25` (mode-sum vs tabulated $\lambda$)
4. `hydrogen_carries`: `hydrogen_participation >= 0.50`
5. `strong_coupling`: `lambda >= 1.5` AND `omega_log_mev >= 80` meV

Call `rtlab_check_gates(dos_at_fermi_level=..., abs_final_stress_kbar=..., lowest_phonon_thz=..., lambda_gap_relative=..., hydrogen_participation=..., lambda_val=..., omega_log_mev=...)`.

### 6. Stress-Test Before Drawing Conclusions
Whenever a candidate looks promising or a user asks "could this actually work at 1 bar?", delegate the quantitative output to the read-only **`rtlab-skeptic`** subagent so it checks Gao et al. 2025 counter-evidence, mesh/smearing convergence, PBE hull traps, and anharmonic/ZPE caveats before presenting a recommendation.
