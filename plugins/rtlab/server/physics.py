"""Pure-NumPy superconductivity physics engine for RT Lab.

Implements:
- Linearized isotropic Matsubara-axis Eliashberg Tc solver using pure NumPy
  symmetric reduction ``M = (A / sqrt(D)[:, None]) / sqrt(D)[None, :]`` and
  ``np.linalg.eigvalsh(M)[-1]`` (zero SciPy dependency), matching
  ``rtlab-runs/tools/eliashberg.py`` within <1%.
- Allen-Dynes strong-coupling Tc formula.
- Spectral moments (lambda, omega_log_mev, omega_2_mev, fast_share_100mev).
- 293 K gap analysis (coupling factor at fixed omega_log, frequency factor at
  fixed lambda).
- Reconciled six-gate ``criteria_rule`` deterministic screening evaluation.

All outputs are model calculations, never experimental measurements or claims.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

KB_MEV_PER_K = 0.08617333262145
TARGET_TC_K = 293.0
FAST_MODE_THRESHOLD_MEV = 100.0
DEFAULT_MU_SWEEP = (0.08, 0.10, 0.13, 0.15)
UNIT_TO_MEV = {
    "mev": 1.0,
    "thz": 4.135667696,
    "cm-1": 0.123984198433,
    "cm^-1": 0.123984198433,
    "ry": 13605.693122994,
}

PUBLIC_BENEFIT_MISSION = (
    "Any discovery from this project will go toward development and licensing "
    "dedicated to benefiting humanity through humanitarian and physical-world "
    "(environmental) funds. Donors are not paid and the lab takes no payments."
)

NON_CLAIM_DISCLAIMER = (
    "Model calculations and published data only. No room-temperature "
    "superconductor is claimed as found; passing screening gates earns a denser "
    "calculation, not a discovery claim. "
    + PUBLIC_BENEFIT_MISSION
)

PASSING_MEANS = (
    "earns a more expensive calculation; it is not a superconductor and not a claim"
)

CLAIM_REQUIRES = [
    "zero resistance within a stated limit",
    "a magnetic (Meissner) signal",
    "independent replication by another group",
]

# Reconciled six deterministic rejection gates from public/rtlab/data/gates.json
# (criteria_rule, reconciled with score_cells.py and bench-policy.json).
GATES_SPEC: list[dict[str, Any]] = [
    {
        "order": 0,
        "id": "metal",
        "plain": "The material conducts at the Fermi level",
        "quantity": "dos_at_fermi_level",
        "operator": ">",
        "threshold": 0.01,
        "unit": "states/spin/Ry/cell",
        "threshold_set": "2026-09-23",
        "set_before_data": False,
        "limits": "a smeared density of states; not a band-structure proof",
    },
    {
        "order": 1,
        "id": "relaxed",
        "plain": "The crystal is actually relaxed",
        "quantity": "abs_final_stress_kbar",
        "operator": "<=",
        "threshold": 20.0,
        "unit": "kbar",
        "threshold_set": "2026-09-23",
        "set_before_data": False,
        "limits": "set after the SrNH4B6C6 run it would have caught; it cannot certify that run",
    },
    {
        "order": 2,
        "id": "stable",
        "plain": "The crystal does not shake itself apart",
        "quantity": "lowest_phonon_thz",
        "operator": ">=",
        "threshold": -0.5,
        "unit": "THz",
        "threshold_set": "2026-09-10",
        "set_before_data": True,
        "limits": (
            "computed q-points only, acoustic sum rule imposed at Gamma; "
            "the interpolated dispersion is reported but is not a gate"
        ),
    },
    {
        "order": 3,
        "id": "spectrum_valid",
        "plain": "The spectrum agrees with the program that made it",
        "quantity": "lambda_gap_relative",
        "operator": "<=",
        "threshold": 0.25,
        "unit": "",
        "threshold_set": "2026-09-10",
        "set_before_data": False,
        "limits": "set during an audit, with data in view; mode-sum against tabulated lambda",
    },
    {
        "order": 4,
        "id": "hydrogen_carries",
        "plain": "Hydrogen motion carries most of the coupling",
        "quantity": "hydrogen_participation",
        "operator": ">=",
        "threshold": 0.5,
        "unit": "",
        "threshold_set": "2026-09-10",
        "set_before_data": True,
        "limits": "eigenvector participation weighted by coupling, not a matrix-element decomposition",
    },
    {
        "order": 5,
        "id": "strong_coupling",
        "plain": "The coupling is strong and fast enough to be worth a harder calculation",
        "quantity": "lambda_and_omega_log",
        "operator": ">=",
        "threshold": {"lambda": 1.5, "omega_log_mev": 80.0},
        "unit": "meV for omega_log",
        "threshold_set": "2026-09-10",
        "set_before_data": True,
        "limits": (
            "read at the record chosen smearing; H3S at 200 GPa passes it "
            "only at k 16x16x16, q 8x8x8 (data/h3s-control.json)"
        ),
    },
]


def parse_a2f_text(text: str, unit: str = "meV") -> tuple[np.ndarray, np.ndarray]:
    """Parse a two-column alpha2F(omega) spectrum into (omega_mev, a2f) arrays."""
    scale = UNIT_TO_MEV.get(unit.strip().lower())
    if scale is None:
        raise ValueError(f"Unsupported frequency unit {unit!r}; use meV, THz, cm-1, or Ry.")
    ws: list[float] = []
    vals: list[float] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("!"):
            continue
        parts = line.replace(",", " ").split()
        if len(parts) < 2:
            continue
        try:
            w = float(parts[0]) * scale
            a = float(parts[1])
        except ValueError:
            # Skip header/footer lines (e.g., "omega_mev a2f" or "lambda = ...")
            continue
        if not (math.isfinite(w) and math.isfinite(a)):
            continue
        if w <= 0.0:
            continue
        ws.append(w)
        vals.append(max(0.0, a))
    if len(ws) < 2:
        raise ValueError("Spectrum must contain at least 2 positive-frequency rows.")
    w_arr = np.asarray(ws, dtype=float)
    a_arr = np.asarray(vals, dtype=float)
    order = np.argsort(w_arr)
    w_arr = w_arr[order]
    a_arr = a_arr[order]
    if not np.any(a_arr > 0):
        raise ValueError("Spectrum has no positive spectral weight.")
    return w_arr, a_arr


def normalize_modes(modes: list[dict[str, Any]]) -> tuple[np.ndarray, np.ndarray]:
    """Validate and extract discrete modes into (omega_mev, dlam) arrays."""
    if not modes:
        raise ValueError("Provide at least one phonon mode with omega_mev and coupling.")
    ws: list[float] = []
    ls: list[float] = []
    for idx, mode in enumerate(modes):
        if not isinstance(mode, dict):
            raise ValueError(f"Mode {idx} must be a dict.")
        w_raw = mode.get("omega_mev", mode.get("omega"))
        l_raw = mode.get("coupling", mode.get("lambda", mode.get("lam")))
        if w_raw is None or l_raw is None:
            raise ValueError(
                f"Mode {idx} requires 'omega_mev' (or 'omega') and 'coupling' (or 'lambda')."
            )
        w_val = float(w_raw)
        l_val = float(l_raw)
        if not (math.isfinite(w_val) and w_val > 0.0):
            raise ValueError(f"Mode {idx} frequency must be finite and > 0 meV.")
        if not (math.isfinite(l_val) and l_val >= 0.0):
            raise ValueError(f"Mode {idx} coupling must be finite and >= 0.")
        ws.append(w_val)
        ls.append(l_val)
    w_arr = np.asarray(ws, dtype=float)
    l_arr = np.asarray(ls, dtype=float)
    if float(l_arr.sum()) <= 0.0:
        raise ValueError("Total mode coupling lambda must be > 0.")
    return w_arr, l_arr


def spectrum_to_dlam(w: np.ndarray, a2f: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Convert continuous (w_mev, a2f) grid into positive-frequency (w, dlam) weights."""
    w_arr = np.asarray(w, dtype=float)
    a_arr = np.clip(np.asarray(a2f, dtype=float), 0.0, None)
    if w_arr.ndim != 1 or a_arr.ndim != 1 or len(w_arr) != len(a_arr):
        raise ValueError("omega_mev and a2f must be 1D arrays of identical length.")
    mask = np.isfinite(w_arr) & np.isfinite(a_arr) & (w_arr > 0.0)
    w_arr = w_arr[mask]
    a_arr = a_arr[mask]
    if len(w_arr) < 2:
        raise ValueError("Provide at least 2 finite positive-frequency spectrum points.")
    dw = np.gradient(w_arr)
    dlam = np.clip(2.0 * a_arr / w_arr * dw, 0.0, None)
    return w_arr, dlam


