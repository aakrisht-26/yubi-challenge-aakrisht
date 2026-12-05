"""Nelson-Siegel(-Svensson) risk-free curve on effective annual yields.

Curve (tenor tau in years, decays lam > 0):

    NS:  y(tau) = b0 + b1 L1(tau/lam1) + b2 L2(tau/lam1)
    NSS: y(tau) = NS + b3 L2(tau/lam2)
    L1(x) = (1 - e^(-x)) / x,   L2(x) = L1(x) - e^(-x)

L1 -> 1 and L2 -> 0 as tau -> 0; both use -expm1(-x)/x and a series below x = 1e-6, so the curve
is continuous at tau = 0 with y(0) = b0 + b1.

Fit: for fixed decays the betas are weighted least squares with a tiny ridge. lam1 is profiled
over a log-spaced grid and refined by a bounded scalar search on log(lam1).

Robustness: the starting fit is the best of the all-quotes fit and the n leave-one-out fits,
scored by the median absolute residual over all quotes, so a single bad quote cannot bend the
starting point. Then two rounds of Huber reweighting: w_i = min(1, c s / |r_i|) with
s = max(1.4826 median|r|, floor), and w_i = 0 when |r_i| > max(reject_z s, reject_floor) (a
gross error, so model misfit of a genuine quote is not rejected); betas are
refitted and lambda re-profiled. Without the rejection a 100 bp error keeps a weight near 0.007,
enough to drag the free decay lambda and move neighbouring tenors by several bp.

Svensson is used only with at least
``svensson_min_quotes`` quotes and a lower BIC on the inlier quotes (Huber weight 1),
BIC = m ln(SSE / m) + k ln m, k = 4 (NS) or 6 (NSS), m inliers.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize_scalar  # type: ignore[import-untyped]

from ivengine.config import CurveConfig

FloatArray = NDArray[np.float64]
_SMALL_X = 1e-6
_SSE_FLOOR = 1e-24


def _ratio(tau: FloatArray, lam: FloatArray | float) -> FloatArray:
    """tau / lambda. It may overflow to inf for an absurd tenor; the loadings at inf are their
    exact limits (l1 = l2 = 0), so the overflow is harmless and not reported."""
    with np.errstate(over="ignore"):
        out: FloatArray = np.asarray(tau, dtype=np.float64) / lam
    return out


def _l1_l2(x: FloatArray) -> tuple[FloatArray, FloatArray]:
    x = np.asarray(x, dtype=np.float64)
    small = x < _SMALL_X
    xs = np.where(small, 1.0, x)
    # The series is evaluated on small arguments only (np.where computes both branches, and
    # x * x overflows for a huge tenor even though that branch is not selected).
    xm = np.where(small, x, 0.0)
    l1 = np.where(small, 1.0 - xm / 2.0 + xm * xm / 6.0, -np.expm1(-xs) / xs)
    l2 = np.where(small, xm / 2.0 - xm * xm / 3.0, l1 - np.exp(-xs))
    return l1, l2


def loadings(tau: FloatArray, lambdas: tuple[float, ...]) -> FloatArray:
    """Design matrix (n, 3) for NS or (n, 4) for NSS."""
    t = np.asarray(tau, dtype=np.float64)
    l1, l2 = _l1_l2(_ratio(t, lambdas[0]))
    cols = [np.ones_like(t), l1, l2]
    if len(lambdas) == 2:
        cols.append(_l1_l2(_ratio(t, lambdas[1]))[1])
    return np.column_stack(cols)


@dataclass(frozen=True)
class CurveFit:
    """A fitted risk-free curve of effective annual yields."""

    betas: tuple[float, ...]
    lambdas: tuple[float, ...]
    n_quotes: int
    rmse_bp: float
    """Root mean square fitting error over all quotes, in bp."""
    huber_weights: tuple[float, ...]

    @property
    def model(self) -> str:
        return "NSS" if len(self.lambdas) == 2 else "NS"

    def eay(self, tenor: FloatArray | float) -> FloatArray:
        """Effective annual risk-free yield at ``tenor`` years (vectorized)."""
        t = np.maximum(np.atleast_1d(np.asarray(tenor, dtype=np.float64)), 0.0)
        out: FloatArray = loadings(t, self.lambdas) @ np.asarray(self.betas)
        return out


def _wls(x: FloatArray, y: FloatArray, w: FloatArray, ridge: float) -> tuple[FloatArray, float]:
    xtw = x.T * w
    a = xtw @ x
    a = a + ridge * max(np.trace(a), 1e-300) / a.shape[0] * np.eye(a.shape[0])
    b = np.linalg.solve(a, xtw @ y)
    r = y - x @ b
    return b, float(np.sum(w * r * r))


def _grid_design(tau: FloatArray, lam_grid: FloatArray) -> FloatArray:
    """NS design matrices for every lambda in the grid, shape (G, n, 3)."""
    l1, l2 = _l1_l2(_ratio(tau[None, :], lam_grid[:, None]))
    return np.stack([np.ones_like(l1), l1, l2], axis=-1)


def _batch_fit(
    x: FloatArray, y: FloatArray, w: FloatArray, ridge: float
) -> tuple[FloatArray, FloatArray]:
    """Weighted ridge LS for stacked designs.

    ``x`` is (G, n, 3) and ``w`` is (C, n); returns betas (C, G, 3) and weighted SSE (C, G).
    """
    xtw = np.swapaxes(x, 1, 2)[None, :, :, :] * w[:, None, None, :]  # (C, G, 3, n)
    a = xtw @ x[None]  # (C, G, 3, 3)
    scale = ridge * np.maximum(np.trace(a, axis1=2, axis2=3), 1e-300) / 3.0
    a = a + scale[..., None, None] * np.eye(3)
    b = np.linalg.solve(a, (xtw @ y)[..., None])[..., 0]  # (C, G, 3)
    r = y[None, None, :] - np.einsum("gnk,cgk->cgn", x, b)
    sse = np.sum(w[:, None, :] * r * r, axis=2)
    return b, sse


def _fit_ns(
    tau: FloatArray, y: FloatArray, w: FloatArray, cfg: CurveConfig, refine: bool = True
) -> tuple[FloatArray, float, float]:
    grid = np.geomspace(cfg.lambda_min, cfg.lambda_max, cfg.lambda_grid_size)
    _, sse = _batch_fit(_grid_design(tau, grid), y, w[None, :], cfg.ridge)
    k = int(np.argmin(sse[0]))
    lo = math.log(grid[max(k - 1, 0)])
    hi = math.log(grid[min(k + 1, len(grid) - 1)])

    def objective(log_lam: float) -> float:
        return _wls(loadings(tau, (math.exp(log_lam),)), y, w, cfg.ridge)[1]

    best_lam, best_sse = float(grid[k]), float(sse[0, k])
    if refine and hi > lo:
        res = minimize_scalar(
            objective, bounds=(lo, hi), method="bounded", options={"xatol": 1e-10}
        )
        if res.success and float(res.fun) <= best_sse:
            best_lam, best_sse = math.exp(float(res.x)), float(res.fun)
    b, sse_best = _wls(loadings(tau, (best_lam,)), y, w, cfg.ridge)
    return b, best_lam, sse_best


def _fit_nss(
    tau: FloatArray, y: FloatArray, w: FloatArray, cfg: CurveConfig
) -> tuple[FloatArray, tuple[float, float], float]:
    """Svensson fit over a coarse grid of (lam1, lam2) pairs with lam2 >= ~2.4 lam1 (batched)."""
    grid = np.geomspace(cfg.lambda_min, cfg.lambda_max, 12)
    l1, l2 = _l1_l2(_ratio(tau[None, :], grid[:, None]))  # (12, n)
    i1, i2 = np.triu_indices(len(grid), k=2)
    pairs = [(float(grid[a]), float(grid[b])) for a, b in zip(i1, i2, strict=True)]
    x = np.stack([np.ones((len(i1), len(tau))), l1[i1], l2[i1], l2[i2]], axis=-1)  # (P, n, 4)
    xtw = np.swapaxes(x, 1, 2) * w
    a_mat = xtw @ x
    scale = cfg.ridge * np.maximum(np.trace(a_mat, axis1=1, axis2=2), 1e-300) / 4.0
    a_mat = a_mat + scale[:, None, None] * np.eye(4)
    betas = np.linalg.solve(a_mat, (xtw @ y)[..., None])[..., 0]
    r = y[None, :] - np.einsum("pnk,pk->pn", x, betas)
    sse = np.sum(w * r * r, axis=1)
    k = int(np.argmin(sse))
    return betas[k], pairs[k], float(sse[k])


def _robust_start(tau: FloatArray, y: FloatArray, cfg: CurveConfig) -> tuple[FloatArray, float]:
    """Best of the all-quotes and leave-one-out NS fits by median absolute residual (all quotes).

    Every candidate weight vector and every grid lambda is solved in one batch.
    """
    n = len(tau)
    weights = [np.ones(n)]
    if n >= 5:
        weights += [np.where(np.arange(n) == i, 0.0, 1.0) for i in range(n)]
    w = np.stack(weights)  # (C, n)
    grid = np.geomspace(cfg.lambda_min, cfg.lambda_max, cfg.lambda_grid_size)
    x = _grid_design(tau, grid)
    b, sse = _batch_fit(x, y, w, cfg.ridge)
    g = np.argmin(sse, axis=1)  # best lambda per candidate
    c_idx = np.arange(len(w))
    best_b = b[c_idx, g]  # (C, 3)
    resid = y[None, :] - np.einsum("cnk,ck->cn", x[g], best_b)
    score = np.median(np.abs(resid), axis=1)
    c = int(np.argmin(score))
    return best_b[c], float(grid[g[c]])


def _huber_weights(r: FloatArray, cfg: CurveConfig) -> FloatArray:
    s = max(1.4826 * float(np.median(np.abs(r))), cfg.min_scale_bp * 1e-4)
    a = np.abs(r)
    out: FloatArray = np.where(a <= cfg.huber_c * s, 1.0, cfg.huber_c * s / np.maximum(a, 1e-300))
    out = np.where(a > max(cfg.reject_z * s, cfg.reject_floor_bp * 1e-4), 0.0, out)
    return out


def fit_curve(tenors: FloatArray, eays: FloatArray, cfg: CurveConfig) -> CurveFit:
    """Fit the curve to effective annual yields at ``tenors`` (years > 0). Needs >= 3 quotes."""
    tau = np.asarray(tenors, dtype=np.float64)
    y = np.asarray(eays, dtype=np.float64)
    n = len(tau)
    if n < 3:
        raise ValueError(f"need at least 3 quotes to fit a curve, got {n}")
    b, lam = _robust_start(tau, y, cfg)
    w = np.ones(n)
    for k in range(cfg.huber_rounds):
        r = y - loadings(tau, (lam,)) @ b
        w = _huber_weights(r, cfg)
        b, lam, _ = _fit_ns(tau, y, w, cfg, refine=k == cfg.huber_rounds - 1)
    betas: FloatArray = b
    lambdas: tuple[float, ...] = (lam,)
    inlier = w >= 1.0
    m = int(inlier.sum())
    if n >= cfg.svensson_min_quotes and m >= 7:
        b2, lams2, _ = _fit_nss(tau, y, w, cfg)
        # Compare models on inlier quotes only, so a downweighted bad quote cannot vote for the
        # model with more freedom to chase it.
        r_ns = (y - loadings(tau, lambdas) @ betas)[inlier]
        r_nss = (y - loadings(tau, lams2) @ b2)[inlier]
        sse_ns = float(np.sum(r_ns * r_ns))
        sse_nss = float(np.sum(r_nss * r_nss))
        bic_ns = m * math.log(max(sse_ns, _SSE_FLOOR) / m) + 4 * math.log(m)
        bic_nss = m * math.log(max(sse_nss, _SSE_FLOOR) / m) + 6 * math.log(m)
        if bic_nss < bic_ns:
            betas, lambdas = b2, lams2
    resid = y - loadings(tau, lambdas) @ betas
    return CurveFit(
        betas=tuple(float(v) for v in betas),
        lambdas=lambdas,
        n_quotes=n,
        rmse_bp=float(np.sqrt(np.mean(resid * resid)) * 1e4),
        huber_weights=tuple(float(v) for v in w),
    )
