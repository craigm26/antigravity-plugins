#!/usr/bin/env python3
"""RT Lab Antigravity MCP App Server (`rtlab_workbench`).

Provides:
- Pure-NumPy isotropic linearized Eliashberg Tc solver (no SciPy dependency)
- 27,187-spectrum Alexandria PBEsol atlas explorer with compact 48x25 density grid
- Reconciled six-gate ``criteria_rule`` deterministic screening evaluator
- Append-only claims, corrections, and materials ledger browser with history warnings
- Live/cached ``rtlab-runs`` donor board, tolerances, anti-stampede picker & Colab credit math
- Tamper-resistant donor bundle validation (same checks as ``rtlab-runs/judge.py``)
- Alexandria OPTIMADE PBE convex-hull cross-checks (catching PBEsol-only stability traps)
- Operator-reviewed contribution drafting (never submits unattended, refuses unpublished materials)
- Interactive MCP App resource at ``ui://rtlab/workbench.html``
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import sys
import tarfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from mcp import types
from mcp.server.fastmcp import FastMCP

from data_loader import (
    DROPBOX_BASE_URL,
    PORTAL_BASE_URL,
    RTDataLoader,
    SPECTRUM_CATALOG,
    SUBMIT_PORTAL_URL,
    USER_AGENT,
    assert_public_path,
    normalize_spectrum_id,
)
from physics import (
    DEFAULT_MU_SWEEP,
    GATES_SPEC,
    NON_CLAIM_DISCLAIMER,
    PUBLIC_BENEFIT_MISSION,
    TARGET_TC_K,
    allen_dynes_tc,
    downsample_curve,
    evaluate_gates,
    parse_a2f_text,
    solve_spectrum_bundle,
)

DISCLAIMER = NON_CLAIM_DISCLAIMER

APP_URI = "ui://rtlab/workbench.html"
HTML_PATH = Path(os.environ.get("RTLAB_APP_HTML", HERE / "workbench_app.html"))

REPO_SLUG = "craigm26/rtlab-runs"
PORTAL_URL = PORTAL_BASE_URL
DONATE_URL = f"{PORTAL_BASE_URL}/donate/"
PARTNERS_URL = f"{PORTAL_BASE_URL}/partners/"
DROPBOX_URL = DROPBOX_BASE_URL
PARTNER_LABS_URL = f"https://github.com/{REPO_SLUG}/blob/main/PARTNER_LABS.md"
TECHNIQUES_ROADMAP_URL = f"https://github.com/{REPO_SLUG}/blob/main/notes/techniques-roadmap.md"
AUTO_DONOR_COLAB_URL = (
    f"https://colab.research.google.com/github/{REPO_SLUG}/blob/main/notebooks/auto-donor.ipynb"
)
JOB_COLAB_URL_TMPL = (
    f"https://colab.research.google.com/github/{REPO_SLUG}/blob/main/notebooks/{{job}}.ipynb"
)
ISSUES_NEW_URL = f"https://github.com/{REPO_SLUG}/issues/new"
VALID_TRACK_IDS = ("superconductors", "batteries", "climate-catalysts", "clean-magnets", "clean-solar")
OPTIMADE_PBE_URL_TMPL = (
    "https://alexandria.icams.rub.de/pbe/v1/structures/{mid}"
    "?response_fields=chemical_formula_reduced,_alexandria_hull_distance,_alexandria_decomposition"
)

# Colab donor policy constants (matching rtlab-runs/donate/policy.json & donate.py)
COLAB_MACHINES = ("cpu", "cpu-highmem")
CEILING_UNITS_PER_HOUR = {"cpu": 0.25, "cpu-highmem": 0.5}
TYPICAL_UNITS_PER_HOUR = {"cpu": 0.08, "cpu-highmem": 0.26}
TEARDOWN_GRACE_MIN = 12.0
MIN_FLOOR_UNITS = 10.0
MIN_TIMEOUT_MIN = 30
MAX_TIMEOUT_MIN = 240
DEFAULT_TIMEOUT_MIN = 90
TIMEOUT_FACTOR = 2.0

# Bundle judge constants (matching rtlab-runs/judge.py & run.py)
MAX_BUNDLE_FILE = 8_000_000
MAX_BUNDLE_ALL = 40_000_000
UNSTABLE_CM1 = -20.0
FREQ_WITHIN_CM1 = 5.0
RUN_STEPS = [("pw.x", "fit"), ("pw.x", "scf"), ("ph.x", "elph"), ("q2r.x", "q2r"), ("matdyn.x", "matdyn")]
RUN_KEEP = (
    [
        "fit.in",
        "scf.in",
        "elph.in",
        "q2r.in",
        "matdyn.in",
        "fit.out",
        "scf.out",
        "elph.out",
        "q2r.out",
        "matdyn.out",
        "lambda",
        "phonon.dos",
        "run.json",
    ]
    + [f"a2F.dos{i}" for i in range(1, 11)]
)
_CW_RE = re.compile(r"^\s*([A-Za-z0-9_:]+)\s*:\s*([\dmhs.\s]+?)\s*CPU\s+([\dmhs.\s]+?)\s*WALL", re.M)
_JOB_ID_RE = re.compile(r"^[a-z0-9-]{3,40}$")
_ALEXANDRIA_ID_RE = re.compile(r"^[A-Za-z0-9_-]{3,40}$")
_UNPUBLISHED_PATTERNS = (
    re.compile(r"rtlab-private", re.I),
    re.compile(r"\bunpublished\b", re.I),
    re.compile(r"\bprivate\s+(?:candidate|material|structure|cell|compound|composition|ledger)\b", re.I),
    re.compile(r"\bnot\s+(?:yet\s+)?published\b", re.I),
    re.compile(r"\bproprietary\b", re.I),
    re.compile(r"\binternal\s+candidate\b", re.I),
    re.compile(r"\bconfidential\b", re.I),
)
_PUBLISHED_REF_RE = re.compile(
    r"(?:10\.\d{4,9}/\S+|arxiv[:/\s]?\d{4}\.\d{4,5}|agm\d+|mp-\d+|icsd|cod[-\s]?\d+|https?://|doi[:\s])",
    re.I,
)

# Built-in solver presets shared with the MCP App UI
SOLVER_PRESETS: list[dict[str, Any]] = [
    {"id": "mgb2", "label": "MgB₂", "kind": "spectrum", "meta": "benchmark · ~44 K"},
    {"id": "mg2irh6", "label": "Mg₂IrH₆", "kind": "spectrum", "meta": "q4 · 131 K (range 37–144 K q8)"},
    {"id": "li2auh6", "label": "Li₂AuH₆", "kind": "spectrum", "meta": "k12 · 97 K"},
    {"id": "limgauh6", "label": "LiMgAuH₆", "kind": "spectrum", "meta": "k12 · 119 K"},
    {"id": "mg2rhh6", "label": "Mg₂RhH₆", "kind": "spectrum", "meta": "1 bar · 32 K"},
    {"id": "ca2irh6", "label": "Ca₂IrH₆", "kind": "spectrum", "meta": "weak · <1 K"},
    {"id": "al", "label": "Al", "kind": "spectrum", "meta": "benchmark · ~1 K"},
    {
        "id": "two_mode",
        "label": "2-Mode Anchor",
        "kind": "synthetic",
        "meta": "λ=2.3 · ~243 K",
        "modes": [{"omega_mev": 40.0, "coupling": 0.7}, {"omega_mev": 140.0, "coupling": 1.6}],
    },
    {
        "id": "demand_293k",
        "label": "293 K Demand",
        "kind": "synthetic",
        "meta": "synthetic target · λ=2.5",
        "modes": [{"omega_mev": 40.0, "coupling": 0.5}, {"omega_mev": 163.0, "coupling": 2.0}],
    },
]

PANE_META = {
    "ui": {"resourceUri": APP_URI},
    "com.google.antigravity/ui": {
        "entrypoints": [
            {"type": "aux_pane", "title": "RT Lab"},
            {"type": "global", "title": "RT Lab"},
        ]
    },
}
INLINE_META = {"ui": {"resourceUri": APP_URI}}
APP_ONLY_META = {"ui": {"visibility": ["app"]}}

PLACEHOLDER_HTML = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>RT Lab Workbench</title>
  <style>
    body {
      margin: 0; padding: 24px;
      background: var(--color-background-primary, #0f172a);
      color: var(--color-text-primary, #f8fafc);
      font-family: var(--font-sans, system-ui, -apple-system, sans-serif);
      line-height: 1.5;
    }
    .card {
      max-width: 560px; margin: 24px auto; padding: 20px 24px;
      border-radius: 12px;
      background: var(--color-background-secondary, #1e293b);
      border: 1px solid var(--color-border-primary, #334155);
    }
    h1 { margin: 0 0 8px; font-size: 18px; color: #4f6df5; }
    p { margin: 8px 0; font-size: 13px; color: var(--color-text-secondary, #cbd5e1); }
    code { font-family: ui-monospace, monospace; font-size: 12px; }
  </style>
</head>
<body>
  <div class="card">
    <h1>RT Lab · Superconductivity Workbench</h1>
    <p>Model calculations and published data only. No room-temperature superconductor is claimed as found.</p>
    <p>Any discovery from this project will go toward development and licensing dedicated to benefiting humanity through <strong>humanitarian</strong> and <strong>physical-world (environmental)</strong> funds. Donors are not paid and the lab takes no payments.</p>
    <p>Interactive UI bundle <code>server/workbench_app.html</code> is not yet built. All MCP tools remain live.</p>
  </div>
</body>
</html>
"""

LOADER = RTDataLoader()
mcp = FastMCP("rtlab-workbench")


def _result(summary: str, data: dict[str, Any], is_error: bool = False) -> types.CallToolResult:
    return types.CallToolResult(
        content=[types.TextContent(type="text", text=summary)],
        structuredContent=data,
        isError=is_error,
    )


def _html_path() -> Path:
    env_override = os.environ.get("RTLAB_APP_HTML")
    return Path(env_override).expanduser() if env_override else HTML_PATH


# ---------------------------------------------------------------------------
# Internal helpers (reused by tools and unit tests)
# ---------------------------------------------------------------------------


def _available_spectra_list() -> list[dict[str, Any]]:
    out = []
    for key in ("mgb2", "mg2irh6", "li2auh6", "limgauh6", "mg2rhh6", "ca2irh6", "al", "srnh4b6c6"):
        spec = SPECTRUM_CATALOG[key]
        out.append(
            {
                "id": spec["id"],
                "formula": spec["formula"],
                "name": spec["name"],
                "status": spec["status"],
                "lambda_at_pick": spec["default_lambda"],
                "omega_log_mev": spec["default_omega_log_mev"],
                "eliashberg_k": spec["default_eliashberg_k"],
                "allen_dynes_k": spec["default_allen_dynes_k"],
                "literature_ref": spec["literature_ref"],
                "note": spec["note"],
            }
        )
    return out


def _job_est_minutes(times_jobs: dict[str, Any], job_id: str, machine: str) -> tuple[float | None, str]:
    entry = times_jobs.get(job_id)
    if not isinstance(entry, dict):
        return None, "unknown"
    val = entry.get(machine)
    if isinstance(val, (list, tuple)) and val:
        return float(val[0]), str(val[1]) if len(val) > 1 else "estimate"
    if isinstance(val, (int, float)):
        return float(val), "estimate"
    if machine == "cpu" and "cpu-highmem" in entry:
        other = entry["cpu-highmem"]
        ov = float(other[0]) if isinstance(other, (list, tuple)) and other else float(other)
        return round(ov * 2.2, 1), "scaled"
    if machine == "cpu-highmem" and "cpu" in entry:
        other = entry["cpu"]
        ov = float(other[0]) if isinstance(other, (list, tuple)) and other else float(other)
        return round(ov, 1), "scaled"
    return None, "unknown"


def _timeout_minutes(est_min: float | None) -> int:
    if est_min is None or est_min <= 0:
        return DEFAULT_TIMEOUT_MIN
    return max(MIN_TIMEOUT_MIN, min(MAX_TIMEOUT_MIN, math.ceil(round(TIMEOUT_FACTOR * est_min, 9))))