def modes_to_spectrum_curve(
    modes: list[dict[str, Any]],
    n_points: int = 160,
) -> tuple[np.ndarray, np.ndarray]:
    """Synthesize a broadened continuous alpha2F(omega) curve for plotting discrete modes."""
    w_m, l_m = normalize_modes(modes)
    w_max = max(240.0, float(w_m.max()) * 1.25 + 20.0)
    w_grid = np.linspace(1.0, w_max, max(32, min(n_points, 180)))
    a2f = np.zeros_like(w_grid)
    dw = np.gradient(w_grid)
    for wk, lk in zip(w_m, l_m):
        if lk <= 0.0:
            continue
        sigma = max(3.5, 0.055 * wk)
        peak = np.exp(-0.5 * ((w_grid - wk) / sigma) ** 2)
        raw_lam = float(np.sum(2.0 * peak / w_grid * dw))
        if raw_lam > 0.0:
            a2f += peak * (lk / raw_lam)
    return w_grid, a2f


def moments_from_dlam(w: np.ndarray, dlam: np.ndarray) -> dict[str, float]:
    """Compute spectral moments from discrete (omega_mev, dlam) weights."""
    w_arr = np.asarray(w, dtype=float)
    dl_arr = np.clip(np.asarray(dlam, dtype=float), 0.0, None)
    lam = float(dl_arr.sum())
    if lam <= 0.0:
        return {
            "lambda": 0.0,
            "omega_log_mev": 0.0,
            "omega_2_mev": 0.0,
            "fast_share_100mev": 0.0,
            "omega_max_mev": 0.0,
        }
    pos = (dl_arr > 0.0) & (w_arr > 0.0)
    wp = w_arr[pos]
    dlp = dl_arr[pos]
    omega_log = float(np.exp(np.sum(dlp * np.log(wp)) / lam))
    omega_2 = float(np.sqrt(np.sum(dlp * (wp ** 2)) / lam))
    fast_share = float(np.sum(dlp[wp >= FAST_MODE_THRESHOLD_MEV]) / lam)
    omega_max = float(wp.max()) if len(wp) else 0.0
    return {
        "lambda": lam,
        "omega_log_mev": omega_log,
        "omega_2_mev": omega_2,
        "fast_share_100mev": fast_share,
        "omega_max_mev": omega_max,
    }


