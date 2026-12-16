"""Hybrid local/remote/cached public data loader for RT Lab MCP Server.

Resolution order for public RT Lab site data:
1. ``RTLAB_SITE_DATA`` env var (if set and directory exists)
2. Local checkout ``/home/craigm26/projects/craigm26/personalsite-rtlab/public/rtlab/data`` (if present)
3. Cached copy in ``RTLAB_DATA_DIR/site/<relpath>``
4. Remote fetch from ``https://craigmerry.com/rtlab/data/<relpath>`` (cached atomically)
5. Compact bundled offline fallback metadata

Resolution order for public ``rtlab-runs`` files:
1. ``RTLAB_RUNS_DIR`` env var (if set and directory exists)
2. Local checkout ``/home/craigm26/projects/craigm26/rtlab-runs`` (if present)
3. Cached copy in ``RTLAB_DATA_DIR/runs/<relpath>``
4. Remote fetch from ``https://raw.githubusercontent.com/craigm26/rtlab-runs/main/<relpath>`` (cached atomically)
5. Site snapshot fallback (``runs-board.json``, ``runs-times.json``) or bundled offline fallback

Privacy invariant: this module NEVER reads, inspects, or exposes anything from
``rtlab-private``. Any explicit file path pointing into ``rtlab-private`` is rejected.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from physics import CLAIM_REQUIRES, GATES_SPEC, PASSING_MEANS

SITE_BASE_URL = "https://craigmerry.com/rtlab/data/"
PORTAL_BASE_URL = "https://matterforhumanity.org"
DROPBOX_BASE_URL = "https://submit.craigmerry.com"
SUBMIT_PORTAL_URL = "https://submit.matterforhumanity.org"
RUNS_BASE_URL = "https://raw.githubusercontent.com/craigm26/rtlab-runs/main/"
DEFAULT_LOCAL_SITE_DATA = Path("/home/craigm26/projects/craigm26/personalsite-rtlab/public/rtlab/data")
DEFAULT_LOCAL_RUNS_DIR = Path("/home/craigm26/projects/craigm26/rtlab-runs")
USER_AGENT = "rtlab-antigravity-plugin/0.2.0"

_ELEMENT_RE = re.compile(r"[A-Z][a-z]?")
_PRIVATE_MARKER_RE = re.compile(r"(?:^|[\\/])rtlab-private(?:[\\/]|$)", re.IGNORECASE)

# Canonical public RT Lab computed spectra registry
SPECTRUM_CATALOG: dict[str, dict[str, Any]] = {
    "mgb2": {
        "id": "mgb2",
        "formula": "MgB2",
        "name": "MgB₂ (benchmark)",
        "dat_file": "mgb2-a2F.dat",
        "record_file": "mgb2-benchmark.json",
        "status": "active",
        "default_lambda": 0.90,
        "default_omega_log_mev": 55.9,
        "default_eliashberg_k": 44.2,
        "default_allen_dynes_k": 39.8,
        "literature_ref": "Nagamatsu et al., Nature 410, 63 (2001) [39 K measured]; Kong et al., PRB 64, 020501 (2001)",
        "note": "Isotropic pipeline benchmark; MgB2 has two gaps that an isotropic solver cannot resolve.",
    },
    "al": {
        "id": "al",
        "formula": "Al",
        "name": "Al (fcc benchmark)",
        "dat_file": "al-a2F.dat",
        "record_file": "al-benchmark.json",
        "status": "active",
        "default_lambda": 0.35,
        "default_omega_log_mev": 28.6,
        "default_eliashberg_k": 1.0,
        "default_allen_dynes_k": 0.58,
        "literature_ref": "Waldecker et al., PRX 6, 021003 (2016) [1.2 K measured]",
        "note": "Tutorial-settings weak-coupling pipeline benchmark.",
    },
    "mg2irh6": {
        "id": "mg2irh6",
        "formula": "Mg2IrH6",
        "name": "Mg₂IrH₆ (Fm-3m)",
        "dat_file": "mg2irh6-a2F.dat",
        "record_file": "mg2irh6-a2f.json",
        "status": "active",
        "default_lambda": 1.72,
        "default_omega_log_mev": 63.1,
        "default_eliashberg_k": 131.1,
        "default_allen_dynes_k": 111.3,
        "literature_ref": "Dolui et al., PRL 132, 166001 (2024) [160-175 K predicted, never synthesized]",
        "note": (
            "q=4x4x4 spectrum (sigma=0.01 Ry); single pick superseded by q=8x8x8 control "
            "(correction 2026-12-10-mg2irh6-q8: lambda 0.77-1.81, 37-144 K across smearings)."
        ),
        "correction_ids": ["2026-12-10-mg2irh6-q8"],
    },
    "li2auh6": {
        "id": "li2auh6",
        "formula": "Li2AuH6",
        "name": "Li₂AuH₆ (Fm-3m)",
        "dat_file": "li2auh6-a2F.dat",
        "record_file": "li2auh6-a2f.json",
        "status": "active",
        "default_lambda": 1.54,
        "default_omega_log_mev": 55.3,
        "default_eliashberg_k": 96.8,
        "default_allen_dynes_k": 86.3,
        "literature_ref": "Ouyang et al., PRB 111, L140501 (2025) [140 K predicted, never synthesized]",
        "note": "k=12x12x12 first look; k=16x16x16 update gives 101-124 K where k12 and k16 agree within 3%.",
        "correction_ids": ["2026-12-10-li2auh6-k16"],
    },
    "limgauh6": {
        "id": "limgauh6",
        "formula": "LiMgAuH6",
        "name": "LiMgAuH₆ (F-43m)",
        "dat_file": "limgauh6-a2F.dat",
        "record_file": "limgauh6-a2f.json",
        "status": "active",
        "default_lambda": 1.98,
        "default_omega_log_mev": 54.7,
        "default_eliashberg_k": 119.3,
        "default_allen_dynes_k": 108.2,
        "literature_ref": "Li et al., CPL 43, 010712 (2026) [>110 K predicted, never synthesized]",
        "note": "Not converged in k; across the whole smearing table Eliashberg spans 111-153 K.",
        "correction_ids": ["2026-12-10-limgauh6-range"],
    },
    "mg2rhh6": {
        "id": "mg2rhh6",
        "formula": "Mg2RhH6",
        "name": "Mg₂RhH₆ (Fm-3m)",
        "dat_file": "mg2rhh6-a2F.dat",
        "record_file": "mg2rhh6-a2f.json",
        "status": "active",
        "default_lambda": 0.67,
        "default_omega_log_mev": 75.4,
        "default_eliashberg_k": 31.8,
        "default_allen_dynes_k": 28.6,
        "literature_ref": "Wu et al., JACS 2026 [24 K measured at 30 GPa]; 1 bar calculation does not compare directly",
        "note": "Computed at 1 bar (32-113 K across smearings); experimental 24 K measurement is at 30 GPa.",
    },
    "ca2irh6": {
        "id": "ca2irh6",
        "formula": "Ca2IrH6",
        "name": "Ca₂IrH₆ (Fm-3m)",
        "dat_file": "ca2irh6-a2F.dat",
        "record_file": "ca2irh6-a2f.json",
        "status": "active",
        "default_lambda": 0.22,
        "default_omega_log_mev": 50.1,
        "default_eliashberg_k": 0.0,
        "default_allen_dynes_k": 0.0,
        "literature_ref": "Wang et al., Angew. Chem. 2024 [predicted non-superconducting]",
        "note": "k=12x12x12 run (correction 2026-12-10-ca2irh6); weak coupling, no transition above solver floor.",
        "correction_ids": ["2026-12-10-ca2irh6"],
    },
    "srnh4b6c6": {
        "id": "srnh4b6c6",
        "formula": "SrNH4B6C6",
        "name": "SrNH₄B₆C₆ (Fmmm) — WITHDRAWN",
        "dat_file": "srnh4b6c6-a2F.dat",
        "record_file": "srnh4b6c6-a2f.json",
        "status": "withdrawn",
        "default_lambda": None,
        "default_omega_log_mev": None,
        "default_eliashberg_k": None,
        "default_allen_dynes_k": None,
        "literature_ref": "Sun & Zhu, Commun. Phys. 7, 324 (2024) [85 K predicted, never synthesized]",
        "correction_ids": ["2026-09-23-srnh4b6c6"],
        "withdrawal_reason": (
            "WITHDRAWN (correction 2026-09-23-srnh4b6c6): No Tc, lambda, or hydrogen-share verdict "
            "comes from this cell. The first run's cell was not relaxed (recomputed stress -41 kbar "
            "and imaginary phonons down to -14.6 THz at every computed q-point). The relaxed recompute "
            "(data/srnh4b6c6-v2-a2f/recompute.json) still shows one soft zone-boundary branch per axis, "
            "so it is weakly unstable at this level of theory and yields no Tc verdict."
        ),
        "note": "Withdrawn calculation — refused for Tc/lambda verdicts (correction 2026-09-23-srnh4b6c6).",
    },
}

# Compact offline fallbacks when neither local checkout nor internet is reachable
FALLBACK_GATES: dict[str, Any] = {
    "schema": "rtlab.gates.v1",
    "generated": "2026-12-11",
    "passing_means": PASSING_MEANS,
    "order": "applied in this order; failing one ends the cell",
    "in_force": "criteria_rule (reconciled with score_cells.py and bench-policy.json)",
    "gates": GATES_SPEC,
    "claim_requires": CLAIM_REQUIRES,
}

FALLBACK_ATLAS_SUMMARY: dict[str, Any] = {
    "entries": 83801,
    "unstable": 56505,
    "spectra": 27187,
    "hydrogen": 6109,
    "lam_ge_half": 13292,
    "lam_and_fast_half": 30,
    "pass_all": 0,
    "columns": ["formula", "has_H", "lambda", "wlog_meV", "w2_meV", "fast_share", "lambda_table", "pass"],
    "job": "x1210-07",
    "source": "Alexandria pbesol_ph/3d, CC BY 4.0",
    "note": (
        "Computed by the Alexandria authors (PBEsol, CC BY 4.0), read by RT Lab job x1210-07. "
        "Not measurements. Pass = lambda >= 0.5, fast_share >= 0.5 (>= 100 meV), omega_2 >= 200 meV."
    ),
}

FALLBACK_CORRECTIONS: dict[str, Any] = {
    "schema": "rtlab.corrections.v1",
    "note": "Append-only offline fallback subset. Full ledger lives at https://craigmerry.com/rtlab/data/corrections.json.",
    "corrections": [
        {
            "id": "2026-09-23-srnh4b6c6",
            "date": "2026-09-23",
            "type": "withdrawal",
            "where": ["workbench.html evidence tab", "data/srnh4b6c6-a2f.json"],
            "withdrawn_claim_ids": [
                "srnh4b6c6-a2f-lambda",
                "srnh4b6c6-a2f-omegalog",
                "srnh4b6c6-a2f-tc",
                "srnh4b6c6-a2f-framework-share",
                "srnh4b6c6-a2f-mid-share",
                "srnh4b6c6-a2f-nh-share",
            ],
            "was": "The SrNH4B6C6 alpha2F put most coupling in framework modes.",
            "now": "No Tc, lambda or hydrogen-share verdict comes from this cell; first run unrelaxed (-41 kbar, -14.6 THz).",
            "why": "Unrelaxed cell and imaginary branches.",
            "reported_by": "self",
        },
        {
            "id": "2026-12-10-mg2irh6-q8",
            "date": "2026-12-10",
            "type": "superseded",
            "where": ["workbench.html evidence tab"],
            "superseded_claim_ids": ["mg2irh6-a2f-lambda", "mg2irh6-a2f-tc-range", "mg2irh6-a2f-lambda-range"],
            "new_claim_ids": ["mg2irh6-q8-lambda-range", "mg2irh6-q8-tc-range", "mg2irh6-q8-omegalog"],
            "was": "Mg2IrH6 at q 4x4x4: pick lambda 1.72 and 131 to 168 K.",
            "now": "At q 8x8x8: omega_log 64-65 meV, lambda 0.77-1.81, 37-144 K; publish the range, not a single pick.",
            "why": "Denser phonon mesh changed narrow-smearing lambda.",
            "reported_by": "self",
        },
        {
            "id": "2026-12-10-ca2irh6",
            "date": "2026-12-10",
            "type": "data",
            "where": ["workbench.html evidence tab", "data/claims.json"],
            "superseded_claim_ids": ["ca2irh6-a2f-lambda", "ca2irh6-a2f-omegalog", "ca2irh6-a2f-hshare"],
            "new_claim_ids": ["ca2irh6-k12-lambda", "ca2irh6-k12-omegalog", "ca2irh6-k12-hshare"],
            "was": "Ca2IrH6: lambda 0.39, omega_log 26 meV (k 8x8x8).",
            "now": "k 12x12x12 record: lambda 0.22, omega_log 50 meV, no transition above solver floor.",
            "why": "Ledger quoted k 8x8x8 while citing k 12x12x12 record.",
            "reported_by": "review",
        },
    ],
}

FALLBACK_RUNS_DECLARED: dict[str, Any] = {
    "schema": "rtlab.runs-declared.v1",
    "agree_within": 0.002,
    "agree_within_by_recipe": {"mgb2": 0.002, "crystal": 0.01},
    "agree_within_by_job": {
        "mgb2-grid-16": 0.002,
        "mgb2-grid-24": 0.002,
        "mgb2-grid-32": 0.002,
        "mgb2-grid-40": 0.002,
        "mgb2-grid-48": 0.002,
        "li2bh6-0gpa-q2": 0.01,
    },
    "unstable_rule": {
        "threshold_cm1": -20.0,
        "agree_within_cm1": 5.0,
        "declared": "2026-12-11",
    },
    "submit": "https://github.com/craigm26/rtlab-runs/issues/new?template=submit-run.yml",
    "propose_job": "https://github.com/craigm26/rtlab-runs/issues/new?template=propose-job.yml",
}

FALLBACK_RUNS_TIMES: dict[str, Any] = {
    "schema": "rtlab.runs-times.v1",
    "jobs": {
        "mgb2-grid-16": {"cpu": [18, "measured"], "cpu-highmem": [8, "measured"]},
        "mgb2-grid-24": {"cpu": [25, "estimate"], "cpu-highmem": [8, "measured"]},
        "mgb2-grid-32": {"cpu": [30, "estimate"], "cpu-highmem": [12, "measured"]},
        "mgb2-grid-40": {"cpu": [38, "measured"], "cpu-highmem": [18, "estimate"]},
        "mgb2-grid-48": {"cpu": [59, "measured"], "cpu-highmem": [27, "estimate"]},
        "li2bh6-0gpa-q2": {"cpu": [75, "estimate"], "cpu-highmem": [34, "measured"]},
    },
}

FALLBACK_TRACKS: dict[str, Any] = {
    "schema": "rtlab.tracks.v1",
    "default_track": "superconductors",
    "note": (
        "Public humanitarian and environmental materials research tracks runnable on the same "
        "Quantum ESPRESSO 7.4 CPU verification pipeline (matterforhumanity.org). Published crystal "
        "structures only; zero experimental measurements; any discovery goes toward development and "
        "licensing dedicated to benefiting humanity through humanitarian and physical-world (environmental) funds."
    ),
    "tracks": [
        {
            "id": "superconductors",
            "name": "Room-Temperature Superconductors",
            "short_name": "Superconductors",
            "status": "active",
            "tagline": "Lossless clean power grids, helium-free medical MRIs, and compact fusion magnets.",
            "why_humanity": "Carrying electricity with zero resistive heat loss at 293 K and 1 bar would shrink clean-energy transmission losses and helium-dependent MRI cryostats.",
            "what_qe_computes": "Phonon spectra, electron-phonon coupling lambda, and harmonic dynamical stability (pw.x, ph.x, q2r.x, matdyn.x).",
            "honest_caveat": "No room-temperature, ambient-pressure superconductor is claimed as found; harmonic DFPT omits anharmonicity and zero-point energy.",
            "recipes": ["mgb2", "crystal"],
            "key_observables": ["lambda", "omega_log", "lowest_cm1"],
        },
        {
            "id": "batteries",
            "name": "Abundant-Element Batteries",
            "short_name": "Batteries",
            "status": "accepting_proposals",
            "tagline": "Cobalt-free sodium-ion cathodes and safer solid-state electrolytes for clean grid storage.",
            "why_humanity": "Abundant-element (Na, Fe, Mn, P, Si) batteries cut cobalt supply-chain harm and lower grid-scale renewable storage costs.",
            "what_qe_computes": "Spin-polarized SCF total energies, equilibrium lattice stress, band gap, and Fermi-level DOS (run_property.py: pw.x + dos.x).",
            "honest_caveat": "Static 0 K DFT energies do not capture real cycling degradation, SEI chemistry, or ionic conductivity without molecular dynamics.",
            "recipes": ["property"],
            "key_observables": ["total_energy_ry", "band_gap_ev", "total_magnetization_bohr"],
        },
        {
            "id": "climate-catalysts",
            "name": "Green Hydrogen & Climate Catalysts",
            "short_name": "Climate Catalysts",
            "status": "accepting_proposals",
            "tagline": "Earth-abundant catalysts for water splitting, green ammonia, and direct air carbon capture.",
            "why_humanity": "Replacing scarce platinum and iridium catalysts with earth-abundant oxides, carbides, and nitrides unlocks affordable green hydrogen and fertilizer.",
            "what_qe_computes": "Electronic density of states near E_F, d-band electronic structure, and spin-polarized bulk/slab energies (run_property.py).",
            "honest_caveat": "Bulk/clean-slab DFT descriptors are screening guides only; real electrocatalysts depend on solvent, pH, overpotential, and surface reconstruction.",
            "recipes": ["property"],
            "key_observables": ["total_energy_ry", "dos_at_ef", "total_magnetization_bohr"],
        },
        {
            "id": "clean-magnets",
            "name": "Rare-Earth-Free Clean Energy Magnets",
            "short_name": "Clean Magnets",
            "status": "accepting_proposals",
            "tagline": "High-magnetization iron/nitride magnets for wind turbines and electric motors without rare-earth mining.",
            "why_humanity": "Rare-earth-free permanent magnets reduce destructive mining for neodymium and dysprosium while scaling offshore wind and clean transport.",
            "what_qe_computes": "Spin-polarized magnetic moments (Bohr magnetons/cell), total energy, pressure, and electronic DOS (run_property.py, nspin=2).",
            "honest_caveat": "Collinear scalar-relativistic DFT checks saturation magnetization and energy, not magnetocrystalline anisotropy (MAE) or coercivity.",
            "recipes": ["property"],
            "key_observables": ["total_magnetization_bohr", "absolute_magnetization_bohr", "total_energy_ry"],
        },
        {
            "id": "clean-solar",
            "name": "Lead-Free Solar & Low-Energy Semiconductors",
            "short_name": "Clean Solar",
            "status": "accepting_proposals",
            "tagline": "Non-toxic, abundant photovoltaic absorbers and transparent conductors for ultra-low-cost solar power.",
            "why_humanity": "Lead-free, earth-abundant solar absorbers aim to make durable tandem photovoltaics cheap and safe for global electrification.",
            "what_qe_computes": "HOMO/LUMO band gaps, electronic DOS, and relaxed crystal stress (run_property.py: pw.x SCF + NSCF + dos.x).",
            "honest_caveat": "PBE systematically underestimates semiconductor band gaps; QE PBE runs serve as fast reproducible baselines before hybrid/GW checks.",
            "recipes": ["property"],
            "key_observables": ["band_gap_ev", "dos_at_ef", "pressure_kbar"],
        },
    ],
}

FALLBACK_RUNS_BOARD: dict[str, Any] = {
    "schema": "rtlab.board.v1",
    "note": "Offline snapshot fallback. Live board: https://raw.githubusercontent.com/craigm26/rtlab-runs/main/board.json",
    "jobs": {
        "li2bh6-0gpa-q2": {
            "question": "Does Li2BH6 hold together at ordinary pressure? (Alexandria vs Sun et al. PRB 2026)",
            "material": "Li2BH6",
            "track": "superconductors",
            "state": "needs a second run",
            "known_answer": False,
            "runs": [],
        },
        "mgb2-grid-16": {
            "question": "Known answer. Does your run reproduce the lab's own MgB2 result?",
            "material": "MgB2",
            "track": "superconductors",
            "state": "needs a second run",
            "known_answer": True,
            "runs": [],
        },
        "mgb2-grid-24": {
            "question": "Does the coupling in MgB2 settle when the electron grid goes from 16 to 24?",
            "material": "MgB2",
            "track": "superconductors",
            "state": "needs a second run",
            "known_answer": False,
            "runs": [],
        },
        "mgb2-grid-32": {
            "question": "Does the coupling in MgB2 settle when the electron grid goes from 24 to 32?",
            "material": "MgB2",
            "track": "superconductors",
            "state": "needs a second run",
            "known_answer": False,
            "runs": [],
        },
        "mgb2-grid-40": {
            "question": "Does the coupling in MgB2 settle when the electron grid goes from 32 to 40?",
            "material": "MgB2",
            "track": "superconductors",
            "state": "needs a second run",
            "known_answer": False,
            "runs": [],
        },
        "mgb2-grid-48": {
            "question": "Does the coupling in MgB2 settle when the electron grid goes from 40 to 48?",
            "material": "MgB2",
            "track": "superconductors",
            "state": "needs a second run",
            "known_answer": False,
            "runs": [],
        },
    },
}


def assert_public_path(path: str | Path) -> Path:
    """Resolve a user-supplied file path and refuse anything inside ``rtlab-private``."""
    raw = str(path)
    if "rtlab-private" in raw.lower():
        raise PermissionError("Refused: private rtlab-private paths are strictly off-limits.")
    resolved = Path(raw).expanduser().resolve()
    if _PRIVATE_MARKER_RE.search(str(resolved)) or "rtlab-private" in str(resolved).lower():
        raise PermissionError("Refused: private rtlab-private paths are strictly off-limits.")
    return resolved


def parse_formula_elements(formula: str) -> frozenset[str]:
    """Extract chemical element symbols from a formula string (e.g. 'H8Mg2RhZn')."""
    return frozenset(_ELEMENT_RE.findall(str(formula)))


def _write_atomic(dest: Path, data: bytes) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=dest.parent, prefix=".tmp-rtlab-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp_name, dest)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _http_fetch(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


class RTDataLoader:
    """Hybrid local/remote/cached loader for public RT Lab site and rtlab-runs data."""

    def __init__(
        self,
        data_dir: str | Path | None = None,
        site_data_dir: str | Path | None = None,
        runs_dir: str | Path | None = None,
        allow_network: bool = True,
    ) -> None:
        env_cache = os.environ.get("RTLAB_DATA_DIR")
        default_cache = Path(data_dir or env_cache or (Path.home() / ".cache" / "rtlab-plugin"))
        self.cache_dir = default_cache.expanduser()
        self.allow_network = allow_network

        env_site = os.environ.get("RTLAB_SITE_DATA")
        if site_data_dir is not None:
            self.local_site_dir: Path | None = Path(site_data_dir).expanduser()
        elif env_site:
            self.local_site_dir = Path(env_site).expanduser()
        elif DEFAULT_LOCAL_SITE_DATA.is_dir():
            self.local_site_dir = DEFAULT_LOCAL_SITE_DATA
        else:
            self.local_site_dir = None

        env_runs = os.environ.get("RTLAB_RUNS_DIR")
        if runs_dir is not None:
            self.local_runs_dir: Path | None = Path(runs_dir).expanduser()
        elif env_runs:
            self.local_runs_dir = Path(env_runs).expanduser()
        elif DEFAULT_LOCAL_RUNS_DIR.is_dir():
            self.local_runs_dir = DEFAULT_LOCAL_RUNS_DIR
        else:
            self.local_runs_dir = None

        self._mem_cache: dict[str, Any] = {}

    def _safe_rel(self, relpath: str) -> str:
        clean = relpath.lstrip("/").replace("\\", "/")
        if ".." in clean.split("/") or "rtlab-private" in clean.lower():
            raise ValueError(f"Invalid relative public data path: {relpath!r}")
        return clean

    def load_site_bytes(self, relpath: str, timeout: int = 20) -> tuple[bytes, str]:
        """Load raw bytes from public RT Lab site data (local -> cache -> remote)."""
        rel = self._safe_rel(relpath)
        if self.local_site_dir is not None:
            cand = self.local_site_dir / rel
            if cand.is_file():
                assert_public_path(cand)
                return cand.read_bytes(), f"local:{cand}"

        cache_path = self.cache_dir / "site" / rel
        if cache_path.is_file():
            return cache_path.read_bytes(), f"cache:{cache_path}"

        if self.allow_network:
            url = SITE_BASE_URL + rel
            try:
                raw = _http_fetch(url, timeout=timeout)
                try:
                    _write_atomic(cache_path, raw)
                except OSError:
                    pass
                return raw, f"remote:{url}"
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise FileNotFoundError(
                    f"Could not load site data {rel!r} locally or remotely ({exc})"
                ) from exc

        raise FileNotFoundError(f"Site data {rel!r} not available locally or in cache.")

    def load_runs_bytes(
        self,
        relpath: str,
        timeout: int = 20,
        prefer_remote: bool = False,
    ) -> tuple[bytes, str]:
        """Load raw bytes from public rtlab-runs repository (exact bytes preserved for SHA-256)."""
        rel = self._safe_rel(relpath)
        cache_path = self.cache_dir / "runs" / rel

        if prefer_remote and self.allow_network:
            url = RUNS_BASE_URL + rel
            try:
                raw = _http_fetch(url, timeout=timeout)
                try:
                    _write_atomic(cache_path, raw)
                except OSError:
                    pass
                return raw, f"remote:{url}"
            except (urllib.error.URLError, TimeoutError, OSError):
                pass

        if self.local_runs_dir is not None:
            cand = self.local_runs_dir / rel
            if cand.is_file():
                assert_public_path(cand)
                return cand.read_bytes(), f"local:{cand}"

        if cache_path.is_file():
            return cache_path.read_bytes(), f"cache:{cache_path}"

        if self.allow_network:
            url = RUNS_BASE_URL + rel
            try:
                raw = _http_fetch(url, timeout=timeout)
                try:
                    _write_atomic(cache_path, raw)
                except OSError:
                    pass
                return raw, f"remote:{url}"
            except (urllib.error.URLError, TimeoutError, OSError) as exc:
                raise FileNotFoundError(
                    f"Could not load rtlab-runs file {rel!r} locally or remotely ({exc})"
                ) from exc

        raise FileNotFoundError(f"rtlab-runs file {rel!r} not available locally or in cache.")

    def load_site_json(
        self,
        relpath: str,
        fallback: dict[str, Any] | list[Any] | None = None,
        memoize: bool = True,
    ) -> tuple[Any, str]:
        mem_key = f"site_json:{relpath}"
        if memoize and mem_key in self._mem_cache:
            return self._mem_cache[mem_key]
        try:
            raw, src = self.load_site_bytes(relpath)
            obj = json.loads(raw.decode("utf-8"))
            if memoize:
                self._mem_cache[mem_key] = (obj, src)
            return obj, src
        except (FileNotFoundError, ValueError):
            if fallback is not None:
                return fallback, "bundled_fallback"
            raise

    def load_site_text(self, relpath: str) -> tuple[str, str]:
        raw, src = self.load_site_bytes(relpath)
        return raw.decode("utf-8", errors="replace"), src

    def load_runs_json(
        self,
        relpath: str,
        site_snapshot_relpath: str | None = None,
        fallback: dict[str, Any] | None = None,
        prefer_remote: bool = False,
    ) -> tuple[Any, str]:
        try:
            raw, src = self.load_runs_bytes(relpath, prefer_remote=prefer_remote)
            return json.loads(raw.decode("utf-8")), src
        except (FileNotFoundError, ValueError):
            if site_snapshot_relpath:
                try:
                    raw, src = self.load_site_bytes(site_snapshot_relpath)
                    return json.loads(raw.decode("utf-8")), src
                except (FileNotFoundError, ValueError):
                    pass
            if fallback is not None:
                return fallback, "bundled_fallback"
            raise

    def load_gates(self) -> tuple[dict[str, Any], str]:
        return self.load_site_json("gates.json", fallback=FALLBACK_GATES)

    def load_claims(self) -> tuple[dict[str, Any], str]:
        return self.load_site_json(
            "claims.json",
            fallback={"schema": "rtlab.claims.v1", "sources": {}, "claims": {}},
        )

    def load_corrections(self) -> tuple[dict[str, Any], str]:
        return self.load_site_json("corrections.json", fallback=FALLBACK_CORRECTIONS)

    def load_materials(self) -> tuple[dict[str, Any], str]:
        return self.load_site_json(
            "materials.json",
            fallback={"schema": "rtlab.materials.v1", "materials": []},
        )

    def load_atlas_summary(self) -> tuple[dict[str, Any], str]:
        return self.load_site_json("atlas-summary.json", fallback=FALLBACK_ATLAS_SUMMARY)

    def load_atlas_rows(self) -> tuple[list[dict[str, Any]], str]:
        """Load and memoize the 27,187 Alexandria PBEsol atlas rows with pre-parsed elements."""
        mem_key = "atlas_rows_parsed"
        if mem_key in self._mem_cache:
            return self._mem_cache[mem_key]
        raw_rows, src = self.load_site_json("atlas-rows.json", fallback=[], memoize=False)
        parsed: list[dict[str, Any]] = []
        for row in raw_rows:
            if isinstance(row, list) and len(row) >= 8:
                formula = str(row[0])
                has_h = bool(row[1])
                lam = float(row[2])
                wlog = float(row[3])
                w2 = float(row[4])
                fast_share = float(row[5])
                lam_table = float(row[6])
                pass_bar = bool(row[7])
                e_hull = float(row[8]) if len(row) > 8 and row[8] is not None else None
            elif isinstance(row, dict):
                formula = str(row.get("formula", ""))
                has_h = bool(row.get("has_H", row.get("has_h", False)))
                lam = float(row.get("lambda", 0.0))
                wlog = float(row.get("wlog_meV", row.get("wlog_mev", 0.0)))
                w2 = float(row.get("w2_meV", row.get("w2_mev", 0.0)))
                fast_share = float(row.get("fast_share", 0.0))
                lam_table = float(row.get("lambda_table", lam))
                pass_bar = bool(row.get("pass", False))
                e_hull = row.get("e_above_hull")
            else:
                continue
            parsed.append(
                {
                    "formula": formula,
                    "formula_lower": formula.lower(),
                    "elements": parse_formula_elements(formula),
                    "has_h": has_h,
                    "lambda": lam,
                    "wlog_mev": wlog,
                    "w2_mev": w2,
                    "fast_share": fast_share,
                    "lambda_table": lam_table,
                    "in_bar": lam >= 0.5 and fast_share >= 0.5,
                    "pass_bar": pass_bar,
                    "e_above_hull": e_hull,
                }
            )
        self._mem_cache[mem_key] = (parsed, src)
        return parsed, src

    def load_board(self) -> tuple[dict[str, Any], str]:
        return self.load_runs_json(
            "board.json",
            site_snapshot_relpath="runs-board.json",
            fallback=FALLBACK_RUNS_BOARD,
            prefer_remote=False,
        )

    def load_times(self) -> tuple[dict[str, Any], str]:
        return self.load_runs_json(
            "times.json",
            site_snapshot_relpath="runs-times.json",
            fallback=FALLBACK_RUNS_TIMES,
            prefer_remote=False,
        )

    def load_runs_declared(self) -> tuple[dict[str, Any], str]:
        return self.load_site_json("runs-declared.json", fallback=FALLBACK_RUNS_DECLARED)

    def load_tracks(self) -> tuple[dict[str, Any], str]:
        return self.load_runs_json(
            "tracks.json",
            site_snapshot_relpath="tracks.json",
            fallback=FALLBACK_TRACKS,
            prefer_remote=False,
        )

    def load_job_spec_raw(self, job_id: str) -> tuple[bytes, dict[str, Any], str]:
        """Return exact raw bytes and parsed dict of ``jobs/<job_id>.json`` for SHA-256 judging."""
        if not re.fullmatch(r"[a-z0-9-]{3,40}", job_id):
            raise ValueError(f"Invalid job id: {job_id!r}")
        raw, src = self.load_runs_bytes(f"jobs/{job_id}.json")
        return raw, json.loads(raw.decode("utf-8")), src

    def load_spectrum_record(self, spectrum_id: str) -> tuple[dict[str, Any] | None, str]:
        key = normalize_spectrum_id(spectrum_id)
        entry = SPECTRUM_CATALOG.get(key)
        if not entry or not entry.get("record_file"):
            return None, "none"
        try:
            return self.load_site_json(entry["record_file"])
        except FileNotFoundError:
            return None, "missing"

    def load_spectrum_dat(self, spectrum_id: str) -> tuple[str, str]:
        key = normalize_spectrum_id(spectrum_id)
        entry = SPECTRUM_CATALOG.get(key)
        if not entry or not entry.get("dat_file"):
            raise KeyError(f"Unknown spectrum_id: {spectrum_id!r}")
        return self.load_site_text(entry["dat_file"])


def normalize_spectrum_id(raw: str) -> str:
    """Normalize spectrum identifiers (e.g. 'Mg2IrH6', 'mg2-ir-h6', 'MgB₂' -> 'mgb2')."""
    s = str(raw or "").strip().lower()
    sub_map = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
    s = s.translate(sub_map)
    s = re.sub(r"[^a-z0-9]", "", s)
    aliases = {
        "aluminium": "al",
        "aluminum": "al",
        "mgb2a2f": "mgb2",
        "ala2f": "al",
        "mg2irh6a2f": "mg2irh6",
        "li2auh6a2f": "li2auh6",
        "limgauh6a2f": "limgauh6",
        "mg2rhh6a2f": "mg2rhh6",
        "ca2irh6a2f": "ca2irh6",
        "srnh4b6c6a2f": "srnh4b6c6",
        "twomode": "two_mode",
        "2mode": "two_mode",
        "demand293k": "demand_293k",
        "demand293": "demand_293k",
        "293k": "demand_293k",
    }
    return aliases.get(s, s)
