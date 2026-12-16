---
name: rtlab-science-compose
description: >-
  Compose RT Lab with Antigravity's official Science plugins (scientific-literature, chemistry,
  science-overview, and cad/simulation) and frontier LLM reasoning for end-to-end superconductivity
  research. Use for literature-to-pre-registered-job pipelines, automated claim and DOI verification,
  light-element framework and hydrogen motif screening, or multi-agent scientific research swarms.
---

# Composing RT Lab with Antigravity Science Plugins

RT Lab becomes dramatically more powerful when composed with Antigravity's official **Science** plugins:

- **Scientific Literature** (`antigravity-plugins-official/plugin/scientific-literature`) — search arXiv, *Nature*, *PRB*, *PRL*, *JACS*, *npj Comput. Mater.*, verify DOIs, and extract experimental vs theoretical claims from primary papers.
- **Chemistry** (`antigravity-plugins-official/plugin/chemistry`) — analyze bonding motifs, electron counts, formal oxidation states, molecular cage guests, and light-element framework chemistry.
- **Science Overview** (`antigravity-plugins-official/plugin/science-overview`) — discover complementary scientific tooling and conventions across Antigravity's Science ecosystem.
- **CAD and Simulation** (`antigravity-plugins-official/plugin/cad`) — optional companion for cryostat, high-pressure anvil fixture, or thermal/mechanical apparatus modeling (strictly separated from quantum $T_c$ calculations).

If a companion Science plugin needed for a workflow is not installed, run `search_marketplace` and suggest it to the user, or continue with whichever scientific tools are currently available. Never fabricate citations, DOIs, or chemical properties.

> **Honesty & public-benefit mission:** No room-temperature superconductor is claimed as found. Any discovery from this project will go toward development and licensing dedicated to benefiting humanity through **humanitarian** and **physical-world (environmental)** funds. Donors are not paid and the lab takes no payments.

---

## Workflow A: Literature-to-Pre-Registered-Job Pipeline

Turn a newly published paper into a rigorously vetted, pre-registered public calculation proposal for `rtlab-runs` — without hype or PBEsol traps.

1. **Literature Harvest (`scientific-literature`):**
   - Search recent `cond-mat.supr-con`, *Nature*, *Phys. Rev. B*, *JACS*, or *npj Comput. Mater.* papers claiming ambient-pressure or low-pressure high-$T_c$ hydrides, clathrates, or light-element superconductors.
   - Extract: chemical formula, space group, pressure (GPa / bar), exact DOI or arXiv ID, public CIF / Alexandria / Materials Project / ICSD ID, reported DFT functional, $k$/$q$ meshes, $\lambda$, $\omega_{\log}$, and $T_c$ (explicitly tagged `predicted_literature` or `measured` / `measured_unconfirmed`).
2. **Atlas & PBE Hull Triage (RT Lab):**
   - Run `rtlab_query_atlas(formula_query=...)` to check if the phase or chemical family appears in the 27,187-spectrum Alexandria PBEsol Atlas and where it sits relative to the 30 fast-mode boron–carbon entries.
   - If an Alexandria ID exists (especially for hydrides), run `rtlab_pbe_hull_check(alexandria_ids=[...])` immediately to catch PBEsol-only false stability traps (e.g., `FeH5` 0 PBEsol vs 198 meV/atom PBE; `Mg2PtH6` 0 vs 192 meV/atom).
3. **Quantitative Eliashberg & Gate Pre-Screen (RT Lab):**
   - Model the paper's reported mode structure or $\alpha^2 F(\omega)$ with `rtlab_solve_eliashberg` across $\mu^* \in \{0.08, 0.10, 0.13, 0.15\}$ and inspect the 293 K gap.
   - Evaluate any reported DOS, stress, lowest phonon frequency, $\lambda$, and $\omega_{\log}$ with `rtlab_check_gates`.