def spectral_moments(w: np.ndarray, a2f: np.ndarray) -> dict[str, float]:
    """Compute (lambda, omega_log_mev, omega_2_mev, fast_share_100mev) for continuous a2F(w)."""
    w_arr, dlam = spectrum_to_dlam(w, a2f)
    return moments_from_dlam(w_arr, dlam)


def mode_moments(modes: list[dict[str, Any]]) -> dict[str, float]:
    """Compute spectral moments for discrete Einstein modes."""
    w_m, l_m = normalize_modes(modes)
    return moments_from_dlam(w_m, l_m)


def allen_dynes_tc(
    lam: float,
    omega_log_mev: float,
    omega_2_mev: float | None = None,
    mu_star: float = 0.10,
) -> float:
    """Allen-Dynes strong-coupling Tc formula (in K). Returns 0.0 outside pairing domain."""
    if not (
        math.isfinite(lam)
        and math.isfinite(omega_log_mev)
        and math.isfinite(mu_star)
        and lam > 0.0
        and omega_log_mev > 0.0
        and 0.0 <= mu_star <= 0.5
    ):
        return 0.0
    denom = lam - mu_star * (1.0 + 0.62 * lam)
    if denom <= 0.0:
        return 0.0
    w2 = omega_log_mev if omega_2_mev is None or not math.isfinite(omega_2_mev) else omega_2_mev
    ratio = max(1.0, w2 / omega_log_mev)
    f1 = (1.0 + (lam / (2.46 * (1.0 + 3.8 * mu_star))) ** 1.5) ** (1.0 / 3.0)
    lam2 = 1.82 * (1.0 + 6.3 * mu_star) * ratio
    f2 = 1.0 + (ratio - 1.0) * (lam * lam) / (lam * lam + lam2 * lam2)
    tc_val = f1 * f2 * (omega_log_mev / (1.2 * KB_MEV_PER_K)) * math.exp(-1.04 * (1.0 + lam) / denom)
    return float(tc_val) if math.isfinite(tc_val) and tc_val > 0.0 else 0.0