def _build_runs_board_data(
    loader: RTDataLoader,
    pick_recommended: bool = True,
    monthly_units: float = 20.0,
    machine: str = "cpu-highmem",
    floor_units: float = 10.0,
    track: str = "all",
    rng: random.Random | None = None,
) -> dict[str, Any]:
    board, board_src = loader.load_board()
    times, times_src = loader.load_times()
    declared, _ = loader.load_runs_declared()
    tracks_doc, tracks_src = loader.load_tracks()

    warnings: list[str] = []
    tracks_raw = tracks_doc.get("tracks") or []
    valid_track_set = {str(t.get("id")) for t in tracks_raw if t.get("id")} or set(VALID_TRACK_IDS)
    sel_track = str(track or "all").strip().lower()
    if sel_track not in ("all", "") and sel_track not in valid_track_set:
        warnings.append(
            f"Unknown track {track!r}; valid tracks are 'all' or {', '.join(sorted(valid_track_set))}. "
            "Showing all tracks."
        )
        sel_track = "all"
    if not sel_track:
        sel_track = "all"

    sel_machine = str(machine or "cpu-highmem").strip().lower()
    if sel_machine not in COLAB_MACHINES:
        warnings.append(
            f"Machine {machine!r} is not supported (Quantum ESPRESSO jobs are CPU-only; "
            "GPUs cost more and do nothing). Switched to 'cpu-highmem'."
        )
        sel_machine = "cpu-highmem"

    eff_floor = max(MIN_FLOOR_UNITS, float(floor_units))
    if float(floor_units) < MIN_FLOOR_UNITS:
        warnings.append(f"Raised floor_units from {floor_units} to the 10-unit safety minimum.")
    eff_monthly = max(0.0, float(monthly_units))

    agree_by_job = declared.get("agree_within_by_job") or {}
    unstable_rule = declared.get("unstable_rule") or {}
    unstable_thr = float(unstable_rule.get("threshold_cm1", UNSTABLE_CM1))
    unstable_tol = float(unstable_rule.get("agree_within_cm1", FREQ_WITHIN_CM1))
    times_jobs = times.get("jobs") or {}

    jobs_out: list[dict[str, Any]] = []
    donor_map: dict[str, dict[str, Any]] = {}
    track_job_counts: dict[str, int] = {tid: 0 for tid in valid_track_set}
    state_counts = {
        "confirmed": 0,
        "confirmed unstable": 0,
        "needs a second run": 0,
        "open": 0,
        "disputed": 0,
    }
    total_runs = 0
    open_pool: list[str] = []
    second_pool: list[str] = []

    for jid, jinfo in sorted((board.get("jobs") or {}).items()):
        jtrack = str(jinfo.get("track") or "superconductors").strip().lower()
        track_job_counts[jtrack] = track_job_counts.get(jtrack, 0) + 1
        if sel_track != "all" and jtrack != sel_track:
            continue

        state = str(jinfo.get("state", "open"))
        if state in state_counts:
            state_counts[state] += 1
        if state == "open" and _JOB_ID_RE.match(jid):
            open_pool.append(jid)
        elif state == "needs a second run" and _JOB_ID_RE.match(jid):
            second_pool.append(jid)

        recipe = str(jinfo.get("recipe") or ("mgb2" if jid.startswith("mgb2-") else "crystal"))
        agree_within = float(agree_by_job.get(jid, 0.002 if recipe == "mgb2" else 0.01))
        est_cpu, cpu_src = _job_est_minutes(times_jobs, jid, "cpu")
        est_hm, hm_src = _job_est_minutes(times_jobs, jid, "cpu-highmem")
        est_sel = est_cpu if sel_machine == "cpu" else est_hm
        src_sel = cpu_src if sel_machine == "cpu" else hm_src
        timeout_min = _timeout_minutes(est_sel)

        raw_runs = jinfo.get("runs") or []
        runs_clean = []
        confirmed_runs = 0
        for r in raw_runs:
            total_runs += 1
            donor = str(r.get("donor") or "anonymous")
            verdict = str(r.get("verdict") or "unconfirmed")
            if verdict in ("confirmed", "confirmed unstable"):
                confirmed_runs += 1
            d_rec = donor_map.setdefault(
                donor,
                {"donor": donor, "total_runs": 0, "confirmed_runs": 0, "unstable_runs": 0, "jobs": []},
            )
            d_rec["total_runs"] += 1
            if verdict in ("confirmed", "confirmed unstable"):
                d_rec["confirmed_runs"] += 1
            if verdict in ("unstable", "confirmed unstable"):
                d_rec["unstable_runs"] += 1
            if jid not in d_rec["jobs"]:
                d_rec["jobs"].append(jid)
            runs_clean.append(
                {
                    "file": r.get("file"),
                    "donor": donor,
                    "verdict": verdict,
                    "lambda": r.get("lambda"),
                    "lowest_cm1": r.get("lowest_cm1"),
                    "cpu": r.get("cpu"),
                    "total_seconds": r.get("total_seconds"),
                    "finished": r.get("finished"),
                }
            )

        jobs_out.append(
            {
                "id": jid,
                "material": jinfo.get("material", ""),
                "track": jtrack,
                "question": jinfo.get("question", ""),
                "state": state,
                "known_answer": bool(jinfo.get("known_answer", False)),
                "recipe": recipe,
                "agree_within": agree_within,
                "unstable_threshold_cm1": unstable_thr,
                "unstable_agree_within_cm1": unstable_tol,
                "est_minutes_cpu": est_cpu,
                "est_minutes_cpu_highmem": est_hm,
                "est_minutes_selected": est_sel,
                "timing_source": src_sel,
                "timeout_minutes": timeout_min,
                "colab_url": JOB_COLAB_URL_TMPL.format(job=urllib.parse.quote(jid, safe="")),
                "run_count": len(runs_clean),
                "confirmed_count": confirmed_runs,
                "runs": runs_clean,
            }
        )

    tracks_out = []
    for t in tracks_raw:
        tid = str(t.get("id", ""))
        if not tid:
            continue
        tracks_out.append(
            {
                "id": tid,
                "name": t.get("name", tid),
                "short_name": t.get("short_name", t.get("name", tid)),
                "status": t.get("status", "accepting_proposals"),
                "tagline": t.get("tagline", ""),
                "why_humanity": t.get("why_humanity", ""),
                "what_qe_computes": t.get("what_qe_computes", ""),
                "honest_caveat": t.get("honest_caveat", ""),
                "recipes": t.get("recipes", []),
                "job_count": track_job_counts.get(tid, 0),
                "track_url": f"{PORTAL_URL}/tracks/{tid}/",
                "donate_url": f"{DONATE_URL}?track={urllib.parse.quote(tid, safe='')}",
            }
        )

    pool = open_pool if open_pool else second_pool
    recommended_job: dict[str, Any] | None = None
    if pick_recommended and pool:
        chooser = rng or random
        picked = chooser.choice(pool)
        picked_obj = next((j for j in jobs_out if j["id"] == picked), None)
        recommended_job = {
            "id": picked,
            "material": picked_obj["material"] if picked_obj else "",
            "track": picked_obj["track"] if picked_obj else sel_track,
            "state": picked_obj["state"] if picked_obj else "",
            "est_minutes_selected": picked_obj["est_minutes_selected"] if picked_obj else None,
            "colab_url": JOB_COLAB_URL_TMPL.format(job=urllib.parse.quote(picked, safe="")),
            "pool": pool,
            "reason": (
                f"Anti-stampede random pick from {len(pool)} "
                f"{'open' if open_pool else 'needs-a-second-run'} job(s) so donors spread out."
            ),
        }

    # Monthly credit estimate (matching rtlab-runs/donate.py::estimate_runs_remaining)
    ceil_rate = CEILING_UNITS_PER_HOUR[sel_machine]
    typ_rate = TYPICAL_UNITS_PER_HOUR[sel_machine]
    per_job_estimates = []
    worst_costs = []
    typ_costs = []
    for j in jobs_out:
        est_m = j["est_minutes_selected"] if j["est_minutes_selected"] else 30.0
        t_cost = typ_rate * (est_m / 60.0)
        w_cost = ceil_rate * ((j["timeout_minutes"] + TEARDOWN_GRACE_MIN) / 60.0)
        typ_costs.append(t_cost)
        worst_costs.append(w_cost)
        per_job_estimates.append(
            {
                "id": j["id"],
                "track": j["track"],
                "est_minutes": est_m,
                "timeout_minutes": j["timeout_minutes"],
                "typical_units": round(t_cost, 3),
                "worst_case_units": round(w_cost, 3),
            }
        )
    avg_typ = (sum(typ_costs) / len(typ_costs)) if typ_costs else 0.1
    avg_worst = (sum(worst_costs) / len(worst_costs)) if worst_costs else 0.4
    typical_runs = int(eff_monthly // avg_typ) if eff_monthly > 0 and avg_typ > 0 else 0
    worst_runs = int(eff_monthly // avg_worst) if eff_monthly > 0 and avg_worst > 0 else 0

    target_job = recommended_job["id"] if recommended_job else (jobs_out[0]["id"] if jobs_out else "auto")
    track_flag = f" --track {sel_track}" if sel_track != "all" else ""
    donors_sorted = sorted(donor_map.values(), key=lambda d: (-d["total_runs"], d["donor"]))

    return {
        "view": "runs",
        "schema": "rtlab.runs-board.v1",
        "sources": {"board": board_src, "times": times_src, "tracks": tracks_src},
        "note": board.get("note", NON_CLAIM_DISCLAIMER),
        "selected_track": sel_track,
        "tracks": tracks_out,
        "portal_url": PORTAL_URL,
        "donate_url": f"{DONATE_URL}?track={sel_track}" if sel_track != "all" else DONATE_URL,
        "dropbox_url": DROPBOX_URL,
        "submit_portal_url": SUBMIT_PORTAL_URL,
        "partner_labs_url": PARTNER_LABS_URL,
        "partners_url": PARTNERS_URL,
        "techniques_roadmap_url": TECHNIQUES_ROADMAP_URL,
        "summary": {
            "total_jobs": len(jobs_out),
            "confirmed": state_counts["confirmed"],
            "confirmed_unstable": state_counts["confirmed unstable"],
            "needs_second_run": state_counts["needs a second run"],
            "open": state_counts["open"],
            "disputed": state_counts["disputed"],
            "total_runs": total_runs,
        },
        "tolerances": {
            "mgb2_grid_agree_within": 0.002,
            "crystal_agree_within": 0.01,
            "unstable_threshold_cm1": unstable_thr,
            "unstable_agree_within_cm1": unstable_tol,
        },
        "jobs": jobs_out,
        "donors": donors_sorted,
        "recommended_job": recommended_job,
        "auto_donor_colab_url": AUTO_DONOR_COLAB_URL,
        "credit_estimate": {
            "monthly_units": eff_monthly,
            "floor_units": eff_floor,
            "machine": sel_machine,
            "typical_units_per_hour": typ_rate,
            "ceiling_units_per_hour": ceil_rate,
            "avg_typical_units_per_run": round(avg_typ, 3),
            "avg_worst_units_per_run": round(avg_worst, 3),
            "typical_runs_per_month": typical_runs,
            "worst_case_runs_per_month": worst_runs,
            "per_job": per_job_estimates,
        },
        "commands": {
            "install": f"pipx install git+https://github.com/{REPO_SLUG}.git",
            "colab_signin": "pip install google-colab-cli && colab usage",
            "setup_monthly": (
                f"rtlab-donate setup --monthly-units {eff_monthly:g} "
                f"--floor {eff_floor:g} --machine {sel_machine}{track_flag}"
            ),
            "batch_colab": (
                f"rtlab-donate auto{track_flag} --max-runs 4 --budget-units 0.5 "
                f"--machine {sel_machine} --floor {eff_floor:g} --submit"
            ),
            "install_timer": "rtlab-donate timer",
            "single_colab": (
                f"rtlab-donate {target_job} --machine {sel_machine} "
                f"--floor {eff_floor:g} --submit"
            ),
            "local_linux": f"rtlab-donate {target_job}{track_flag if target_job == 'auto' else ''} --local --submit",
            "docker_auto": (
                f"docker build -t rtlab-runner https://github.com/{REPO_SLUG}.git && "
                f'docker run --rm -v "$PWD/out:/out" rtlab-runner {target_job}'
            ),
            "hpc_dry_run": f"python3 infra/batch_runner.py --dry-run{track_flag}",
        },
        "safety_guards": [
            "Balance floor >= 10 compute units (fail-closed)",
            "Hard caps: <= 1 unit/job, <= 2 units/day, and your --monthly-units cap (or <= 5 u/session in Colab batch)",
            "CPU-only (refuses GPUs); SHA-256 verification on every pinned job/notebook",
            "On-VM self-shutdown timer + 30-min local watchdog; zero auto-purchase code path",
        ],
        "warnings": warnings,
        "mission": PUBLIC_BENEFIT_MISSION,
        "disclaimer": NON_CLAIM_DISCLAIMER,
    }


def _query_atlas_impl(
    loader: RTDataLoader,
    formula_query: str = "",
    elements: list[str] | None = None,
    exclude_elements: list[str] | None = None,
    has_h: bool | None = None,
    min_lambda: float = 0.0,
    min_wlog_mev: float = 0.0,
    min_fast_share: float = 0.0,
    max_e_above_hull: float | None = None,
    in_bar_only: bool = False,
    sort_by: str = "lambda",
    limit: int = 25,
) -> dict[str, Any]:
    rows_all, rows_src = loader.load_atlas_rows()
    summary, _ = loader.load_atlas_summary()

    cap_limit = max(1, min(int(limit), 100))
    q = str(formula_query or "").strip().lower()
    req_els = {str(e).strip().capitalize() for e in (elements or []) if str(e).strip()}
    exc_els = {str(e).strip().capitalize() for e in (exclude_elements or []) if str(e).strip()}

    warnings: list[str] = []
    if max_e_above_hull is not None:
        has_any_hull = any(r.get("e_above_hull") is not None for r in rows_all[:50])
        if not has_any_hull:
            warnings.append(
                "Alexandria PBEsol atlas-rows.json omits per-entry IDs and hull distances; "
                "max_e_above_hull could not be filtered here. Use rtlab_pbe_hull_check(alexandria_ids=...) "
                "to check PBE convex hull stability via Alexandria OPTIMADE."
            )

    matched: list[dict[str, Any]] = []
    for r in rows_all:
        if in_bar_only and not r["in_bar"]:
            continue
        if has_h is not None and bool(r["has_h"]) != bool(has_h):
            continue
        if min_lambda > 0.0 and r["lambda"] < min_lambda:
            continue
        if min_wlog_mev > 0.0 and r["wlog_mev"] < min_wlog_mev:
            continue
        if min_fast_share > 0.0 and r["fast_share"] < min_fast_share:
            continue
        if max_e_above_hull is not None and r["e_above_hull"] is not None:
            if r["e_above_hull"] > max_e_above_hull:
                continue
        if q and q not in r["formula_lower"]:
            continue
        if req_els and not req_els.issubset(r["elements"]):
            continue
        if exc_els and (exc_els & r["elements"]):
            continue
        matched.append(r)

    def _safe_wlog(r: dict[str, Any]) -> float:
        w = r["wlog_mev"]
        return w if (math.isfinite(w) and 0.0 <= w <= 500.0) else -1.0

    def _safe_fast(r: dict[str, Any]) -> float:
        fs = r["fast_share"]
        return fs if (math.isfinite(fs) and 0.0 <= fs <= 1.0) else -1.0

    def _row_ad_tc(r: dict[str, Any]) -> float:
        w = r["wlog_mev"]
        w2 = r["w2_mev"]
        if not (math.isfinite(w) and 0.0 < w <= 500.0):
            return 0.0
        w2_safe = w2 if (math.isfinite(w2) and w <= w2 <= 1000.0) else w
        return round(allen_dynes_tc(r["lambda"], w, w2_safe, 0.10), 1)

    sort_key = str(sort_by or "lambda").strip().lower()
    if sort_key in ("wlog", "wlog_mev", "omega_log"):
        matched.sort(key=lambda r: (_safe_wlog(r), r["lambda"]), reverse=True)
    elif sort_key in ("w2", "w2_mev", "omega_2"):
        matched.sort(key=lambda r: (r["w2_mev"] if r["w2_mev"] <= 1000.0 else -1.0, r["lambda"]), reverse=True)
    elif sort_key in ("fast_share", "fast"):
        matched.sort(key=lambda r: (_safe_fast(r), r["lambda"]), reverse=True)
    elif sort_key in ("tc", "tc_allen_dynes", "allen_dynes"):
        matched.sort(key=lambda r: (_row_ad_tc(r), r["lambda"]), reverse=True)
    else:
        sort_key = "lambda"
        matched.sort(key=lambda r: (r["lambda"], _safe_fast(r)), reverse=True)

    # Compact 48x25 density grid over matched spectra (outside bar) + all matched in-bar dots
    nx, ny = 48, 25
    max_lambda_axis = 4.0
    cell_counts: dict[tuple[int, int], int] = {}
    cell_samples: dict[tuple[int, int], list[str]] = {}
    in_bar_dots: list[dict[str, Any]] = []
    matched_with_h = 0

    for r in matched:
        if r["has_h"]:
            matched_with_h += 1
        if r["in_bar"]:
            in_bar_dots.append(
                {
                    "formula": r["formula"],
                    "has_h": r["has_h"],
                    "lambda": round(r["lambda"], 3),
                    "wlog_mev": round(r["wlog_mev"], 2) if r["wlog_mev"] <= 500.0 else None,
                    "w2_mev": round(r["w2_mev"], 2) if r["w2_mev"] <= 1000.0 else None,
                    "fast_share": round(r["fast_share"], 3),
                    "lambda_table": round(r["lambda_table"], 3),
                    "pass_bar": r["pass_bar"],
                    "tc_allen_dynes_k": _row_ad_tc(r),
                }
            )
        else:
            lam_c = min(1.0, max(0.0, r["lambda"] / max_lambda_axis))
            fs_c = min(1.0, max(0.0, r["fast_share"]))
            bi = min(nx - 1, int(lam_c * nx))
            bj = min(ny - 1, int(fs_c * ny))
            key = (bi, bj)
            cell_counts[key] = cell_counts.get(key, 0) + 1
            samps = cell_samples.setdefault(key, [])
            if len(samps) < 3 and r["formula"] not in samps:
                samps.append(r["formula"])

    cells = [
        [bi, bj, cnt, ", ".join(cell_samples[(bi, bj)])]
        for (bi, bj), cnt in sorted(cell_counts.items())
    ]
    max_cell = max(cell_counts.values()) if cell_counts else 0

    rows_page = []
    for r in matched[:cap_limit]:
        rows_page.append(
            {
                "formula": r["formula"],
                "elements": sorted(r["elements"]),
                "has_h": r["has_h"],
                "lambda": round(r["lambda"], 3),
                "wlog_mev": round(r["wlog_mev"], 2) if r["wlog_mev"] <= 500.0 else None,
                "w2_mev": round(r["w2_mev"], 2) if r["w2_mev"] <= 1000.0 else None,
                "fast_share": round(r["fast_share"], 3),
                "lambda_table": round(r["lambda_table"], 3),
                "in_bar": r["in_bar"],
                "pass_bar": r["pass_bar"],
                "tc_allen_dynes_k": _row_ad_tc(r),
            }
        )

    return {
        "view": "atlas",
        "source": summary.get("source", "Alexandria pbesol_ph/3d, CC BY 4.0"),
        "data_origin": rows_src,
        "filters": {
            "formula_query": formula_query,
            "elements": sorted(req_els),
            "exclude_elements": sorted(exc_els),
            "has_h": has_h,
            "min_lambda": min_lambda,
            "min_wlog_mev": min_wlog_mev,
            "min_fast_share": min_fast_share,
            "max_e_above_hull": max_e_above_hull,
            "in_bar_only": in_bar_only,
            "sort_by": sort_key,
            "limit": cap_limit,
        },
        "total_spectra": len(rows_all) or int(summary.get("spectra", 27187)),
        "total_matched": len(matched),
        "summary_counts": {
            "entries": int(summary.get("entries", 83801)),
            "unstable": int(summary.get("unstable", 56505)),
            "spectra": len(rows_all) or int(summary.get("spectra", 27187)),
            "hydrogen": int(summary.get("hydrogen", 6109)),
            "lam_ge_half": int(summary.get("lam_ge_half", 13292)),
            "lam_and_fast_half": int(summary.get("lam_and_fast_half", 30)),
            "pass_all": int(summary.get("pass_all", 0)),
            "matched": len(matched),
            "matched_in_bar": len(in_bar_dots),
            "matched_with_h": matched_with_h,
        },
        "rows": rows_page,
        "density_grid": {
            "nx": nx,
            "ny": ny,
            "max_lambda": max_lambda_axis,
            "bar_lambda": 0.5,
            "bar_fast_share": 0.5,
            "max_cell_count": max_cell,
            "cells": cells,
            "in_bar_dots": in_bar_dots[:120],
        },
        "warnings": warnings,
        "mission": PUBLIC_BENEFIT_MISSION,
        "disclaimer": (
            "Computed PBEsol spectra from Alexandria (CC BY 4.0), not measurements. "
            "30 entries sit in the shaded bar (lambda >= 0.5 and fast_share >= 0.5); "
            "0 entries pass all three pre-registered bars including omega_2 >= 200 meV."
        ),
    }


# ---------------------------------------------------------------------------
# Bundle Judge (exact tamper-resistant replica of rtlab-runs/judge.py + run.py)
# ---------------------------------------------------------------------------


def _rebuild_crystal_inputs(j: dict[str, Any]) -> dict[str, str]:
    n = lambda v: " ".join(map(str, v))
    sp, pos, cell = j["species"], j["positions"], j["cell_angstrom"]
    masses = ", ".join(f"amass({i})={m}" for i, (_, m, _) in enumerate(sp, 1))
    pre = j["prefix"]
    scf = (
        f"&control\n"
        f" calculation='scf', prefix='{pre}', pseudo_dir='.', outdir='./tmp'\n"
        f"/\n"
        f"&system\n"
        f" ibrav=0, nat={len(pos)}, ntyp={len(sp)}, ecutwfc={j['ecutwfc']}, ecutrho={j['ecutrho']},\n"
        f" occupations='smearing', smearing='methfessel-paxton', degauss={j['degauss']}LA2F\n"
        f"/\n"
        f"&electrons\n"
        f" conv_thr=1.0d-11, mixing_beta=0.5\n"
        f"/\n"
        f"ATOMIC_SPECIES\n"
        + "".join(f"{el} {m} {upf}\n" for el, m, upf in sp)
        + "CELL_PARAMETERS angstrom\n"
        + "".join(" ".join(f"{x:.8f}" for x in v) + "\n" for v in cell)
        + "ATOMIC_POSITIONS crystal\n"
        + "".join(f"{el} " + " ".join(f"{x:.8f}" for x in xyz) + "\n" for el, *xyz in pos)
        + "K_POINTS automatic\nKMESH 0 0 0\n"
    )
    q, m = j["q"], j["matdyn"]
    return {
        "fit.in": scf.replace("LA2F", ", la2F=.true.").replace("KMESH", n(j["kfit"])),
        "scf.in": scf.replace("LA2F", "").replace("KMESH", n(j["kscf"])),
        "elph.in": (
            f"Electron-phonon coefficients for {j['material']}\n"
            f"&inputph\n"
            f" tr2_ph=1.0d-14, prefix='{pre}', fildvscf='{pre}dv', {masses}, outdir='./tmp',\n"
            f" fildyn='{pre}.dyn', trans=.true., electron_phonon='interpolated',\n"
            f" el_ph_sigma=0.005, el_ph_nsigma=10, ldisp=.true., nq1={q[0]}, nq2={q[1]}, nq3={q[2]}\n"
            f"/\n"
        ),
        "q2r.in": (
            f"&input\n"
            f" zasr='crystal', fildyn='{pre}.dyn', flfrc='{pre}.fc', la2F=.true.\n"
            f"/\n"
        ),
        "matdyn.in": (
            f"&input\n"
            f" asr='crystal', {masses}, flfrc='{pre}.fc', flfrq='{pre}.freq', la2F=.true.,\n"
            f" dos=.true., fldos='phonon.dos', nk1={m[0]}, nk2={m[1]}, nk3={m[2]}, ndos=200\n"
            f"/\n"
        ),
    }


def _rebuild_job_inputs(j: dict[str, Any]) -> dict[str, str]:
    if j.get("recipe") == "crystal":
        return _rebuild_crystal_inputs(j)
    n = lambda v: " ".join(map(str, v))
    scf = (
        "&control\n"
        " calculation='scf', prefix='mgb2', pseudo_dir='.', outdir='./tmp'\n"
        "/\n"
        "&system\n"
        " ibrav=4, celldm(1)=5.8260, celldm(3)=1.1420, nat=3, ntyp=2, ecutwfc=40.0,\n"
        " occupations='smearing', smearing='methfessel-paxton', degauss=0.02LA2F\n"
        "/\n"
        "&electrons\n"
        " conv_thr=1.0d-10, mixing_beta=0.7\n"
        "/\n"
        "ATOMIC_SPECIES\n"
        "Mg 24.305 Mg.pz-n-vbc.UPF\n"
        "B  10.811 B.pz-vbc.UPF\n"
        "ATOMIC_POSITIONS crystal\n"
        "Mg 0.000000 0.000000 0.000000\n"
        "B  0.333333 0.666667 0.500000\n"
        "B  0.666667 0.333333 0.500000\n"
        "K_POINTS automatic\n"
        "KMESH 0 0 0\n"
    )
    q, m = j["q"], j["matdyn"]
    return {
        "fit.in": scf.replace("LA2F", ", la2F=.true.").replace("KMESH", n(j["kfit"])),
        "scf.in": scf.replace("LA2F", "").replace("KMESH", n(j["kscf"])),
        "elph.in": (
            "Electron-phonon coefficients for MgB2\n"
            "&inputph\n"
            " tr2_ph=1.0d-12, prefix='mgb2', fildvscf='mgb2dv', amass(1)=24.305, amass(2)=10.811, outdir='./tmp',\n"
            " fildyn='mgb2.dyn', trans=.true., electron_phonon='interpolated',\n"
            f" el_ph_sigma=0.005, el_ph_nsigma=10, ldisp=.true., nq1={q[0]}, nq2={q[1]}, nq3={q[2]}\n"
            "/\n"
        ),
        "q2r.in": (
            "&input\n"
            " zasr='simple', fildyn='mgb2.dyn', flfrc='mgb2.fc', la2F=.true.\n"
            "/\n"
        ),
        "matdyn.in": (
            "&input\n"
            " asr='simple', amass(1)=24.305, amass(2)=10.811, flfrc='mgb2.fc', flfrq='mgb2.freq', la2F=.true.,\n"
            f" dos=.true., fldos='phonon.dos', nk1={m[0]}, nk2={m[1]}, nk3={m[2]}, ndos=100\n"
            "/\n"
        ),
    }


def _read_bundle_streamed(path: Path) -> dict[str, str]:
    files: dict[str, str] = {}
    total = 0
    keep_set = set(RUN_KEEP)
    with tarfile.open(path, "r|gz") as tf:
        for member in tf:
            if not member.isfile() or member.name not in keep_set or member.name in files:
                raise ValueError(f"unexpected entry {member.name[:60]!r}")
            total += member.size
            if member.size > MAX_BUNDLE_FILE or total > MAX_BUNDLE_ALL:
                raise ValueError("bundle is too large")
            extracted = tf.extractfile(member)
            if extracted is None:
                raise ValueError(f"unreadable entry {member.name[:60]!r}")
            files[member.name] = extracted.read().decode("utf-8", "replace")
    missing = keep_set - set(files)
    if missing:
        raise ValueError(f"missing {sorted(missing)}")
    return files


def _integrate_qe_a2f(text: str) -> tuple[float, float]:
    rows = [line.split() for line in text.splitlines() if re.match(r"\s*-?\d", line)]
    pts = [(float(r[0]), float(r[1])) for r in rows]
    dw = pts[1][0] - pts[0][0]
    mine = 2.0 * dw * sum(a / w for w, a in pts if w > 0.0)
    m = re.search(r"lambda\s*=\s*([\d.E+-]+)", text)
    if not m:
        raise ValueError("missing printed lambda footer in a2F.dos")
    return mine, float(m.group(1))


def judge_bundle_impl(bundle_path: str, loader: RTDataLoader) -> dict[str, Any]:
    """Tamper-resistant validation of a local donor .tgz bundle (never executes files)."""
    try:
        resolved = assert_public_path(bundle_path)
        if not resolved.is_file():
            raise FileNotFoundError(f"Bundle not found: {resolved}")
        files = _read_bundle_streamed(resolved)
        meta = json.loads(files["run.json"])
        job_id = str(meta.get("job") or "")
        if not _JOB_ID_RE.fullmatch(job_id):
            raise ValueError("bad job id")
        job_raw, job_spec, job_src = loader.load_job_spec_raw(job_id)
        if meta.get("job_sha256") != hashlib.sha256(job_raw).hexdigest():
            raise ValueError("the job file differs from the declared one")
        for name, expected_text in _rebuild_job_inputs(job_spec).items():
            if files[name] != expected_text:
                raise ValueError(f"{name} is not the declared input")
        for _, step in RUN_STEPS:
            if "JOB DONE" not in files[f"{step}.out"]:
                raise ValueError(f"{step} did not finish")
        for step in ("fit", "scf", "elph"):
            if not _CW_RE.search(files[f"{step}.out"]):
                raise ValueError(f"{step}.out has no QE timing summary")

        extra: dict[str, Any] = {}
        if job_spec.get("recipe") == "crystal":
            freqs: list[float] = []
            for blk in files["elph.out"].split("Diagonalizing the dynamical matrix")[1:]:
                q_m = re.search(r"q = \(\s*([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)", blk)
                ws = sorted(
                    float(x)
                    for x in re.findall(
                        r"freq \(\s*\d+\) =\s*[-\d.]+ \[THz\] =\s*([-\d.]+) \[cm-1\]", blk
                    )
                )
                is_gamma = bool(q_m and all(abs(float(x)) < 1e-6 for x in q_m.groups()))
                freqs += ws[3:] if is_gamma else ws
            if not freqs:
                raise ValueError("no phonon frequencies in elph.out")
            extra["lowest_cm1"] = round(min(freqs), 1)
            if min(freqs) < UNSTABLE_CM1:
                submit_url = (
                    f"{ISSUES_NEW_URL}?template=submit-run.yml&"
                    + urllib.parse.urlencode({"title": f"Run: {job_id}"})
                )
                return {
                    "bundle_path": str(resolved),
                    "verdict": "unstable",
                    "job": job_id,
                    "material": job_spec.get("material", ""),
                    "job_source": job_src,
                    "lambda": None,
                    "lowest_cm1": extra["lowest_cm1"],
                    "cpu": str(meta.get("cpu"))[:80],
                    "total_seconds": meta.get("total_seconds"),
                    "finished": str(meta.get("finished"))[:20],
                    "submission_ready": True,
                    "dropbox_url": f"{DROPBOX_URL}/?job={urllib.parse.quote(job_id, safe='')}",
                    "submit_issue_url": submit_url,
                    "why": None,
                    "note": (
                        f"Valid dynamically unstable crystal result (softest mode {extra['lowest_cm1']} cm-1 < "
                        f"{UNSTABLE_CM1} cm-1). Confirms as 'confirmed unstable' when a second independent donor "
                        f"agrees within {FREQ_WITHIN_CM1} cm-1."
                    ),
                }

        lam = [float(x) for x in re.findall(r"lambda\s+(\d+\.\d+)\s+dos", files["lambda"])]
        if len(lam) != 10:
            raise ValueError("lambda table does not have 10 rows")
        for idx, val in enumerate(lam, 1):
            mine, printed = _integrate_qe_a2f(files[f"a2F.dos{idx}"])
            if abs(mine - printed) > 0.005 * abs(printed) or not abs(mine - val) <= job_spec["spectrum_within"] * val:
                raise ValueError(
                    f"row {idx}: the spectrum integrates to {mine:.4f}, the table says {val:.4f}"
                )
        if job_spec.get("known"):
            max_diff = max(abs(a - b) for a, b in zip(lam, job_spec["known"]))
            if max_diff > job_spec["agree_within"]:
                raise ValueError("does not reproduce the known answer")

        submit_url = (
            f"{ISSUES_NEW_URL}?template=submit-run.yml&"
            + urllib.parse.urlencode({"title": f"Run: {job_id}"})
        )
        return {
            "bundle_path": str(resolved),
            "verdict": "unconfirmed",
            "job": job_id,
            "material": job_spec.get("material", ""),
            "job_source": job_src,
            "lambda": lam,
            "lowest_cm1": extra.get("lowest_cm1"),
            "cpu": str(meta.get("cpu"))[:80],
            "total_seconds": meta.get("total_seconds"),
            "finished": str(meta.get("finished"))[:20],
            "submission_ready": True,
            "dropbox_url": f"{DROPBOX_URL}/?job={urllib.parse.quote(job_id, safe='')}",
            "submit_issue_url": submit_url,
            "why": None,
            "note": (
                f"Valid bundle ready for submission. Becomes 'confirmed' when a second independent donor "
                f"agrees in all 10 lambda rows within {job_spec['agree_within']}."
            ),
        }
    except Exception as exc:
        return {
            "bundle_path": str(bundle_path),
            "verdict": "rejected",
            "job": None,
            "material": None,
            "lambda": None,
            "lowest_cm1": None,
            "cpu": None,
            "total_seconds": None,
            "finished": None,
            "submission_ready": False,
            "submit_issue_url": None,
            "why": f"{type(exc).__name__}: {exc}"[:300],
            "note": "Rejected by tamper-resistant validation; do not submit.",
        }


def _fetch_optimade_json(url: str, timeout: int = 20) -> dict[str, Any]:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _has_unpublished_marker(*texts: str) -> str | None:
    joined = "\n".join(str(t or "") for t in texts)
    for pat in _UNPUBLISHED_PATTERNS:
        m = pat.search(joined)
        if m:
            return m.group(0)
    return None


def _extract_gate_inputs_from_record(record: dict[str, Any]) -> dict[str, float | None]:
    """Extract criteria_rule gate quantities from an RT Lab a2f JSON record."""
    chosen = record.get("chosen") or {}
    table = record.get("qe_lambda_table") or []
    sigma = chosen.get("sigma_ry")
    selected = [
        row
        for row in table
        if row.get("lambda_qe") is not None
        and (sigma is None or row.get("sigma_ry") is None or abs(float(row["sigma_ry"]) - float(sigma)) < 1e-8)
    ]
    if not selected:
        selected = [row for row in table if row.get("lambda_qe") is not None]
    dos_vals = [float(r["dos_ef"]) for r in selected if r.get("dos_ef") is not None]
    dos_ef = (sum(dos_vals) / len(dos_vals)) if dos_vals else None

    validity = record.get("validity") or {}
    stress = validity.get("final_stress_kbar")
    lowest_thz = validity.get("lowest_thz")

    hp = record.get("hydrogen_participation") or {}
    h_part = hp.get("value") if isinstance(hp, dict) else None
    lam_gap = None
    if isinstance(hp, dict) and hp.get("lambda_mode_sum") is not None and hp.get("lambda_qe_table"):
        t_lam = float(hp["lambda_qe_table"])
        lam_gap = abs(float(hp["lambda_mode_sum"]) - t_lam) / max(abs(t_lam), 1e-12)
    elif chosen.get("lambda_integrated") is not None and chosen.get("qe_lambda"):
        t_lam = float(chosen["qe_lambda"])
        lam_gap = abs(float(chosen["lambda_integrated"]) - t_lam) / max(abs(t_lam), 1e-12)

    return {
        "dos_at_fermi_level": dos_ef,
        "abs_final_stress_kbar": abs(float(stress)) if stress is not None else None,
        "lowest_phonon_thz": float(lowest_thz) if lowest_thz is not None else None,
        "lambda_gap_relative": round(lam_gap, 5) if lam_gap is not None else None,
        "hydrogen_participation": float(h_part) if h_part is not None else None,
        "lambda_val": float(chosen["lambda_integrated"]) if chosen.get("lambda_integrated") is not None else None,
        "omega_log_mev": float(chosen["omega_log_mev"]) if chosen.get("omega_log_mev") is not None else None,
    }


# ---------------------------------------------------------------------------
# MCP Resource: Interactive Workbench UI
# ---------------------------------------------------------------------------


@mcp.resource(
    APP_URI,
    name="RT Lab Workbench",
    mime_type="text/html;profile=mcp-app",
    meta={"ui": {"prefersBorder": False}},
)
def workbench_html() -> str:
    p = _html_path()
    if p.is_file():
        return p.read_text(encoding="utf-8")
    return PLACEHOLDER_HTML


# ---------------------------------------------------------------------------
# Tool 1: open_rtlab_workbench
# ---------------------------------------------------------------------------


@mcp.tool(name="open_rtlab_workbench", title="RT Lab Workbench", meta=PANE_META)
def open_rtlab_workbench(tab: str = "solver", material: str = "") -> types.CallToolResult:
    """Open the interactive RT Lab Superconductivity Workbench (side pane or full page)."""
    norm_tab = str(tab or "solver").strip().lower()
    if norm_tab not in ("solver", "atlas", "runs", "gates"):
        norm_tab = "solver"
    norm_mat = normalize_spectrum_id(material) if material else ""

    board_data = _build_runs_board_data(LOADER, pick_recommended=True)
    atlas_summary, _ = LOADER.load_atlas_summary()
    gates_doc, _ = LOADER.load_gates()
    corr_doc, _ = LOADER.load_corrections()
    recent_corrections = [
        {
            "id": c.get("id"),
            "date": c.get("date"),
            "type": c.get("type"),
            "was": c.get("was"),
            "now": c.get("now"),
        }
        for c in (corr_doc.get("corrections") or [])[-6:][::-1]
    ]

    bs = board_data["summary"]
    snapshot = {
        "view": "workbench",
        "schema": "rtlab.workbench.v1",
        "tab": norm_tab,
        "material": norm_mat,
        "mission": PUBLIC_BENEFIT_MISSION,
        "disclaimer": NON_CLAIM_DISCLAIMER,
        "board_summary": {
            "total_jobs": bs["total_jobs"],
            "confirmed_jobs": bs["confirmed"],
            "confirmed_unstable_jobs": bs["confirmed_unstable"],
            "needs_second_run_jobs": bs["needs_second_run"],
            "open_jobs": bs["open"],
            "disputed_jobs": bs["disputed"],
            "total_runs": bs["total_runs"],
            "auto_donor_colab_url": AUTO_DONOR_COLAB_URL,
            "recommended_job": board_data["recommended_job"],
        },
        "atlas_summary": {
            "entries": int(atlas_summary.get("entries", 83801)),
            "unstable": int(atlas_summary.get("unstable", 56505)),
            "spectra": int(atlas_summary.get("spectra", 27187)),
            "hydrogen": int(atlas_summary.get("hydrogen", 6109)),
            "lam_ge_half": int(atlas_summary.get("lam_ge_half", 13292)),
            "lam_and_fast_half": int(atlas_summary.get("lam_and_fast_half", 30)),
            "pass_all": int(atlas_summary.get("pass_all", 0)),
            "source": atlas_summary.get("source", "Alexandria pbesol_ph/3d, CC BY 4.0"),
            "note": atlas_summary.get("note", ""),
        },
        "available_spectra": _available_spectra_list(),
        "presets": SOLVER_PRESETS,
        "gates": gates_doc.get("gates", GATES_SPEC),
        "recent_corrections": recent_corrections,
    }
    summary = (
        f"RT Lab Workbench ready (tab={norm_tab}"
        f"{', material=' + norm_mat if norm_mat else ''}). "
        f"Atlas: {snapshot['atlas_summary']['spectra']:,} spectra ({snapshot['atlas_summary']['lam_and_fast_half']} in shaded bar, 0 pass all). "
        f"Runs board: {bs['confirmed']}/{bs['total_jobs']} confirmed, {bs['needs_second_run']} waiting for a second independent run. "
        f"{NON_CLAIM_DISCLAIMER}"
    )
    return _result(summary, snapshot)


# ---------------------------------------------------------------------------
# Tool 2: rtlab_solve_eliashberg
# ---------------------------------------------------------------------------


@mcp.tool(name="rtlab_solve_eliashberg", title="Solve Isotropic Eliashberg Tc", meta=INLINE_META)
def rtlab_solve_eliashberg(
    spectrum_id: str = "",
    modes: list[dict[str, Any]] | None = None,
    omega_mev: list[float] | None = None,
    a2f: list[float] | None = None,
    file_path: str = "",
    mu_star: float = 0.10,
) -> types.CallToolResult:
    """Solve isotropic linearized Matsubara Eliashberg Tc (pure NumPy) + Allen-Dynes + 293 K gap."""
    if not (0.0 <= float(mu_star) <= 0.5):
        return _result(
            f"Invalid mu_star={mu_star}: must be between 0.0 and 0.5.",
            {"view": "solver", "status": "error", "error": "mu_star must lie in [0.0, 0.5]."},
            is_error=True,
        )

    norm_id = normalize_spectrum_id(spectrum_id) if spectrum_id else ""

    # Explicit scientific refusal on withdrawn SrNH4B6C6
    if norm_id == "srnh4b6c6":
        spec = SPECTRUM_CATALOG["srnh4b6c6"]
        payload = {
            "view": "solver",
            "status": "withdrawn",
            "refused": True,
            "spectrum_id": "srnh4b6c6",
            "formula": spec["formula"],
            "label": spec["name"],
            "mu_star": round(float(mu_star), 4),
            "eliashberg_tc_k": None,
            "allen_dynes_tc_k": None,
            "moments": None,
            "mu_sensitivity": [],
            "gap_to_293k": None,
            "curve": [],
            "correction_id": "2026-09-23-srnh4b6c6",
            "withdrawal_reason": spec["withdrawal_reason"],
            "provenance": {
                "source_kind": "withdrawn_record",
                "spectrum_id": "srnh4b6c6",
                "label": spec["name"],
                "formula": spec["formula"],
                "is_measurement": False,
                "converged": False,
                "record_file": spec["record_file"],
                "correction_ids": spec["correction_ids"],
                "literature_ref": spec["literature_ref"],
            },
            "disclaimer": NON_CLAIM_DISCLAIMER,
        }
        return _result(
            f"Refused Tc verdict for withdrawn calculation SrNH4B6C6: {spec['withdrawal_reason']}",
            payload,
        )

    try:
        provenance: dict[str, Any]
        if modes is not None and len(modes) > 0:
            bundle = solve_spectrum_bundle(w=[], a2f=[], mu_star=float(mu_star), modes=modes)
            provenance = {
                "source_kind": "synthetic_modes",
                "spectrum_id": norm_id or "custom_modes",
                "label": f"Custom {len(modes)}-mode model",
                "formula": None,
                "is_measurement": False,
                "converged": None,
                "modes": modes,
                "caveats": "Synthetic discrete-mode model; does not test structural stability or synthesis.",
                "record_file": None,
                "correction_ids": [],
                "literature_ref": None,
            }
        elif norm_id in ("two_mode", "demand_293k"):
            preset = next(p for p in SOLVER_PRESETS if p["id"] == norm_id)
            p_modes = preset["modes"]
            bundle = solve_spectrum_bundle(w=[], a2f=[], mu_star=float(mu_star), modes=p_modes)
            provenance = {
                "source_kind": "synthetic_preset",
                "spectrum_id": norm_id,
                "label": preset["label"],
                "formula": None,
                "is_measurement": False,
                "converged": None,
                "modes": p_modes,
                "caveats": "Synthetic RT Lab model preset; illustrative only, not a real crystal.",
                "record_file": None,
                "correction_ids": [],
                "literature_ref": None,
            }
        elif omega_mev is not None and a2f is not None:
            bundle = solve_spectrum_bundle(w=omega_mev, a2f=a2f, mu_star=float(mu_star))
            provenance = {
                "source_kind": "supplied_arrays",
                "spectrum_id": norm_id or "custom_spectrum",
                "label": norm_id or "Supplied α²F(ω) arrays",
                "formula": None,
                "is_measurement": False,
                "converged": None,
                "caveats": "User-supplied alpha2F(omega) arrays; origin and convergence are unverified.",
                "record_file": None,
                "correction_ids": [],
                "literature_ref": None,
            }
        elif file_path:
            resolved = assert_public_path(file_path)
            if not resolved.is_file():
                raise FileNotFoundError(f"Spectrum file not found: {resolved}")
            w_arr, a_arr = parse_a2f_text(resolved.read_text(encoding="utf-8", errors="replace"))
            bundle = solve_spectrum_bundle(w=w_arr, a2f=a_arr, mu_star=float(mu_star))
            provenance = {
                "source_kind": "local_file",
                "spectrum_id": resolved.stem,
                "label": resolved.name,
                "formula": None,
                "is_measurement": False,
                "converged": None,
                "caveats": "Loaded from local spectrum file; convergence and physical validity are unverified.",
                "record_file": str(resolved),
                "correction_ids": [],
                "literature_ref": None,
            }
        else:
            # Resolve known RT Lab spectrum_id (default to mgb2 if empty)
            target_id = norm_id or "mgb2"
            if target_id not in SPECTRUM_CATALOG:
                valid = ", ".join(sorted(k for k in SPECTRUM_CATALOG if k != "srnh4b6c6"))
                raise KeyError(
                    f"Unknown spectrum_id {spectrum_id!r}. Supported: {valid}, two_mode, demand_293k."
                )
            spec = SPECTRUM_CATALOG[target_id]
            dat_text, dat_src = LOADER.load_spectrum_dat(target_id)
            w_arr, a_arr = parse_a2f_text(dat_text, unit="meV")
            bundle = solve_spectrum_bundle(w=w_arr, a2f=a_arr, mu_star=float(mu_star))
            provenance = {
                "source_kind": "rtlab_computed_spectrum",
                "spectrum_id": target_id,
                "label": spec["name"],
                "formula": spec["formula"],
                "is_measurement": False,
                "converged": False,
                "caveats": spec["note"],
                "record_file": spec["record_file"],
                "data_origin": dat_src,
                "correction_ids": spec.get("correction_ids", []),
                "literature_ref": spec.get("literature_ref"),
            }
    except Exception as exc:
        return _result(
            f"Eliashberg solver error: {exc}",
            {"view": "solver", "status": "error", "error": str(exc)},
            is_error=True,
        )

    payload = {
        "view": "solver",
        "status": "ok",
        "refused": False,
        "spectrum_id": provenance["spectrum_id"],
        "formula": provenance["formula"],
        "label": provenance["label"],
        **bundle,
        "provenance": provenance,
        "disclaimer": NON_CLAIM_DISCLAIMER,
    }
    mom = bundle["moments"]
    gap = bundle["gap_to_293k"]
    summary = (
        f"{provenance['label']} (mu*={bundle['mu_star']:.2f}): "
        f"Eliashberg Tc = {bundle['eliashberg_tc_k']:.1f} K, "
        f"Allen-Dynes Tc = {bundle['allen_dynes_tc_k']:.1f} K | "
        f"lambda = {mom['lambda']:.3f}, omega_log = {mom['omega_log_mev']:.1f} meV, "
        f"fast_share (>=100 meV) = {mom['fast_share_100mev'] * 100:.1f}%. "
        f"293 K gap: {gap['note']} "
        f"[Model calculation, not a measurement.]"
    )
    return _result(summary, payload)


# ---------------------------------------------------------------------------
# Tool 3: rtlab_query_atlas
# ---------------------------------------------------------------------------


@mcp.tool(name="rtlab_query_atlas", title="Query 27,187-Spectrum Alexandria Atlas")
def rtlab_query_atlas(
    formula_query: str = "",
    elements: list[str] | None = None,
    exclude_elements: list[str] | None = None,
    has_h: bool | None = None,
    min_lambda: float = 0.0,
    min_wlog_mev: float = 0.0,
    min_fast_share: float = 0.0,
    max_e_above_hull: float | None = None,
    in_bar_only: bool = False,
    sort_by: str = "lambda",
    limit: int = 25,
) -> types.CallToolResult:
    """Filter all 27,187 Alexandria PBEsol electron-phonon spectra with compact 48x25 density grid."""
    data = _query_atlas_impl(
        LOADER,
        formula_query=formula_query,
        elements=elements,
        exclude_elements=exclude_elements,
        has_h=has_h,
        min_lambda=min_lambda,
        min_wlog_mev=min_wlog_mev,
        min_fast_share=min_fast_share,
        max_e_above_hull=max_e_above_hull,
        in_bar_only=in_bar_only,
        sort_by=sort_by,
        limit=limit,
    )
    top_preview = ", ".join(
        f"{r['formula']} (λ={r['lambda']}, fast={r['fast_share']*100:.0f}%)"
        for r in data["rows"][:5]
    )
    summary = (
        f"Alexandria PBEsol atlas: {data['total_matched']:,} of {data['total_spectra']:,} spectra matched "
        f"({data['summary_counts']['matched_in_bar']} in shaded bar λ>=0.5 & fast>=50%, "
        f"{data['summary_counts']['matched_with_h']:,} with H; 0 pass all 3 pre-registered bars). "
        f"Showing top {len(data['rows'])} sorted by {data['filters']['sort_by']}"
        f"{': ' + top_preview if top_preview else ''}."
    )
    if data["warnings"]:
        summary += " Note: " + " ".join(data["warnings"])
    return _result(summary, data)


# ---------------------------------------------------------------------------
# Tool 4: rtlab_check_gates
# ---------------------------------------------------------------------------


@mcp.tool(name="rtlab_check_gates", title="Evaluate RT Lab 6 Screening Gates")
def rtlab_check_gates(
    dos_at_fermi_level: float | None = None,
    abs_final_stress_kbar: float | None = None,
    lowest_phonon_thz: float | None = None,
    lambda_gap_relative: float | None = None,
    hydrogen_participation: float | None = None,
    lambda_val: float | None = None,
    omega_log_mev: float | None = None,
    record_path: str = "",
) -> types.CallToolResult:
    """Evaluate all 6 reconciled criteria_rule deterministic screening gates in strict order."""
    extracted: dict[str, float | None] = {}
    record_source: str | None = None

    if record_path:
        try:
            # Allow either a short site data filename (e.g. "mg2irh6-a2f.json") or a local public path
            if "/" not in record_path and "\\" not in record_path and record_path.endswith(".json"):
                rec_obj, record_source = LOADER.load_site_json(record_path)
            else:
                resolved = assert_public_path(record_path)
                if not resolved.is_file():
                    raise FileNotFoundError(f"Record file not found: {resolved}")
                rec_obj = json.loads(resolved.read_text(encoding="utf-8"))
                record_source = str(resolved)
            extracted = _extract_gate_inputs_from_record(rec_obj)
        except Exception as exc:
            return _result(
                f"Could not read record_path: {exc}",
                {"view": "gates", "status": "error", "error": str(exc)},
                is_error=True,
            )

    def _pick(explicit: float | None, key: str) -> float | None:
        return explicit if explicit is not None else extracted.get(key)

    res = evaluate_gates(
        dos_at_fermi_level=_pick(dos_at_fermi_level, "dos_at_fermi_level"),
        abs_final_stress_kbar=_pick(abs_final_stress_kbar, "abs_final_stress_kbar"),
        lowest_phonon_thz=_pick(lowest_phonon_thz, "lowest_phonon_thz"),
        lambda_gap_relative=_pick(lambda_gap_relative, "lambda_gap_relative"),
        hydrogen_participation=_pick(hydrogen_participation, "hydrogen_participation"),
        lambda_val=_pick(lambda_val, "lambda_val"),
        omega_log_mev=_pick(omega_log_mev, "omega_log_mev"),
    )
    payload = {
        "view": "gates",
        "record_source": record_source,
        **res,
    }
    summary = (
        f"RT Lab 6-gate criteria_rule evaluation: {res['overall_status']} "
        f"({res['passed_count']} pass, {res['failed_count']} fail, {res['missing_count']} missing"
        f"{'; first failed: ' + res['first_failed_gate'] if res['first_failed_gate'] else ''}). "
        f"Passing means: {res['passing_means']}."
    )
    return _result(summary, payload)


# ---------------------------------------------------------------------------
# Tool 5: rtlab_query_ledger
# ---------------------------------------------------------------------------


@mcp.tool(name="rtlab_query_ledger", title="Query RT Lab Claims & Corrections Ledger")
def rtlab_query_ledger(
    query: str = "",
    claim_id: str = "",
    evidence: str = "",
    include_history: bool = True,
) -> types.CallToolResult:
    """Search claims.json, corrections.json, materials.json, and gates.json with loud history warnings."""
    claims_doc, claims_src = LOADER.load_claims()
    corr_doc, _ = LOADER.load_corrections()
    mat_doc, _ = LOADER.load_materials()
    gates_doc, _ = LOADER.load_gates()

    sources = claims_doc.get("sources") or {}
    claims_map = claims_doc.get("claims") or {}
    corrections_all = corr_doc.get("corrections") or []
    materials_all = mat_doc.get("materials") or []

    q = str(query or "").strip().lower()
    cid_filter = str(claim_id or "").strip().lower()
    ev_filter = str(evidence or "").strip().lower()

    counts = {
        "total_claims": len(claims_map),
        "active_claims": 0,
        "superseded_claims": 0,
        "withdrawn_claims": 0,
        "total_corrections": len(corrections_all),
        "total_materials": len(materials_all),
    }

    matched_claims: list[dict[str, Any]] = []
    for cid, entry in claims_map.items():
        status = str(entry.get("status", "active"))
        if status == "active":
            counts["active_claims"] += 1
        elif status == "superseded":
            counts["superseded_claims"] += 1
        elif status == "withdrawn":
            counts["withdrawn_claims"] += 1

        if cid_filter and cid.lower() != cid_filter:
            continue
        if not include_history and not cid_filter and status in ("superseded", "withdrawn"):
            continue
        ev_class = str(entry.get("evidence", ""))
        if ev_filter and ev_class.lower() != ev_filter:
            continue

        src_key = entry.get("source")
        src_obj = sources.get(src_key, {}) if isinstance(src_key, str) else {}
        haystack = " ".join(
            [
                cid,
                str(entry.get("text", "")),
                str(entry.get("note", "")),
                ev_class,
                status,
                str(entry.get("correction", "")),
                str(entry.get("superseded_by", "")),
                str(src_obj.get("title", "")),
                str(src_obj.get("authors", "")),
                str(src_obj.get("doi", "")),
            ]
        ).lower()
        if q and q not in haystack:
            continue

        warning = None
        if status == "withdrawn":
            warning = (
                f"WITHDRAWN (correction {entry.get('correction', '?')}) — "
                "DO NOT CITE AS ACTIVE."
            )
        elif status == "superseded":
            warning = (
                f"SUPERSEDED by {entry.get('superseded_by', '?')} "
                f"(correction {entry.get('correction', '?')}) — DO NOT CITE AS ACTIVE."
            )

        matched_claims.append(
            {
                "id": cid,
                "value": entry.get("value"),
                "unit": entry.get("unit", ""),
                "evidence": ev_class,
                "kind": entry.get("kind", ""),
                "status": status,
                "text": entry.get("text", ""),
                "note": entry.get("note"),
                "source_key": src_key,
                "source_doi": src_obj.get("doi"),
                "source_authors": src_obj.get("authors"),
                "source_year": src_obj.get("year"),
                "superseded_by": entry.get("superseded_by"),
                "correction": entry.get("correction"),
                "warning": warning,
            }
        )

    # Sort: explicit history warnings visible, active claims cleanly ordered
    matched_claims.sort(
        key=lambda c: (0 if c["status"] == "active" else 1 if c["status"] == "superseded" else 2, c["id"])
    )

    matched_corrections: list[dict[str, Any]] = []
    for corr in corrections_all:
        hay = json.dumps(corr).lower()
        if cid_filter:
            ids_touched = (
                (corr.get("withdrawn_claim_ids") or [])
                + (corr.get("superseded_claim_ids") or [])
                + (corr.get("new_claim_ids") or [])
            )
            if cid_filter not in [x.lower() for x in ids_touched] and cid_filter != str(corr.get("id", "")).lower():
                continue
        elif q and q not in hay:
            continue
        matched_corrections.append(
            {
                "id": corr.get("id"),
                "date": corr.get("date"),
                "type": corr.get("type"),
                "where": corr.get("where", []),
                "was": corr.get("was"),
                "now": corr.get("now"),
                "why": corr.get("why"),
                "withdrawn_claim_ids": corr.get("withdrawn_claim_ids", []),
                "superseded_claim_ids": corr.get("superseded_claim_ids", []),
                "new_claim_ids": corr.get("new_claim_ids", []),
                "reported_by": corr.get("reported_by"),
            }
        )

    matched_materials: list[dict[str, Any]] = []
    for m in materials_all:
        if cid_filter:
            m_cids: list[str] = []
            for grp in ("measurements", "predictions", "computations"):
                for item in m.get(grp) or []:
                    m_cids.extend(item.get("claim_ids") or [])
            if cid_filter not in [x.lower() for x in m_cids]:
                continue
        elif q and q not in json.dumps(m).lower():
            continue
        matched_materials.append(
            {
                "id": m.get("id"),
                "formula": m.get("formula"),
                "name": m.get("name"),
                "status": m.get("status"),
                "measurements": m.get("measurements", []),
                "predictions": m.get("predictions", []),
                "computations": m.get("computations", []),
            }
        )

    hist_hits = [c for c in matched_claims if c["status"] in ("superseded", "withdrawn")]
    payload = {
        "view": "ledger",
        "data_origin": claims_src,
        "filters": {
            "query": query,
            "claim_id": claim_id,
            "evidence": evidence,
            "include_history": include_history,
        },
        "counts": counts,
        "matched_counts": {
            "claims": len(matched_claims),
            "historical_claims": len(hist_hits),
            "corrections": len(matched_corrections),
            "materials": len(matched_materials),
        },
        "claims": matched_claims[:60],
        "corrections": matched_corrections[:30],
        "materials": matched_materials[:20],
        "gates": gates_doc.get("gates", GATES_SPEC),
        "disclaimer": NON_CLAIM_DISCLAIMER,
    }
    warn_note = ""
    if hist_hits:
        tags = ", ".join(f"{c['id']} ({c['status'].upper()})" for c in hist_hits[:4])
        warn_note = f" WARNING — includes non-active historical claim(s): {tags}."
    summary = (
        f"RT Lab ledger query matched {len(matched_claims)} claim(s), "
        f"{len(matched_corrections)} correction(s), and {len(matched_materials)} material(s)."
        f"{warn_note}"
    )
    return _result(summary, payload)


# ---------------------------------------------------------------------------
# Tool 6: rtlab_runs_board
# ---------------------------------------------------------------------------


@mcp.tool(name="rtlab_runs_board", title="Inspect Matter for Humanity & RT Lab Donor Runs Board")
def rtlab_runs_board(
    pick_recommended: bool = True,
    monthly_units: float = 20.0,
    machine: str = "cpu-highmem",
    floor_units: float = 10.0,
    track: str = "all",
) -> types.CallToolResult:
    """Return live/cached donor board, 5 humanitarian research tracks, tolerances, anti-stampede pick & Colab credit estimate."""
    data = _build_runs_board_data(
        LOADER,
        pick_recommended=pick_recommended,
        monthly_units=monthly_units,
        machine=machine,
        floor_units=floor_units,
        track=track,
    )
    s = data["summary"]
    ce = data["credit_estimate"]
    rec = data["recommended_job"]
    sel_track = data["selected_track"]
    rec_text = f" Recommended (anti-stampede): {rec['id']} (~{rec['est_minutes_selected']} min)." if rec else ""
    track_note = f" [track={sel_track}]" if sel_track != "all" else f" ({len(data['tracks'])} tracks on {PORTAL_URL})"
    summary = (
        f"Matter for Humanity / rtlab-runs board{track_note}: {s['confirmed']}/{s['total_jobs']} confirmed, "
        f"{s['confirmed_unstable']} confirmed unstable, {s['needs_second_run']} waiting for a second independent run, "
        f"{s['open']} open ({s['total_runs']} total runs).{rec_text} "
        f"Budget {ce['monthly_units']:g} units/mo on {ce['machine']} (floor {ce['floor_units']:g}): "
        f"~{ce['typical_runs_per_month']} typical / ~{ce['worst_case_runs_per_month']} worst-case runs/month. "
        f"Upload finished .tgz bundles at {DROPBOX_URL} (or {SUBMIT_PORTAL_URL}). "
        f"No room-temperature superconductor is claimed as found. {PUBLIC_BENEFIT_MISSION}"
    )
    return _result(summary, data)


# ---------------------------------------------------------------------------
# Tool 7: rtlab_judge_bundle
# ---------------------------------------------------------------------------


@mcp.tool(name="rtlab_judge_bundle", title="Judge Donated Run Bundle")
def rtlab_judge_bundle(bundle_path: str) -> types.CallToolResult:
    """Run tamper-resistant validation on a local donor .tgz bundle without executing any file in it."""
    res = judge_bundle_impl(bundle_path, LOADER)
    if res["verdict"] == "rejected":
        summary = f"Bundle REJECTED: {res['why']}"
    elif res["verdict"] == "unstable":
        summary = (
            f"Bundle VALID (verdict=unstable) for job {res['job']}: "
            f"softest phonon mode {res['lowest_cm1']} cm-1 (< -20 cm-1). Submission ready."
        )
    else:
        lam = res["lambda"] or []
        summary = (
            f"Bundle VALID (verdict=unconfirmed) for job {res['job']}: "
            f"10-row lambda table [{lam[0]:.4f} .. {lam[-1]:.4f}] passes input & a2F integration checks. "
            "Submission ready."
        )
    return _result(summary, res)


# ---------------------------------------------------------------------------
# Tool 8: rtlab_pbe_hull_check
# ---------------------------------------------------------------------------


@mcp.tool(name="rtlab_pbe_hull_check", title="Check Alexandria PBE Convex Hull")
def rtlab_pbe_hull_check(alexandria_ids: list[str]) -> types.CallToolResult:
    """Query Alexandria's public OPTIMADE /pbe/v1 API to catch PBEsol-only false stability traps."""
    if isinstance(alexandria_ids, str):
        ids_raw = [alexandria_ids]
    else:
        ids_raw = list(alexandria_ids or [])
    if not ids_raw:
        return _result(
            "Provide at least one Alexandria structure ID (e.g. ['agm006188326']).",
            {"view": "hull", "status": "error", "error": "alexandria_ids must not be empty.", "results": []},
            is_error=True,
        )

    capped_ids = [str(x).strip() for x in ids_raw[:25]]
    results: list[dict[str, Any]] = []
    network_available = True

    for mid in capped_ids:
        if not _ALEXANDRIA_ID_RE.fullmatch(mid):
            results.append({"id": mid, "status": "invalid_id", "error": f"Invalid Alexandria ID {mid!r}."})
            continue
        url = OPTIMADE_PBE_URL_TMPL.format(mid=urllib.parse.quote(mid, safe=""))
        try:
            body = _fetch_optimade_json(url, timeout=20)
            entry = body.get("data")
            if not entry:
                results.append(
                    {
                        "id": mid,
                        "status": "not_found",
                        "formula": None,
                        "hull_distance_ev_atom": None,
                        "hull_distance_mev_atom": None,
                        "decomposition": None,
                        "interpretation": "Not present in Alexandria PBE database.",
                    }
                )
                continue
            attrs = entry.get("attributes") or {}
            formula = attrs.get("chemical_formula_reduced")
            hull_ev = attrs.get("_alexandria_hull_distance")
            decomp = attrs.get("_alexandria_decomposition")
            hull_mev = round(1000.0 * float(hull_ev), 1) if hull_ev is not None else None
            if hull_mev is None:
                interp = "Hull distance missing in OPTIMADE response."
            elif hull_mev <= 1.0:
                interp = "On the Alexandria PBE convex hull (<= 1 meV/atom)."
            elif hull_mev <= 50.0:
                interp = f"Metastable near the PBE hull ({hull_mev:.1f} meV/atom)."
            elif hull_mev <= 150.0:
                interp = f"Moderately above PBE hull ({hull_mev:.1f} meV/atom); synthesis risk."
            else:
                interp = (
                    f"Far above PBE hull ({hull_mev:.1f} meV/atom) — likely a PBEsol-only "
                    "false stability trap if listed as stable in PBEsol."
                )
            results.append(
                {
                    "id": mid,
                    "status": "ok",
                    "formula": formula,
                    "hull_distance_ev_atom": round(float(hull_ev), 5) if hull_ev is not None else None,
                    "hull_distance_mev_atom": hull_mev,
                    "on_hull": bool(hull_mev is not None and hull_mev <= 1.0),
                    "near_hull": bool(hull_mev is not None and hull_mev <= 50.0),
                    "decomposition": decomp,
                    "interpretation": interp,
                }
            )
        except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
            network_available = False
            results.append(
                {
                    "id": mid,
                    "status": "offline_error",
                    "error": f"Could not reach Alexandria OPTIMADE /pbe/v1 ({exc})",
                }
            )

    payload = {
        "view": "hull",
        "api": "https://alexandria.icams.rub.de/pbe/v1/structures/{id}",
        "source": "Alexandria (Schmidt et al.), CC BY 4.0",
        "why": (
            "Alexandria phonon/e-ph sets use PBEsol, which has fewer competing phases than PBE. "
            "Hydrides can appear on the PBEsol hull only because competing phases are missing."
        ),
        "network_available": network_available,
        "results": results,
    }
    if not network_available:
        summary = (
            f"Alexandria PBE hull check offline/unreachable for {len(capped_ids)} ID(s). "
            "Check network access or run `python3 tools/pbe_hull.py <id>` on an online machine."
        )
    else:
        parts = []
        for r in results:
            if r["status"] == "ok":
                parts.append(f"{r['id']} ({r['formula']}): {r['hull_distance_mev_atom']} meV/atom")
            else:
                parts.append(f"{r['id']}: {r['status']}")
        summary = "Alexandria PBE convex hull check: " + "; ".join(parts)
    return _result(summary, payload)


# ---------------------------------------------------------------------------
# Tool 9: rtlab_prepare_contribution
# ---------------------------------------------------------------------------


@mcp.tool(name="rtlab_prepare_contribution", title="Prepare Operator-Reviewed Matter for Humanity / RT Lab Contribution")
def rtlab_prepare_contribution(
    kind: str,
    job: str = "",
    monthly_units: float = 20.0,
    floor_units: float = 10.0,
    machine: str = "cpu-highmem",
    board_name: str = "",
    local_mode: bool = False,
    track: str = "",
    max_runs: int = 1,
    budget_units: float = 0.0,
    target: str = "",
    problem: str = "",
    material: str = "",
    doi_or_id: str = "",
    question: str = "",
    pass_fail_rule: str = "",
) -> types.CallToolResult:
    """Draft operator-reviewed donation commands (Colab/local/HPC) or GitHub issue markdown/URLs. NEVER submits unattended."""
    norm_kind = str(kind or "").strip().lower()
    valid_kinds = ("donate_colab", "donate_local", "donate_hpc", "critique", "propose_job")
    if norm_kind not in valid_kinds:
        return _result(
            f"Invalid contribution kind {kind!r}. Choose one of: {', '.join(valid_kinds)}.",
            {
                "kind": norm_kind,
                "status": "error",
                "submitted": False,
                "requires_operator_review": True,
                "error": f"kind must be one of {valid_kinds}",
            },
            is_error=True,
        )

    # Privacy check across all text fields: NEVER allow unpublished/private materials in public drafts
    bad_marker = _has_unpublished_marker(target, problem, material, doi_or_id, question, pass_fail_rule, job, track)
    if bad_marker:
        msg = (
            f"Refused: detected private/unpublished marker ({bad_marker!r}). "
            "Public RT Lab issues, jobs, and PRs accept published materials only; "
            "unpublished or rtlab-private candidates must never appear."
        )
        return _result(
            msg,
            {
                "kind": norm_kind,
                "status": "refused_unpublished",
                "submitted": False,
                "requires_operator_review": True,
                "refusal_reason": msg,
            },
        )

    # Validate board name cleanly if provided
    clean_name = str(board_name or "").strip()
    if clean_name and (len(clean_name) > 60 or any(ord(ch) < 32 for ch in clean_name)):
        return _result(
            "Invalid board_name: must be <= 60 printable characters.",
            {
                "kind": norm_kind,
                "status": "error",
                "submitted": False,
                "requires_operator_review": True,
                "error": "board_name must be <= 60 printable characters",
            },
            is_error=True,
        )

    clean_track = str(track or "").strip().lower()
    if clean_track == "all":
        clean_track = ""
    if clean_track and clean_track not in VALID_TRACK_IDS:
        return _result(
            f"Invalid track {track!r}. Choose one of: {', '.join(VALID_TRACK_IDS)} (or omit for all tracks).",
            {
                "kind": norm_kind,
                "status": "error",
                "submitted": False,
                "requires_operator_review": True,
                "error": f"track must be one of {VALID_TRACK_IDS}",
            },
            is_error=True,
        )

    if norm_kind == "donate_hpc":
        track_flag = f" --track {clean_track}" if clean_track else ""
        org_flag = f' --donor-org "{clean_name}"' if clean_name else ' --donor-org "YourUniversityLab"'
        commands = [
            f"git clone https://github.com/{REPO_SLUG}.git && cd rtlab-runs",
            f"python3 infra/batch_runner.py --dry-run{track_flag}   # inspect SHA-256 verified shard plan",
            f"# Slurm cluster array (set DONOR_ORG and TRACK in env):",
            f"sbatch --array=0-3 infra/slurm_array.sh",
            f"# Or Apptainer / Singularity container image:",
            f"apptainer build rtlab-qe.sif infra/rtlab-qe.def",
            f"# Or Kubernetes IndexedJob:",
            f"kubectl apply -f infra/k8s_indexed_job.yaml",
            f"# Local single-node sharded run + bundle verification:",
            f"python3 infra/batch_runner.py{track_flag}{org_flag} --out ./out",
        ]
        payload = {
            "kind": "donate_hpc",
            "status": "draft_ready",
            "submitted": False,
            "requires_operator_review": True,
            "track": clean_track or "all",
            "donor_org": clean_name or "YourUniversityLab",
            "portal_url": PORTAL_URL,
            "partners_url": PARTNERS_URL,
            "partner_labs_url": PARTNER_LABS_URL,
            "dropbox_url": DROPBOX_URL,
            "submit_portal_url": SUBMIT_PORTAL_URL,
            "commands": commands,
            "confirmation_rule": (
                "Two-Independent-Institutions rule: all runs produced under one institutional "
                "donor_org or GitHub account count as ONE independent identity and never self-confirm."
            ),
            "mission": PUBLIC_BENEFIT_MISSION,
            "disclaimer": NON_CLAIM_DISCLAIMER,
        }
        summary = (
            f"Prepared operator-reviewed Partner Lab / HPC cluster commands (track={clean_track or 'all'}, "
            f"not executed or submitted). Full guide at {PARTNERS_URL} and {PARTNER_LABS_URL}. "
            f"No material is claimed as found. {PUBLIC_BENEFIT_MISSION}"
        )
        return _result(summary, payload)

    if norm_kind in ("donate_colab", "donate_local"):
        board_data = _build_runs_board_data(
            LOADER,
            pick_recommended=True,
            monthly_units=monthly_units,
            machine=machine,
            floor_units=floor_units,
            track=clean_track or "all",
        )
        eff_machine = board_data["credit_estimate"]["machine"]
        eff_floor = board_data["credit_estimate"]["floor_units"]
        eff_monthly = board_data["credit_estimate"]["monthly_units"]
        known_ids = {j["id"] for j in board_data["jobs"]}
        chosen_job = job.strip() if job and job.strip() in known_ids else (
            board_data["recommended_job"]["id"] if board_data["recommended_job"] else "auto"
        )
        name_flag = f' --name "{clean_name}"' if clean_name else ""
        track_flag = f" --track {clean_track}" if clean_track else ""
        eff_max_runs = max(1, min(10, int(max_runs or 1)))
        eff_budget = max(0.0, min(2.0, float(budget_units or 0.0)))
        is_local = norm_kind == "donate_local" or bool(local_mode)

        if is_local:
            commands = [
                f"docker build -t rtlab-runner https://github.com/{REPO_SLUG}.git",
                f'docker run --rm -v "$PWD/out:/out" rtlab-runner {chosen_job}',
                f"# Or on native Linux without Docker:",
                f"pipx install git+https://github.com/{REPO_SLUG}.git",
                f"rtlab-donate {chosen_job}{track_flag if chosen_job == 'auto' else ''} --local{name_flag} --submit",
            ]
            checklist = [
                "Runs Quantum ESPRESSO 7.4 on your own CPU (zero Colab account or units needed).",
                f"Upload one or multiple finished .tgz files at {DROPBOX_URL} (or {SUBMIT_PORTAL_URL}), or submit via --submit PR.",
                "Validates output locally with judge.py before opening a PR (or omit --submit to keep .tgz locally).",
                "All donated bundles are published under CC BY 4.0.",
                f"Public-benefit mission: No room-temperature superconductor is claimed as found. {PUBLIC_BENEFIT_MISSION}",
            ]
            url = f"{ISSUES_NEW_URL}?template=submit-run.yml&" + urllib.parse.urlencode({"title": f"Run: {chosen_job}"})
            payload = {
                "kind": "donate_local",
                "status": "draft_ready",
                "submitted": False,
                "requires_operator_review": True,
                "job": chosen_job,
                "track": clean_track or "all",
                "board_name": clean_name or "anonymous",
                "portal_url": PORTAL_URL,
                "donate_url": board_data["donate_url"],
                "dropbox_url": DROPBOX_URL,
                "submit_portal_url": SUBMIT_PORTAL_URL,
                "commands": commands,
                "submit_issue_url": url,
                "checklist": checklist,
                "warnings": board_data["warnings"],
                "mission": PUBLIC_BENEFIT_MISSION,
                "disclaimer": NON_CLAIM_DISCLAIMER,
            }
            summary = (
                f"Prepared local/Docker donation commands for `{chosen_job}` (track={clean_track or 'all'}, not executed or submitted). "
                f"Upload finished .tgz bundles at {DROPBOX_URL} or review and run locally when ready. "
                f"No material is claimed as found. {PUBLIC_BENEFIT_MISSION}"
            )
            return _result(summary, payload)

        batch_budget_flag = f" --budget-units {eff_budget:g}" if eff_budget > 0 else " --budget-units 0.5"
        commands = [
            f"pipx install git+https://github.com/{REPO_SLUG}.git",
            "pip install google-colab-cli && colab usage",
            "gh auth login",
            (
                f"rtlab-donate setup --monthly-units {eff_monthly:g} "
                f"--floor {eff_floor:g} --machine {eff_machine}{track_flag}{name_flag}"
            ),
            "rtlab-donate timer   # optional: daily auto-run + 30-min watchdog",
            f"# Or run a bounded bulk batch right now ({eff_max_runs} run(s), fail-closed credit budget):",
            (
                f"rtlab-donate auto{track_flag} --max-runs {eff_max_runs}{batch_budget_flag} "
                f"--machine {eff_machine} --floor {eff_floor:g}{name_flag} --submit"
            ),
        ]
        if chosen_job != "auto":
            commands.extend(
                [
                    f"# Or run one specific job now:",
                    (
                        f"rtlab-donate {chosen_job} --machine {eff_machine} "
                        f"--floor {eff_floor:g}{name_flag} --submit"
                    ),
                ]
            )
        payload = {
            "kind": "donate_colab",
            "status": "draft_ready",
            "submitted": False,
            "requires_operator_review": True,
            "job": chosen_job,
            "track": clean_track or "all",
            "max_runs": eff_max_runs,
            "budget_units": eff_budget if eff_budget > 0 else 0.5,
            "board_name": clean_name or "anonymous",
            "portal_url": PORTAL_URL,
            "donate_url": board_data["donate_url"],
            "dropbox_url": DROPBOX_URL,
            "submit_portal_url": SUBMIT_PORTAL_URL,
            "auto_donor_colab_url": AUTO_DONOR_COLAB_URL,
            "job_colab_url": (
                JOB_COLAB_URL_TMPL.format(job=urllib.parse.quote(chosen_job, safe=""))
                if chosen_job != "auto"
                else AUTO_DONOR_COLAB_URL
            ),
            "credit_estimate": board_data["credit_estimate"],
            "commands": commands,
            "safety_guards": board_data["safety_guards"],
            "warnings": board_data["warnings"],
            "mission": PUBLIC_BENEFIT_MISSION,
            "disclaimer": NON_CLAIM_DISCLAIMER,
        }
        ce = board_data["credit_estimate"]
        summary = (
            f"Prepared operator-reviewed Colab donation plan for `{chosen_job}` (track={clean_track or 'all'}, "
            f"{ce['monthly_units']:g} units/mo, floor {ce['floor_units']:g}, {ce['machine']} -> "
            f"~{ce['typical_runs_per_month']} typical / ~{ce['worst_case_runs_per_month']} worst-case runs/mo). "
            f"1-click browser guide: {board_data['donate_url']} · Bulk dropbox: {DROPBOX_URL}. Not executed or submitted. "
            f"No material is claimed as found. {PUBLIC_BENEFIT_MISSION}"
        )
        return _result(summary, payload)

    if norm_kind == "critique":
        corr_doc, _ = LOADER.load_corrections()
        corrections_all = corr_doc.get("corrections") or []
        t_clean = str(target or "").strip()
        p_clean = str(problem or "").strip()
        tokens = {
            tok
            for tok in re.findall(r"[a-z0-9_-]{3,}", f"{t_clean} {p_clean}".lower())
            if tok not in {"the", "and", "for", "with", "that", "this", "from", "not", "wrong", "claim", "data"}
        }
        already_corrected = []
        for c in corrections_all:
            c_id = str(c.get("id", "")).lower()
            c_ids = {
                x.lower()
                for x in (
                    (c.get("withdrawn_claim_ids") or [])
                    + (c.get("superseded_claim_ids") or [])
                    + (c.get("new_claim_ids") or [])
                )
            }
            c_blob = f"{c_id} {c.get('was', '')} {c.get('now', '')} {' '.join(c.get('where') or [])}".lower()
            direct = bool(t_clean and (t_clean.lower() == c_id or t_clean.lower() in c_ids or t_clean.lower() in c_blob))
            overlap = sum(1 for tok in tokens if tok in c_blob)
            if direct or (len(tokens) >= 2 and overlap >= 2):
                already_corrected.append(
                    {
                        "id": c.get("id"),
                        "date": c.get("date"),
                        "type": c.get("type"),
                        "was": c.get("was"),
                        "now": c.get("now"),
                    }
                )

        title = f"Critique: {t_clean or '<target section, claim id, or job id>'}"
        credit = clean_name or "Yes"
        markdown = (
            f"### What you are criticizing\n{t_clean or '<claim id, page section, or job id>'}\n\n"
            f"### What is wrong\n{p_clean or '<describe the discrepancy with source or calculation>'}\n\n"
            f"### What result would settle it\n{question.strip() or '<state the specific calculation or check>'}\n\n"
            f"### Who wrote this\nA person with an AI agent\n\n"
            f"### Checked by a person before filing\nYes (pending operator review before clicking Submit)\n\n"
            f"### Credit by name\n{credit}\n"
        )
        issue_url = (
            f"{ISSUES_NEW_URL}?template=critique.yml&"
            + urllib.parse.urlencode(
                {
                    "title": title,
                    "target": t_clean,
                    "problem": p_clean,
                    "who": "A person with an AI agent",
                    "credit_by_name": credit,
                }
            )
        )
        warnings = []
        if already_corrected:
            warnings.append(
                f"Found {len(already_corrected)} potentially overlapping entry/entries in corrections.json "
                f"({', '.join(c['id'] for c in already_corrected[:3])}). Verify this critique is not already addressed."
            )
        payload = {
            "kind": "critique",
            "status": "draft_ready",
            "submitted": False,
            "requires_operator_review": True,
            "title": title,
            "issue_url": issue_url,
            "markdown": markdown,
            "already_corrected_matches": already_corrected[:5],
            "warnings": warnings,
            "mission": PUBLIC_BENEFIT_MISSION,
            "disclaimer": NON_CLAIM_DISCLAIMER,
        }
        summary = (
            f"Drafted operator-reviewed critique issue for `{t_clean or 'unspecified target'}` "
            f"(not submitted). "
            + (f"Warning: {len(already_corrected)} possible match(es) already in corrections.json." if already_corrected else "No duplicate found in corrections.json.")
            + f" No material is claimed as found. {PUBLIC_BENEFIT_MISSION}"
        )
        return _result(summary, payload)

    # kind == "propose_job"
    mat_clean = str(material or "").strip()
    ref_clean = str(doi_or_id or "").strip()
    q_clean = str(question or "").strip()
    rule_clean = str(pass_fail_rule or "").strip()

    if not ref_clean or not _PUBLISHED_REF_RE.search(ref_clean):
        msg = (
            "Refused job proposal: a published public reference (DOI, arXiv ID, Alexandria agm..., "
            "Materials Project mp-..., ICSD/COD ID, or public URL) is mandatory in doi_or_id. "
            "Unpublished or private candidates are strictly disallowed on rtlab-runs."
        )
        return _result(
            msg,
            {
                "kind": "propose_job",
                "status": "refused_unpublished",
                "submitted": False,
                "requires_operator_review": True,
                "refusal_reason": msg,
            },
        )

    missing_fields = [
        name
        for name, val in (("material", mat_clean), ("question", q_clean), ("pass_fail_rule", rule_clean))
        if not val
    ]
    track_label = clean_track or "superconductors"
    tol_line = (
        "agree_within = 0.01 (or 5 cm-1 for dynamically unstable soft modes)"
        if track_label == "superconductors"
        else "property recipe tolerances (total_energy_ry, pressure_kbar, band_gap_ev, magnetization_bohr)"
    )
    title = f"Job proposal [{track_label}]: {mat_clean or '<published material>'}"
    markdown = (
        f"### Research track\n{track_label}\n\n"
        f"### Material and conditions\n{mat_clean or '<formula, space group, pressure>'}\n\n"
        f"### Published source (DOI or Alexandria ID)\n{ref_clean}\n\n"
        f"### Published CIF or structure source\n<paste published CIF/POSCAR link or lattice + Wyckoff coordinates>\n\n"
        f"### Concrete scientific question\n{q_clean or '<one specific falsifiable question>'}\n\n"
        f"### Pre-registered pass/fail rule\n{rule_clean or '<quantitative pass/fail threshold fixed before running>'}\n\n"
        f"### Confirmation tolerance\n{tol_line}\n\n"
        f"### Published-material confirmation\n"
        f"- [ ] This material and crystal structure are already published in a public paper or database.\n"
        f"- [ ] I understand that all issues, job files, and donated outputs on this board are public under CC BY 4.0.\n"
    )
    issue_url = (
        f"{ISSUES_NEW_URL}?template=propose-job.yml&"
        + urllib.parse.urlencode(
            {
                "title": title,
                "track": track_label,
                "material": mat_clean,
                "source": ref_clean,
                "question": q_clean,
                "rule": rule_clean,
            }
        )
    )
    payload = {
        "kind": "propose_job",
        "status": "draft_ready" if not missing_fields else "draft_incomplete",
        "submitted": False,
        "requires_operator_review": True,
        "track": track_label,
        "title": title,
        "issue_url": issue_url,
        "markdown": markdown,
        "missing_fields": missing_fields,
        "warnings": (
            [f"Complete missing required fields before filing: {', '.join(missing_fields)}."]
            if missing_fields
            else []
        ),
        "mission": PUBLIC_BENEFIT_MISSION,
        "disclaimer": NON_CLAIM_DISCLAIMER,
    }
    summary = (
        f"Drafted pre-registered job proposal for `{mat_clean or 'material'}` (source: {ref_clean}; not submitted)."
        + (f" Missing fields to fill before filing: {', '.join(missing_fields)}." if missing_fields else " Ready for operator review.")
        + f" No material is claimed as found. {PUBLIC_BENEFIT_MISSION}"
    )
    return _result(summary, payload)


# ---------------------------------------------------------------------------
# Tool 10a & 10b: App-only tools (hidden from model; callable by MCP App UI)
# ---------------------------------------------------------------------------


@mcp.tool(name="app_get_spectrum_detail", title="Get Spectrum Detail (App Only)", meta=APP_ONLY_META)
def app_get_spectrum_detail(spectrum_id: str) -> types.CallToolResult:
    """Return rich stored record detail (smearing table, band shares, convergence, curve) for the MCP App UI."""
    norm_id = normalize_spectrum_id(spectrum_id)
    if norm_id == "srnh4b6c6":
        spec = SPECTRUM_CATALOG["srnh4b6c6"]
        data = {
            "spectrum_id": "srnh4b6c6",
            "status": "withdrawn",
            "refused": True,
            "name": spec["name"],
            "formula": spec["formula"],
            "correction_id": "2026-09-23-srnh4b6c6",
            "withdrawal_reason": spec["withdrawal_reason"],
            "curve": [],
            "analysis_by_smearing": [],
        }
        return _result("SrNH4B6C6 is withdrawn (2026-09-23-srnh4b6c6).", data)

    if norm_id not in SPECTRUM_CATALOG:
        return _result(
            f"Unknown spectrum_id: {spectrum_id!r}",
            {"spectrum_id": norm_id, "status": "error", "error": f"Unknown spectrum_id: {spectrum_id!r}"},
            is_error=True,
        )

    spec = SPECTRUM_CATALOG[norm_id]
    record, rec_src = LOADER.load_spectrum_record(norm_id)
    curve: list[dict[str, float]] = []
    try:
        dat_text, _ = LOADER.load_spectrum_dat(norm_id)
        w_arr, a_arr = parse_a2f_text(dat_text, unit="meV")
        curve = downsample_curve(w_arr, a_arr, max_points=160)
    except Exception:
        curve = []

    rec = record or {}
    chosen = rec.get("chosen") or {}
    data = {
        "spectrum_id": norm_id,
        "status": "active",
        "refused": False,
        "name": rec.get("name", spec["name"]),
        "formula": spec["formula"],
        "record_source": rec_src,
        "literature_ref": spec.get("literature_ref"),
        "note": spec.get("note"),
        "convergence_status": rec.get("convergence_status"),
        "reading": rec.get("reading"),
        "bands": rec.get("bands"),
        "hydrogen_bands": rec.get("hydrogen_bands"),
        "hydrogen_share": rec.get("hydrogen_share"),
        "hydrogen_participation": rec.get("hydrogen_participation"),
        "validity": rec.get("validity"),
        "k_convergence": rec.get("k_convergence"),
        "later_run": rec.get("later_run"),
        "chosen": chosen,
        "analysis_by_smearing": rec.get("analysis_by_smearing") or [],
        "qe_lambda_table": rec.get("qe_lambda_table") or [],
        "curve": curve,
        "disclaimer": NON_CLAIM_DISCLAIMER,
    }
    return _result(f"Loaded spectrum detail for {data['name']}.", data)


@mcp.tool(name="app_atlas_slice", title="Slice Alexandria Atlas (App Only)", meta=APP_ONLY_META)
def app_atlas_slice(
    formula_query: str = "",
    elements: list[str] | None = None,
    exclude_elements: list[str] | None = None,
    has_h: bool | None = None,
    min_lambda: float = 0.0,
    min_wlog_mev: float = 0.0,
    min_fast_share: float = 0.0,
    max_e_above_hull: float | None = None,
    in_bar_only: bool = False,
    sort_by: str = "lambda",
    limit: int = 25,
) -> types.CallToolResult:
    """App-only wrapper around rtlab_query_atlas for interactive UI filtering without polluting model history."""
    data = _query_atlas_impl(
        LOADER,
        formula_query=formula_query,
        elements=elements,
        exclude_elements=exclude_elements,
        has_h=has_h,
        min_lambda=min_lambda,
        min_wlog_mev=min_wlog_mev,
        min_fast_share=min_fast_share,
        max_e_above_hull=max_e_above_hull,
        in_bar_only=in_bar_only,
        sort_by=sort_by,
        limit=limit,
    )
    return _result(f"Atlas slice: {data['total_matched']:,} matched.", data)


if __name__ == "__main__":
    mcp.run()