4. **Adversarial Review (`rtlab-skeptic`):**
   - Invoke the read-only **`rtlab-skeptic`** subagent with the literature summary, PBE hull result, Eliashberg output, and gate results.
   - Require explicit answers on Gao et al. 2025 base rates, smearing/mesh convergence, harmonic vs anharmonic/ZPE caveats (see `craigm26/rtlab-runs/blob/main/notes/techniques-roadmap.md` for EPW, SSCHA, SCDFT, kinetic metastability, and unconventional mechanisms), and Colab CPU feasibility ($\lesssim 60\text{ min}$).
5. **Pre-Registered Proposal Draft (Operator-Approved Only):**
   - Only if the material is **already published** and survives skepticism with a sharp falsifiable question (e.g., harmonic stability at 0 GPa like `li2bh6-0gpa-q2`, $k$-mesh convergence like `mgb2-grid-*`, or a general `property` SCF+NSCF+DOS/magnetism/band-gap check across `batteries`, `climate-catalysts`, `clean-magnets`, or `clean-solar`), call:
     `rtlab_prepare_contribution(kind="propose_job", track=..., material=..., doi_or_id=..., question=..., pass_fail_rule=...)`
   - Show the complete pre-registered proposal (track, question, fixed pass/fail bar, confirmation tolerance `0.002` / `0.01` / `5.0 cm⁻¹` or `property` tolerances, and published CIF reference) to the operator for approval. **Never file unattended. Never include unpublished or private candidates.**

---

## Workflow B: Automated Claim & DOI Verification

Audit RT Lab's public `claims.json` ledger against primary literature and independent numerical recomputation.

1. **Pull Ledger & History (RT Lab):**
   - Call `rtlab_query_ledger(query=..., include_history=True)` to inspect target claims, their `evidence` class, `status` (`active`, `superseded`, `withdrawn`), source DOIs, and prior entries in `corrections.json`.
   - Never flag an already-resolved item without reading `corrections.json` first.
2. **Primary-Source Verification (`scientific-literature`):**
   - Look up every cited DOI directly (double-check exact DOI-to-paper identity to avoid wrong-paper checks like `2026-12-10-citation-check`, where Errea 2016 `10.1038/nature17175` was initially confused with Drozdov 2015 `10.1038/nature14964`).
   - Verify: exact $T_c$, pressure, measurement vs calculation distinction, independent replication status (`measured` vs `measured_unconfirmed`), and quoted $\lambda$ / $\omega_{\log}$ units (K vs $\text{cm}^{-1}$ vs meV).
3. **Independent Numerical Recomputation (RT Lab):**
   - For `computed_here` claims, call `rtlab_solve_eliashberg(spectrum_id=...)` on bundled spectra (`al`, `mgb2`, `mg2irh6`, `li2auh6`, `limgauh6`, `mg2rhh6`, `ca2irh6`) and compare $\lambda$, $\omega_{\log}$, Allen–Dynes $T_c$, and Eliashberg $T_c$ against ledgered ranges and smearing picks.
   - Verify `srnh4b6c6` remains treated as `withdrawn` (`valid_for_verdict: false`).
4. **Skeptic Check & Critique Draft:**
   - Have **`rtlab-skeptic`** verify any apparent discrepancy (confirming it is not a smearing, pressure, or unit-conversion misunderstanding).
   - Draft an evidence-grounded critique via `rtlab_prepare_contribution(kind="critique", target=..., problem=...)` naming the exact claim ID, stated vs verified values, DOI or recomputation settings, and settling test. Present to the human operator before filing.

---

## Workflow C: Light-Element Framework & Hydrogen Motif Screening

Combine chemical bonding insight with RT Lab's frequency-resolved coupling framework to understand *why* a crystal family succeeds or fails at 1 bar.