def _matsubara_lambda(w: np.ndarray, dlam: np.ndarray, temperature_k: float, count: int) -> np.ndarray:
    """Evaluate Matsubara kernel lambda(l) for l = 0 .. count-1."""
    nu = 2.0 * np.pi * KB_MEV_PER_K * temperature_k * np.arange(count, dtype=float)
    w2 = w * w
    # lambda(l) = sum_j dlam_j * w_j^2 / (w_j^2 + nu_l^2)
    return ((dlam * w2)[None, :] / (w2[None, :] + (nu * nu)[:, None])).sum(axis=1)


def eliashberg_rho(
    w: np.ndarray,
    dlam: np.ndarray,
    temperature_k: float,
    mu_star: float = 0.10,
    cut: float = 10.0,
    max_n: int = 1200,
    w_max: float | None = None,
) -> float:
    """Largest generalized eigenvalue of linearized isotropic Matsubara Eliashberg equation.

    Uses pure-NumPy symmetric reduction:
        M = (A / sqrt(D)[:, None]) / sqrt(D)[None, :]
        rho = np.linalg.eigvalsh(M)[-1]
    which is mathematically identical to the generalized eigenproblem A x = rho D x
    since D_n = 2n + 1 + lam(0) + 2 sum_{l=1..n} lam(l) > 0 strictly.
    """
    if temperature_k <= 0.0:
        raise ValueError("Temperature must be positive.")
    pos = (dlam > 0.0) & (w > 0.0)
    if not np.any(pos):
        return 0.0
    wp = w[pos]
    dlp = dlam[pos]
    if w_max is None:
        w_max = float(wp.max())
    wc = cut * w_max
    n_mats = min(max(8, int(wc / (np.pi * KB_MEV_PER_K * temperature_k) / 2.0) + 1), max_n)
    lam = _matsubara_lambda(wp, dlp, temperature_k, 2 * n_mats + 1)
    n = np.arange(n_mats)
    a_mat = lam[np.abs(n[:, None] - n[None, :])] + lam[n[:, None] + n[None, :] + 1] - 2.0 * mu_star
    d_vec = 2.0 * n + 1.0 + lam[0] + 2.0 * np.concatenate(([0.0], np.cumsum(lam[1:n_mats])))
    sqrt_d = np.sqrt(d_vec)
    m_mat = (a_mat / sqrt_d[:, None]) / sqrt_d[None, :]
    # Symmetrize numerically against rounding noise before eigvalsh
    m_mat = 0.5 * (m_mat + m_mat.T)
    return float(np.linalg.eigvalsh(m_mat)[-1])


def eliashberg_tc_from_dlam(
    w: np.ndarray,
    dlam: np.ndarray,
    mu_star: float = 0.10,
    cut: float = 10.0,
    lo: float = 0.5,
    hi: float = 2000.0,
    max_n: int = 1200,
    w_max: float | None = None,
) -> float:
    """Solve isotropic linearized Eliashberg Tc (in K) from (w_mev, dlam) weights.

    Brackets around Allen-Dynes Tc so high-Tc spectra solve in milliseconds while
    matching rtlab-runs/tools/eliashberg.py within <0.2%. Returns 0.0 below ``lo``.
    """
    if not (0.0 <= mu_star <= 0.5):
        raise ValueError("mu_star must lie in [0.0, 0.5].")
    pos = (dlam > 0.0) & (w > 0.0)
    if not np.any(pos):
        return 0.0
    wp = np.asarray(w[pos], dtype=float)
    dlp = np.asarray(dlam[pos], dtype=float)
    mom = moments_from_dlam(wp, dlp)
    if mom["lambda"] <= 0.0:
        return 0.0
    if w_max is None:
        w_max = mom["omega_max_mev"]

    t_ad = allen_dynes_tc(mom["lambda"], mom["omega_log_mev"], mom["omega_2_mev"], mu_star)
    if t_ad <= 0.05:
        # Fast pre-check at moderate Matsubara cutoff: if rho << 1 here, full cutoff stays < 1.
        if max_n > 192 and eliashberg_rho(wp, dlp, lo, mu_star, cut, 192, w_max) < 0.80:
            return 0.0
        if eliashberg_rho(wp, dlp, lo, mu_star, cut, max_n, w_max) < 1.0:
            return 0.0
        t_lo = lo
        t_hi = min(hi, max(2.0, lo * 4.0))
    else:
        t_lo = max(lo, min(hi * 0.9, t_ad * 0.6))
        t_hi = min(hi, max(t_lo * 1.5, t_ad * 1.8))

    # Expand lower bracket downward if needed
    while t_lo > lo and eliashberg_rho(wp, dlp, t_lo, mu_star, cut, max_n, w_max) < 1.0:
        t_hi = t_lo
        t_lo = max(lo, t_lo * 0.4)
    if eliashberg_rho(wp, dlp, t_lo, mu_star, cut, max_n, w_max) < 1.0:
        return 0.0

    # Expand upper bracket upward if needed
    while t_hi < hi and eliashberg_rho(wp, dlp, t_hi, mu_star, cut, max_n, w_max) > 1.0:
        t_lo = t_hi
        t_hi = min(hi, t_hi * 2.0)
    if eliashberg_rho(wp, dlp, t_hi, mu_star, cut, max_n, w_max) > 1.0:
        return float(hi)

    for _ in range(36):
        mid = (t_lo * t_hi) ** 0.5
        if eliashberg_rho(wp, dlp, mid, mu_star, cut, max_n, w_max) > 1.0:
            t_lo = mid
        else:
            t_hi = mid
        if t_hi / t_lo < 1.0015:
            break
    return float((t_lo * t_hi) ** 0.5)


