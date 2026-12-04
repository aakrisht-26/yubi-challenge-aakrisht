"""Systematic spread surface S(x) fitted by weighted ridge regression.

    S(x) = beta[rating] + gamma[sector] + eta[seniority] + (d0 + d1 * ord) * log(1 + tenor)

1. Weighted ridge on observations: one effect per observed rating (no intercept), sector and
   seniority effects shrunk toward 0 with penalty ``group_ridge``, a tiny ``base_ridge`` on the
   rating and tenor terms.
2. Rating effects are projected onto a non-decreasing sequence in the ordinal by weighted
   pool-adjacent-violators (weights = total observation weight per rating).
3. With ratings fixed, sector, seniority, d0 and d1 are refitted once; if d1 < 0 it is set to 0
   and the rest refitted. With beta non-decreasing, d1 >= 0 and log(1 + tenor) >= 0, S is
   non-decreasing in the rating at every tenor.

Ratings with no observations in the window are expressed as linear combinations of observed
rating effects: linear interpolation in the ordinal between observed neighbours; beyond the
observed range, extension with the slope of the last two observed ratings (non-negative after
PAV); a single observed rating is extended flat. Unseen sectors and seniorities get effect 0.

Surface variance at x: x' C x with C = sigma2 (X'WX + P)^-1 from step 1 and
sigma2 = sum w r^2 / (sum w - p) from the final residuals.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ivengine.config import SurfaceConfig

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]
BoolArray = NDArray[np.bool_]

N_RATINGS = 18
OBSERVED, INTERPOLATED, EXTRAPOLATED = 0, 1, 2


def pav_non_decreasing(values: FloatArray, weights: FloatArray) -> FloatArray:
    """Weighted isotonic (non-decreasing) regression by pool-adjacent-violators."""
    level: list[float] = []
    weight: list[float] = []
    size: list[int] = []
    for v, w in zip(values.tolist(), weights.tolist(), strict=True):
        level.append(v)
        weight.append(max(w, 1e-12))
        size.append(1)
        while len(level) > 1 and level[-2] > level[-1]:
            w2 = weight[-2] + weight[-1]
            v2 = (level[-2] * weight[-2] + level[-1] * weight[-1]) / w2
            n2 = size[-2] + size[-1]
            level[-2:] = [v2]
            weight[-2:] = [w2]
            size[-2:] = [n2]
    out = np.repeat(np.array(level), np.array(size))
    result: FloatArray = out.astype(np.float64)
    return result


def rating_combination(observed: IntArray) -> tuple[FloatArray, IntArray]:
    """Matrix C (19, m): rating effect of ordinal o = C[o] @ beta_observed; and status per o."""
    m = len(observed)
    c = np.zeros((N_RATINGS + 1, m))
    status = np.full(N_RATINGS + 1, EXTRAPOLATED, dtype=np.int64)
    pos = {int(o): i for i, o in enumerate(observed)}
    for o in range(1, N_RATINGS + 1):
        if o in pos:
            c[o, pos[o]] = 1.0
            status[o] = OBSERVED
            continue
        hi = int(np.searchsorted(observed, o))
        if 0 < hi < m:
            lo_o, hi_o = int(observed[hi - 1]), int(observed[hi])
            t = (o - lo_o) / (hi_o - lo_o)
            c[o, hi - 1] = 1.0 - t
            c[o, hi] = t
            status[o] = INTERPOLATED
        elif hi >= m:  # beyond the riskiest observed rating
            if m >= 2:
                a, b = int(observed[-2]), int(observed[-1])
                k = (o - b) / (b - a)
                c[o, m - 1] = 1.0 + k
                c[o, m - 2] = -k
            else:
                c[o, m - 1] = 1.0
        else:  # better than the best observed rating
            if m >= 2:
                a, b = int(observed[0]), int(observed[1])
                k = (a - o) / (b - a)
                c[o, 0] = 1.0 + k
                c[o, 1] = -k
            else:
                c[o, 0] = 1.0
    return c, status


@dataclass(frozen=True)
class Surface:
    rating_comb: FloatArray  # (19, m)
    rating_status: IntArray  # (19,)
    rating_weight: FloatArray  # (19,) total observation weight per rating in the window
    beta: FloatArray  # (m,) observed rating effects after PAV
    sector_effect: FloatArray  # (n_sectors,)
    sector_seen: BoolArray
    seniority_effect: FloatArray  # (3,)
    d0: float
    d1: float
    sigma2: float
    cov: FloatArray  # covariance of the step-1 parameter vector
    col_sector: IntArray  # column index per sector in the step-1 design, -1 if unseen
    col_seniority: IntArray
    n_obs: int

    @property
    def rating_effect(self) -> FloatArray:
        out: FloatArray = self.rating_comb @ self.beta
        return out

    def value(
        self, ord_: IntArray, sector: IntArray, seniority: IntArray, lt: FloatArray
    ) -> FloatArray:
        out: FloatArray = (
            self.rating_effect[ord_]
            + self.sector_effect[sector]
            + self.seniority_effect[seniority]
            + (self.d0 + self.d1 * ord_) * lt
        )
        return out

    def design(
        self, ord_: IntArray, sector: IntArray, seniority: IntArray, lt: FloatArray
    ) -> FloatArray:
        """Rows of the step-1 design for arbitrary points (used for the variance)."""
        m = self.rating_comb.shape[1]
        p = self.cov.shape[0]
        x = np.zeros((len(ord_), p))
        x[:, :m] = self.rating_comb[ord_]
        for j, col in enumerate(self.col_sector):
            if col >= 0:
                x[sector == j, col] = 1.0
        for j, col in enumerate(self.col_seniority):
            if col >= 0:
                x[seniority == j, col] = 1.0
        x[:, p - 2] = lt
        x[:, p - 1] = ord_ * lt
        return x

    def variance(
        self, ord_: IntArray, sector: IntArray, seniority: IntArray, lt: FloatArray
    ) -> FloatArray:
        x = self.design(ord_, sector, seniority, lt)
        out: FloatArray = np.einsum("ij,jk,ik->i", x, self.cov, x)
        return np.maximum(out, 0.0)


def _solve(
    x: FloatArray, y: FloatArray, w: FloatArray, penalty: FloatArray
) -> tuple[FloatArray, FloatArray]:
    xtw = x.T * w
    a = xtw @ x + np.diag(penalty)
    a_inv = np.linalg.inv(a)
    return a_inv @ (xtw @ y), a_inv


def fit_surface(
    ord_: IntArray,
    sector: IntArray,
    seniority: IntArray,
    lt: FloatArray,
    spread: FloatArray,
    w: FloatArray,
    n_sectors: int,
    cfg: SurfaceConfig,
) -> Surface | None:
    """Fit on observations; ``None`` if there are none."""
    n = len(spread)
    if n == 0:
        return None
    observed = np.unique(ord_)
    m = len(observed)
    sec_seen = np.unique(sector)
    sen_seen = np.unique(seniority)
    col_sector = np.full(n_sectors, -1, dtype=np.int64)
    col_sector[sec_seen] = m + np.arange(len(sec_seen))
    col_seniority = np.full(3, -1, dtype=np.int64)
    col_seniority[sen_seen] = m + len(sec_seen) + np.arange(len(sen_seen))
    p = m + len(sec_seen) + len(sen_seen) + 2
    x = np.zeros((n, p))
    x[np.arange(n), np.searchsorted(observed, ord_)] = 1.0
    x[np.arange(n), col_sector[sector]] = 1.0
    x[np.arange(n), col_seniority[seniority]] = 1.0
    x[:, p - 2] = lt
    x[:, p - 1] = ord_ * lt
    penalty = np.full(p, cfg.base_ridge)
    penalty[m : p - 2] = cfg.group_ridge
    b, a_inv = _solve(x, spread, w, penalty)

    rating_w = np.bincount(np.searchsorted(observed, ord_), weights=w, minlength=m)
    beta = pav_non_decreasing(b[:m], rating_w)

    # Refit the other terms once with the rating effects fixed.
    target = spread - beta[np.searchsorted(observed, ord_)]
    rest = x[:, m:]
    pen_rest = penalty[m:]
    g, _ = _solve(rest, target, w, pen_rest)
    if g[-1] < 0.0:
        g_wo, _ = _solve(rest[:, :-1], target, w, pen_rest[:-1])
        g = np.append(g_wo, 0.0)
    sector_effect = np.zeros(n_sectors)
    sector_effect[sec_seen] = g[: len(sec_seen)]
    seniority_effect = np.zeros(3)
    seniority_effect[sen_seen] = g[len(sec_seen) : len(sec_seen) + len(sen_seen)]
    d0, d1 = float(g[-2]), float(g[-1])

    comb, status = rating_combination(observed)
    weight_all = np.zeros(N_RATINGS + 1)
    weight_all[observed] = rating_w
    fitted = (
        (comb @ beta)[ord_]
        + sector_effect[sector]
        + seniority_effect[seniority]
        + (d0 + d1 * ord_) * lt
    )
    r = spread - fitted
    dof = max(float(w.sum()) - p, 1.0)
    sigma2 = float(np.sum(w * r * r) / dof)
    seen = np.zeros(n_sectors, dtype=bool)
    seen[sec_seen] = True
    return Surface(
        rating_comb=comb,
        rating_status=status,
        rating_weight=weight_all,
        beta=beta,
        sector_effect=sector_effect,
        sector_seen=seen,
        seniority_effect=seniority_effect,
        d0=d0,
        d1=d1,
        sigma2=sigma2,
        cov=sigma2 * a_inv,
        col_sector=col_sector,
        col_seniority=col_seniority,
        n_obs=n,
    )
