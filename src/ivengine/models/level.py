"""Daily market level index: the common proportional move of credit spreads.

For observation day d with clean observations j (after the outlier filter) and the previous
observation day's final fit (surface S_prev and issuer effects u_prev):

    P_j   = S_prev(x_j) + u_prev(k_j)                       previous fitted spread of bond j
    r_j   = (s_j - P_j) / P_j                               relative residual, for P_j >= floor
    m_d   = symmetric weighted median of r_j (notional weights w_j)
    n_eff = (sum w)^2 / sum w^2                             Kish effective sample size
    g_d   = m_d n_eff / (n_eff + kappa)                     shrunk toward 0
    I_d   = I_(d-1) (1 + g_d),   I = 1 on the first observation day

Guards (none of them binds in a normally populated market):

- Observations with P_j below ``floor_bp`` (10 bp) are left out: a relative move is not defined
  against a fitted spread that is not positive (possible in thin buckets).
- A day with fewer than ``min_obs`` (5) usable observations carries the index forward (g_d = 0),
  as the stress factor does.
- g_d is not capped above; it is only raised to ``min_return`` (-0.9) so the index stays
  positive.

The move is proportional rather than additive because the common credit factor moves
wider-spread ratings by more basis points. A weighted median ignores a minority of bad prints.
Before the surface is fitted at t, every window observation is rolled to t's level,
s_adj = s_obs I_t / I_(day of obs); observations dated t are used as they are.
"""

from __future__ import annotations

import numpy as np
from numpy.typing import NDArray

from ivengine.config import LevelIndexConfig

FloatArray = NDArray[np.float64]


def symmetric_weighted_median(values: FloatArray, weights: FloatArray) -> float:
    """Midpoint of the lower and upper weighted medians.

    The lower median alone (the smallest value whose cumulative weight reaches half) is biased
    low when the half-weight point falls between two values, for example the minimum of two
    equally weighted values; summed over many thin days that bias makes the index drift.
    """
    order = np.argsort(values, kind="stable")
    v = np.asarray(values, dtype=np.float64)[order]
    c = np.cumsum(np.asarray(weights, dtype=np.float64)[order])
    half = 0.5 * c[-1]
    lo = int(np.searchsorted(c, half, side="left"))
    hi = min(int(np.searchsorted(c, half, side="right")), len(v) - 1)
    upper = v[hi] if np.isclose(c[lo], half, rtol=1e-12, atol=0.0) else v[lo]
    return 0.5 * (float(v[lo]) + float(upper))


def level_return(
    spread: FloatArray, fitted: FloatArray, weights: FloatArray, cfg: LevelIndexConfig
) -> tuple[float, float]:
    """(g_d, n_eff) for one day's observations; (0, 0) without usable observations."""
    s = np.asarray(spread, dtype=np.float64)
    p = np.asarray(fitted, dtype=np.float64)
    w = np.asarray(weights, dtype=np.float64)
    floor = cfg.floor_bp * 1e-4
    r = (s - p) / np.maximum(p, floor)
    # A relative move is defined only against a positive fitted spread: observations whose
    # previous fit is below the floor (possible in thin buckets) carry no level information.
    ok = np.isfinite(r) & np.isfinite(w) & (w > 0) & (p >= floor)
    if not ok.any():
        return 0.0, 0.0
    r, w = r[ok], w[ok]
    n_eff = float(w.sum() ** 2 / np.sum(w * w))
    if len(r) < cfg.min_obs:
        return 0.0, n_eff
    g = symmetric_weighted_median(r, w) * n_eff / (n_eff + cfg.kappa)
    return max(float(g), cfg.min_return), n_eff