def eliashberg_tc(
    w: np.ndarray,
    a2f: np.ndarray,
    mu_star: float = 0.10,
    cut: float = 10.0,
    lo: float = 0.5,
    hi: float = 2000.0,
    max_n: int = 1200,
) -> float:
    """Isotropic linearized Eliashberg Tc (K) from continuous (omega_mev, a2f)."""
    w_arr, dlam = spectrum_to_dlam(w, a2f)
    return eliashberg_tc_from_dlam(
        w_arr, dlam, mu_star=mu_star, cut=cut, lo=lo, hi=hi, max_n=max_n
    )


def eliashberg_tc_modes(
    modes: list[dict[str, Any]],
    mu_star: float = 0.10,
    cut: float = 10.0,
    lo: float = 0.5,
    hi: float = 2000.0,
    max_n: int = 1200,
) -> float:
    """Isotropic linearized Eliashberg Tc (K) from discrete Einstein modes."""
    w_m, l_m = normalize_modes(modes)
    return eliashberg_tc_from_dlam(
        w_m, l_m, mu_star=mu_star, cut=cut, lo=lo, hi=hi, max_n=max_n
    )


def gap_to_293k(
    lam: float,
    omega_log_mev: float,
    omega_2_mev: float | None = None,
    mu_star: float = 0.10,
    target_k: float = TARGET_TC_K,
    tc_k: float | None = None,
    w: np.ndarray | None = None,
    dlam: np.ndarray | None = None,
    max_lambda: float = 12.0,
) -> dict[str, Any]:
    """Quantify coupling (lambda) and frequency (omega_log) scaling needed to reach 293 K.

    - At fixed spectral shape and fixed omega_log, finds the coupling multiplier
      so that isotropic Eliashberg Tc reaches ``target_k`` (up to ``max_lambda``).
    - At fixed lambda and fixed spectral shape, Eliashberg Tc scales linearly with
      frequency scale, so omega_factor = target_k / tc_k.
    """
    if w is not None and dlam is not None and float(np.sum(dlam)) > 0.0:
        wp = np.asarray(w, dtype=float)
        base_dlam = np.asarray(dlam, dtype=float)
        base_lam = float(base_dlam.sum())
    elif omega_log_mev > 0.0 and lam > 0.0:
        wp = np.array([omega_log_mev], dtype=float)
        base_dlam = np.array([lam], dtype=float)
        base_lam = float(lam)
    else:
        return {
            "target_k": target_k,
            "mu_star": round(mu_star, 4),
            "reached": False,
            "deficit_k": round(target_k, 2),
            "lambda_needed": None,
            "lambda_factor": None,
            "omega_needed_mev": None,
            "omega_factor": None,
            "note": "No positive coupling or phonon frequency to evaluate 293 K gap.",
        }

    unit_dlam = base_dlam / base_lam
    solved_tc = tc_k
    if solved_tc is None:
        solved_tc = eliashberg_tc_from_dlam(wp, base_dlam, mu_star=mu_star)

    reached = bool(solved_tc >= target_k)
    deficit_k = round(max(0.0, target_k - solved_tc), 2)

    # 1. Exact lambda needed at fixed spectral shape & fixed omega_log by bisecting rho(T=293K) == 1.
    lam_needed: float | None = None
    lam_factor: float | None = None
    if eliashberg_rho(wp, unit_dlam * max_lambda, target_k, mu_star=mu_star) >= 1.0:
        lo_l = 0.05
        hi_l = max_lambda
        if eliashberg_rho(wp, unit_dlam * lo_l, target_k, mu_star=mu_star) >= 1.0:
            lam_needed = lo_l
        else:
            for _ in range(34):
                mid_l = 0.5 * (lo_l + hi_l)
                if eliashberg_rho(wp, unit_dlam * mid_l, target_k, mu_star=mu_star) > 1.0:
                    hi_l = mid_l
                else:
                    lo_l = mid_l
                if hi_l - lo_l < 1e-4:
                    break
            lam_needed = round(0.5 * (lo_l + hi_l), 3)
        lam_factor = round(lam_needed / base_lam, 3) if base_lam > 0 else None

    # 2. Exact omega_log scaling at fixed lambda (linear frequency invariance in Eliashberg).
    omega_factor: float | None = None
    omega_needed_mev: float | None = None
    if solved_tc > 0.0 and omega_log_mev > 0.0:
        omega_factor = round(target_k / solved_tc, 3)
        omega_needed_mev = round(omega_log_mev * (target_k / solved_tc), 2)

    if reached:
        note = (
            f"Model reaches {solved_tc:.1f} K (>= {target_k:.0f} K) at mu* = {mu_star:.2f}. "
            "Model solution only; does not establish structural stability or synthesis."
        )
    else:
        lam_part = (
            f"needs lambda >= {lam_needed:.2f} (x{lam_factor:.2f}) at fixed omega_log = {omega_log_mev:.1f} meV"
            if lam_needed is not None and lam_factor is not None
            else f"no lambda up to {max_lambda:g} reaches {target_k:.0f} K at fixed omega_log = {omega_log_mev:.1f} meV"
        )
        om_part = (
            f"or omega_log ~ {omega_needed_mev:.0f} meV (x{omega_factor:.2f}) at fixed lambda = {base_lam:.2f}"
            if omega_needed_mev is not None and omega_factor is not None
            else "coupling sits below the Eliashberg solver floor at this mu*"
        )
        note = f"{deficit_k:.1f} K below {target_k:.0f} K at mu* = {mu_star:.2f}: {lam_part}, {om_part}."

    return {
        "target_k": target_k,
        "mu_star": round(mu_star, 4),
        "reached": reached,
        "deficit_k": deficit_k,
        "lambda_needed": lam_needed,
        "lambda_factor": lam_factor,
        "omega_needed_mev": omega_needed_mev,
        "omega_factor": omega_factor,
        "note": note,
    }