1. **Bonding & Vibrational Motif Analysis (`chemistry`):**
   - Analyze candidate light-element covalent frameworks and hydrogen motifs (for example: $sp^3$ bipartite B–C sodalite/clathrate cages such as `SrB3C3`, cage-guest $\mathrm{NH_4^+}$ or $\mathrm{BH_4^-}$ units, transition-metal $\mathrm{MH_6}$ octahedra as in `Mg2IrH6` / `Mg2RhH6` / `Li2AuH6`, or borohydride networks like `Li2BH6`).
   - Inspect bond lengths, formal charge transfer, metallic vs molecular H–H / X–H bonding, and which vibrational bands sit above $100\text{ meV}$ (where coupling adds the most $T_c$ per unit $\lambda$).
2. **Atlas Context & Fast-Mode Comparison (RT Lab):**
   - Query `rtlab_query_atlas` by `elements`, `has_h`, `min_fast_share`, and `in_bar_only=True` to compare the chemical family against all 27,187 Alexandria spectra and the 30 boron–carbon frameworks that clear $\lambda \ge 0.5$ with $\ge 50\%$ fast share.
   - Check PBE hull stability via `rtlab_pbe_hull_check` for any promising published Alexandria entries.
3. **Two-Mode Demand Modeling & Kill Gates (RT Lab):**
   - Partition the hypothesized coupling into framework modes ($\omega_F \sim 30\text{–}70\text{ meV}$) and light-atom/hydrogen modes ($\omega_H \sim 120\text{–}250\text{ meV}$) in `rtlab_solve_eliashberg(modes=[...])` to compute the minimum hydrogen share and $\lambda_{\text{total}}$ needed to approach 293 K.
   - Open `open_rtlab_workbench(tab="solver")` so the user can interactively drag $\omega_H$, $\lambda_H$, $\omega_F$, $\lambda_F$, and $\mu^*$ and attach snapshots back to chat.
   - Evaluate any published DFT/DFPT numbers with `rtlab_check_gates` (especially Gate 4 `hydrogen_carries >= 0.50` and Gate 5 `strong_coupling`).
4. **Optional Apparatus Context (`cad`):**
   - If the discussion turns to experimental verification (diamond-anvil cell geometry, cryostat thermal paths, four-probe / SQUID sample mounting), use `cad` for mechanical/thermal design — keeping apparatus engineering strictly distinct from superconducting $T_c$ predictions.
5. **Adversarial Gate (`rtlab-skeptic`):**
   - Stress-test the synthesis with `rtlab-skeptic` before summarizing or proposing follow-up calculations.

---

## Workflow D: Multi-Agent Research Swarms

For deep evaluation of a published material family or a batch of recent preprints (when the user explicitly requests parallel subagents or a `/swarm`), split the investigation into four cleanly scoped, read-only roles:

1. **Literature & Bonding Scout** (`scientific-literature` + `chemistry`): gathers primary DOIs, CIFs, pressure/replication status, and covalent/hydride bonding analysis.
2. **Atlas & Thermodynamic Analyst** (`rtlab_query_atlas` + `rtlab_pbe_hull_check`): locates the phase and its neighbors in the 27,187-spectrum Atlas and checks PBE vs PBEsol hull distances and competing decomposition phases.
3. **Eliashberg & Gate Analyst** (`rtlab_solve_eliashberg` + `rtlab_check_gates` + `rtlab_query_ledger`): sweeps $\mu^* \in [0.08, 0.15]$, computes 293 K gaps and 2-mode sensitivity, runs all 6 kill gates, and checks existing RT Lab records/corrections.
4. **Adversarial Reviewer (`rtlab-skeptic`)**: reads the combined findings from roles 1–3 and issues a single `PASS FOR NEXT CALCULATION / HOLD / KILL` verdict plus the strongest counter-argument.

**Swarm safety invariants:**
- Every worker enforces **published materials only** (zero unpublished compositions, private IDs, or private workspace paths).
- Every numeric table tags `evidence` class and `pressure`.
- Only the final coordinator/main agent drafts an operator-reviewed `rtlab_prepare_contribution` artifact — never unattended submission.
