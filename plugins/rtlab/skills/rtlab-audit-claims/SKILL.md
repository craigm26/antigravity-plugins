---
name: rtlab-audit-claims
description: >-
  Audit RT Lab's public scientific claims ledger (claims.json, corrections.json, materials.json,
  gates.json, manifest.json) and draft evidence-grounded critiques or corrections for human
  review. Use when checking whether a number on craigmerry.com/rtlab is accurate, verifying
  active vs superseded vs withdrawn status, checking DOIs and recomputations, or preparing a
  critique issue for craigm26/rtlab-runs.
---

# RT Lab Claims & Corrections Audit Runbook

Audit RT Lab's public record systematically and draft honest, high-signal critiques for human operator review. RT Lab treats accepted critiques as append-only dated entries in `corrections.json`, preserving old values beside replacements.

## Step 1: Read the Ledger & Corrections History First (`rtlab_query_ledger`)

Always check `corrections.json` **before** drafting any critique so you do not re-report an already corrected or withdrawn claim:

- Call `rtlab_query_ledger(query=..., claim_id=..., evidence=..., include_history=True)` (or open `open_rtlab_workbench(tab="gates")` to browse the ledger interactively).
- Inspect every matching entry's:
  1. **`status`:**
     - `active` — current claim eligible for quotation and auditing.
     - `superseded` — historical value replaced by `superseded_by` (check the named `correction` id; never quote as current!).
     - `withdrawn` — invalidated value (e.g., `2026-09-23-srnh4b6c6` unrelaxed `srnh4b6c6` first $\alpha^2 F$ run; `valid_for_verdict: false`). Never quote as active evidence.
  2. **`evidence` class:** `measured`, `measured_unconfirmed`, `predicted_literature`, `computed_here`, `synthetic_model`, `target`, or `withdrawn`.
  3. **Source metadata:** DOI, journal, year, or local record path under `data/`.

## Step 2: Check Common Audit Failure Modes

Systematically inspect the target claim(s) for these concrete error classes:

1. **Evidence-class or label conflation:** Is a `computed_here` DFT result or `synthetic_model` solver value described as a measurement? Is a single unrepeated report (`measured_unconfirmed`, e.g., pressure-quenched Hg-1223 at 151 K) phrased as an independently confirmed record (133 K)?
2. **Pressure mismatch:** Are values at different pressures compared directly (e.g., `Mg2RhH6` 1 bar computation vs 30 GPa measurement, or `H3S` 155 GPa measurement vs 200 GPa calculation)?
3. **DOI / primary-source mismatch:** If Antigravity's **Scientific Literature** plugin is available (or primary citation verification is requested), verify the exact DOI points to the right paper and that quoted values match the primary text and units (avoiding wrong-DOI errors like `2026-12-10-citation-check`).
4. **Recomputation discrepancy (`rtlab_solve_eliashberg` + `rtlab_check_gates`):**
   - For `computed_here` spectra (`al`, `mgb2`, `mg2irh6`, `li2auh6`, `limgauh6`, `mg2rhh6`, `ca2irh6`), recompute $\lambda$, $\omega_{\log}$, Allen–Dynes $T_c$, and Eliashberg $T_c$ via `rtlab_solve_eliashberg(spectrum_id=...)` and verify consistency with the ledgered smearing range and chosen pick.
   - Check validity and relaxation/phonon/participation numbers against the 6 reconciled `criteria_rule` gates via `rtlab_check_gates`.
5. **Smearing & convergence honesty:** Does a quoted single number hide an unsettled $k$/$q$-mesh or smearing spread (as `2026-12-10-mg2irh6-q8`, `2026-12-10-ca2irh6`, and `2026-12-10-front-review` caught)?
6. **Manifest integrity (local or fetched files):** When auditing files from `https://craigmerry.com/rtlab/data/manifest.json`, confirm file SHA-256 hashes, schema versions, and `material_claimed: false` / `measurements_by_this_project: 0` invariants.

## Step 3: Self-Audit with `rtlab-skeptic`

Before proposing a critique, run your findings past the read-only **`rtlab-skeptic`** subagent to confirm:
- The point is not already addressed in `corrections.json`.
- Your units (K, meV, $\text{cm}^{-1}$, THz, Ry), $\mu^*$, smearing index, and pressure match apples-to-apples.
- Your proposed settling test is concrete and falsifiable.

## Step 4: Draft the Critique for Human Review (`rtlab_prepare_contribution`)

Call:
```text
rtlab_prepare_contribution(
  kind="critique",
  target="<exact claim_id, page section, data/... path, or job id>",
  problem="<stated value, verified/computed value, DOI or settings+output, and what result would settle it>"
)
```

Verify the draft satisfies every field of `craigm26/rtlab-runs/.github/ISSUE_TEMPLATE/critique.yml`:
1. **What you are criticizing** (exact claim ID / file path / job ID).
2. **What is wrong** (both numbers + DOI or calculation settings/output).
3. **What result would settle it.**
4. **Who wrote it:** honestly state `An AI agent` or `A person with an AI agent` (naming the agent and operator).
5. **Checked by a person before filing:** `Yes` **only after** the human operator actually reviews and approves the draft.
6. **Credit by name:** ask the operator whether to enter `Yes`, `No` (anonymous), or a specific credit name for `corrections.json`.

**Strict prohibitions:**
- **Never file a critique unattended or in bulk.** Always hand the complete draft and prefilled URL to the operator.
- **Never include unpublished candidate materials** or anything private in a public critique.