def downsample_curve(
    w: np.ndarray,
    a2f: np.ndarray,
    max_points: int = 160,
) -> list[dict[str, float]]:
    """Return <= max_points (<= 180) {omega_mev, a2f} points preserving peaks."""
    cap = max(16, min(int(max_points), 180))
    w_arr = np.asarray(w, dtype=float)
    a_arr = np.clip(np.asarray(a2f, dtype=float), 0.0, None)
    n = len(w_arr)
    if n == 0:
        return []
    if n <= cap:
        return [
            {"omega_mev": round(float(wv), 3), "a2f": round(float(av), 5)}
            for wv, av in zip(w_arr, a_arr)
        ]
    # Bucket downsampling retaining local peak per bin so sharp spectral peaks remain visible
    edges = np.linspace(0, n, cap + 1, dtype=int)
    pts: list[dict[str, float]] = []
    for b in range(cap):
        start, end = int(edges[b]), int(edges[b + 1])
        if end <= start:
            continue
        seg = a_arr[start:end]
        idx = start + int(np.argmax(seg))
        pts.append(
            {
                "omega_mev": round(float(w_arr[idx]), 3),
                "a2f": round(float(a_arr[idx]), 5),
            }
        )
    return pts


def solve_spectrum_bundle(
    w: np.ndarray,
    a2f: np.ndarray,
    mu_star: float = 0.10,
    modes: list[dict[str, Any]] | None = None,
    mu_sweep: tuple[float, ...] = DEFAULT_MU_SWEEP,
    max_curve_points: int = 160,
) -> dict[str, Any]:
    """Run complete pure-NumPy Eliashberg + Allen-Dynes + mu* sweep + 293 K gap bundle."""
    if modes is not None:
        w_solve, dlam_solve = normalize_modes(modes)
        w_plot, a2f_plot = modes_to_spectrum_curve(modes, n_points=max_curve_points)
    else:
        w_plot = np.asarray(w, dtype=float)
        a2f_plot = np.clip(np.asarray(a2f, dtype=float), 0.0, None)
        w_solve, dlam_solve = spectrum_to_dlam(w_plot, a2f_plot)

    mom = moments_from_dlam(w_solve, dlam_solve)
    tc_el = eliashberg_tc_from_dlam(w_solve, dlam_solve, mu_star=mu_star)
    tc_ad = allen_dynes_tc(mom["lambda"], mom["omega_log_mev"], mom["omega_2_mev"], mu_star)

    sweep_vals: list[float] = sorted({round(float(m), 4) for m in (*mu_sweep, mu_star) if 0.0 <= m <= 0.5})
    mu_sensitivity = []
    for m_val in sweep_vals:
        el_m = tc_el if abs(m_val - mu_star) < 1e-9 else eliashberg_tc_from_dlam(w_solve, dlam_solve, mu_star=m_val)
        ad_m = tc_ad if abs(m_val - mu_star) < 1e-9 else allen_dynes_tc(
            mom["lambda"], mom["omega_log_mev"], mom["omega_2_mev"], m_val
        )
        mu_sensitivity.append(
            {
                "mu_star": round(m_val, 3),
                "eliashberg_tc_k": round(el_m, 2),
                "allen_dynes_tc_k": round(ad_m, 2),
            }
        )

    gap = gap_to_293k(
        lam=mom["lambda"],
        omega_log_mev=mom["omega_log_mev"],
        omega_2_mev=mom["omega_2_mev"],
        mu_star=mu_star,
        target_k=TARGET_TC_K,
        tc_k=tc_el,
        w=w_solve,
        dlam=dlam_solve,
    )
    curve = downsample_curve(w_plot, a2f_plot, max_points=max_curve_points)

    return {
        "mu_star": round(float(mu_star), 4),
        "eliashberg_tc_k": round(tc_el, 2),
        "allen_dynes_tc_k": round(tc_ad, 2),
        "solver_status": "model_solution" if tc_el > 0.0 else "below_floor",
        "moments": {
            "lambda": round(mom["lambda"], 4),
            "omega_log_mev": round(mom["omega_log_mev"], 2),
            "omega_2_mev": round(mom["omega_2_mev"], 2),
            "fast_share_100mev": round(mom["fast_share_100mev"], 4),
            "omega_max_mev": round(mom["omega_max_mev"], 2),
        },
        "mu_sensitivity": mu_sensitivity,
        "gap_to_293k": gap,
        "curve": curve,
    }


def evaluate_gates(
    dos_at_fermi_level: float | None = None,
    abs_final_stress_kbar: float | None = None,
    lowest_phonon_thz: float | None = None,
    lambda_gap_relative: float | None = None,
    hydrogen_participation: float | None = None,
    lambda_val: float | None = None,
    omega_log_mev: float | None = None,
) -> dict[str, Any]:
    """Evaluate all 6 reconciled criteria_rule gates in strict order (0..5)."""
    results: list[dict[str, Any]] = []
    first_failed: str | None = None
    passed_count = 0
    failed_count = 0
    missing_count = 0

    def _record(spec: dict[str, Any], value: Any, passed: bool | None, detail: str) -> None:
        nonlocal first_failed, passed_count, failed_count, missing_count
        if passed is True:
            status = "pass"
            passed_count += 1
        elif passed is False:
            status = "fail"
            failed_count += 1
            if first_failed is None:
                first_failed = spec["id"]
        else:
            status = "missing"
            missing_count += 1
        results.append(
            {
                "order": spec["order"],
                "id": spec["id"],
                "plain": spec["plain"],
                "quantity": spec["quantity"],
                "operator": spec["operator"],
                "threshold": spec["threshold"],
                "unit": spec["unit"],
                "value": value,
                "status": status,
                "detail": detail,
                "set_before_data": spec["set_before_data"],
                "limits": spec["limits"],
            }
        )

    # Gate 0: metal (dos_at_fermi_level > 0.01)
    s0 = GATES_SPEC[0]
    if dos_at_fermi_level is None:
        _record(s0, None, None, "dos_at_fermi_level not supplied")
    else:
        ok = float(dos_at_fermi_level) > 0.01
        _record(
            s0,
            round(float(dos_at_fermi_level), 5),
            ok,
            f"DOS(E_F) = {dos_at_fermi_level:.4f} {'>' if ok else '<='} 0.01 states/spin/Ry/cell",
        )

    # Gate 1: relaxed (|final_stress_kbar| <= 20 kbar)
    s1 = GATES_SPEC[1]
    if abs_final_stress_kbar is None:
        _record(s1, None, None, "abs_final_stress_kbar not supplied")
    else:
        val = abs(float(abs_final_stress_kbar))
        ok = val <= 20.0
        _record(
            s1,
            round(val, 3),
            ok,
            f"|final stress| = {val:.2f} {'<=' if ok else '>'} 20 kbar",
        )

    # Gate 2: stable (lowest_phonon_thz >= -0.5 THz)
    s2 = GATES_SPEC[2]
    if lowest_phonon_thz is None:
        _record(s2, None, None, "lowest_phonon_thz not supplied")
    else:
        val = float(lowest_phonon_thz)
        ok = val >= -0.5
        _record(
            s2,
            round(val, 3),
            ok,
            f"lowest phonon = {val:.2f} {'>=' if ok else '<'} -0.5 THz (Gamma ASR)",
        )

    # Gate 3: spectrum_valid (lambda_gap_relative <= 0.25)
    s3 = GATES_SPEC[3]
    if lambda_gap_relative is None:
        _record(s3, None, None, "lambda_gap_relative not supplied")
    else:
        val = abs(float(lambda_gap_relative))
        ok = val <= 0.25
        _record(
            s3,
            round(val, 4),
            ok,
            f"relative lambda gap = {val * 100:.1f}% {'<=' if ok else '>'} 25%",
        )

    # Gate 4: hydrogen_carries (hydrogen_participation >= 0.5)
    s4 = GATES_SPEC[4]
    if hydrogen_participation is None:
        _record(s4, None, None, "hydrogen_participation not supplied")
    else:
        val = float(hydrogen_participation)
        ok = val >= 0.5
        _record(
            s4,
            round(val, 4),
            ok,
            f"hydrogen eigenvector participation = {val * 100:.1f}% {'>=' if ok else '<'} 50%",
        )

    # Gate 5: strong_coupling (lambda >= 1.5 and omega_log_mev >= 80)
    s5 = GATES_SPEC[5]
    if lambda_val is None or omega_log_mev is None:
        val_obj = {
            "lambda": None if lambda_val is None else round(float(lambda_val), 4),
            "omega_log_mev": None if omega_log_mev is None else round(float(omega_log_mev), 2),
        }
        _record(s5, val_obj, None, "requires both lambda_val and omega_log_mev")
    else:
        lv = float(lambda_val)
        wv = float(omega_log_mev)
        ok = lv >= 1.5 and wv >= 80.0
        _record(
            s5,
            {"lambda": round(lv, 4), "omega_log_mev": round(wv, 2)},
            ok,
            f"lambda = {lv:.2f} (min 1.5), omega_log = {wv:.1f} meV (min 80 meV)",
        )

    if failed_count > 0:
        overall_status = "fail"
    elif missing_count > 0:
        overall_status = "incomplete"
    else:
        overall_status = "pass_all"

    return {
        "policy": "criteria_rule (reconciled with score_cells.py and bench-policy.json)",
        "overall_status": overall_status,
        "first_failed_gate": first_failed,
        "passed_count": passed_count,
        "failed_count": failed_count,
        "missing_count": missing_count,
        "inputs": {
            "dos_at_fermi_level": dos_at_fermi_level,
            "abs_final_stress_kbar": abs_final_stress_kbar,
            "lowest_phonon_thz": lowest_phonon_thz,
            "lambda_gap_relative": lambda_gap_relative,
            "hydrogen_participation": hydrogen_participation,
            "lambda_val": lambda_val,
            "omega_log_mev": omega_log_mev,
        },
        "gates": results,
        "passing_means": PASSING_MEANS,
        "claim_requires": CLAIM_REQUIRES,
        "disclaimer": NON_CLAIM_DISCLAIMER,
    }
