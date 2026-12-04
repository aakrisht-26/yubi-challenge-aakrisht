"""Statistical tests and scores for the backtest.

All functions are pure and deterministic (the bootstrap takes an explicit Generator).

- Kupiec (1995) proportion-of-failures test: x misses in n trials against a miss probability p,

      LR_pof = -2 [(n - x) ln(1 - p) + x ln p] + 2 [(n - x) ln(1 - x/n) + x ln(x/n)]  ~ chi2(1)

- Christoffersen (1998) independence test on a time-ordered 0/1 miss sequence, with n_ij the
  number of transitions i -> j, pi_0 = n01 / (n00 + n01), pi_1 = n11 / (n10 + n11),
  pi = (n01 + n11) / (n00 + n01 + n10 + n11):

      LR_ind = -2 ln L(pi) + 2 ln L(pi_0, pi_1)  ~ chi2(1)
      ln L(pi)        = (n00 + n10) ln(1 - pi) + (n01 + n11) ln pi
      ln L(pi_0,pi_1) = n00 ln(1 - pi_0) + n01 ln pi_0 + n10 ln(1 - pi_1) + n11 ln pi_1

  and the conditional-coverage statistic LR_cc = LR_pof + LR_ind ~ chi2(2). 0 ln 0 = 0 throughout.

- Diebold and Mariano (1995) on a loss-differential series d_t (here daily mean absolute error of
  model A minus model B): DM = mean(d) / sqrt(S / T), S the Newey-West (Bartlett kernel) long-run
  variance with L lags, S = g_0 + 2 sum_(k=1..L) (1 - k / (L + 1)) g_k,
  g_k = (1/T) sum_(t>k) (d_t - dbar)(d_(t-k) - dbar). Default L = floor(4 (T / 100)^(2/9)).
  Two-sided p-value from the standard normal.

- Circular moving-block bootstrap over days for the difference of pooled MAEs: blocks of
  consecutive days of length b = ceil(T^(1/3)) are drawn with replacement until T days are
  collected; the statistic is sum(abs_err_A - abs_err_B) / count over the drawn days.

- Winkler (1972) interval score for a central (1 - alpha) interval [l, u] and outcome y:

      W = (u - l) + (2 / alpha)(l - y) 1[y < l] + (2 / alpha)(y - u) 1[y > u]
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.stats import chi2, norm  # type: ignore[import-untyped]

FloatArray = NDArray[np.float64]


def _xlogy(x: float, y: float) -> float:
    """x ln y with 0 ln 0 = 0."""
    return 0.0 if x == 0 else x * math.log(y)


@dataclass(frozen=True)
class LRResult:
    statistic: float
    p_value: float
    df: int


def kupiec_pof(misses: int, n: int, p: float) -> LRResult:
    """Kupiec proportion-of-failures likelihood-ratio test (p = nominal miss probability)."""
    if n <= 0:
        return LRResult(math.nan, math.nan, 1)
    x = misses
    ll0 = _xlogy(n - x, 1.0 - p) + _xlogy(x, p)
    phat = x / n
    ll1 = _xlogy(n - x, 1.0 - phat) + _xlogy(x, phat)
    lr = max(-2.0 * (ll0 - ll1), 0.0)
    return LRResult(lr, float(chi2.sf(lr, 1)), 1)


def transition_counts(misses: NDArray[np.bool_]) -> tuple[int, int, int, int]:
    """(n00, n01, n10, n11) of a 0/1 sequence."""
    m = np.asarray(misses, dtype=bool)
    a, b = m[:-1], m[1:]
    return (
        int(np.sum(~a & ~b)),
        int(np.sum(~a & b)),
        int(np.sum(a & ~b)),
        int(np.sum(a & b)),
    )


def christoffersen_independence(misses: NDArray[np.bool_]) -> LRResult:
    """Christoffersen independence LR test on a time-ordered miss sequence."""
    n00, n01, n10, n11 = transition_counts(misses)
    total = n00 + n01 + n10 + n11
    if total == 0 or n00 + n01 == 0 or n10 + n11 == 0:
        return LRResult(math.nan, math.nan, 1)
    pi0 = n01 / (n00 + n01)
    pi1 = n11 / (n10 + n11)
    pi = (n01 + n11) / total
    ll0 = _xlogy(n00 + n10, 1.0 - pi) + _xlogy(n01 + n11, pi)
    ll1 = _xlogy(n00, 1.0 - pi0) + _xlogy(n01, pi0) + _xlogy(n10, 1.0 - pi1) + _xlogy(n11, pi1)
    lr = max(-2.0 * (ll0 - ll1), 0.0)
    return LRResult(lr, float(chi2.sf(lr, 1)), 1)


def christoffersen_cc(misses: NDArray[np.bool_], p: float) -> LRResult:
    """Conditional coverage: LR_pof + LR_ind ~ chi2(2)."""
    m = np.asarray(misses, dtype=bool)
    pof = kupiec_pof(int(m.sum()), len(m), p)
    ind = christoffersen_independence(m)
    lr = pof.statistic + ind.statistic
    if not math.isfinite(lr):
        return LRResult(math.nan, math.nan, 2)
    return LRResult(lr, float(chi2.sf(lr, 2)), 2)


def newey_west_lags(t: int) -> int:
    """floor(4 (T / 100)^(2/9))."""
    return math.floor(4.0 * (t / 100.0) ** (2.0 / 9.0)) if t > 0 else 0


def newey_west_variance(d: FloatArray, lags: int) -> float:
    """Bartlett-kernel long-run variance of a series (divisor T)."""
    x = np.asarray(d, dtype=np.float64)
    t = len(x)
    e = x - x.mean()
    s = float(e @ e) / t
    for k in range(1, min(lags, t - 1) + 1):
        g = float(e[k:] @ e[:-k]) / t
        s += 2.0 * (1.0 - k / (lags + 1.0)) * g
    return s


@dataclass(frozen=True)
class DMResult:
    mean_diff: float
    statistic: float
    p_value: float
    lags: int
    n: int


def diebold_mariano(d: FloatArray, lags: int | None = None) -> DMResult:
    """Diebold-Mariano test of E[d] = 0 with a Newey-West variance (two-sided)."""
    x = np.asarray(d, dtype=np.float64)
    x = x[np.isfinite(x)]
    t = len(x)
    if t < 3:
        return DMResult(math.nan, math.nan, math.nan, 0, t)
    lag = newey_west_lags(t) if lags is None else lags
    var = newey_west_variance(x, lag)
    mean = float(x.mean())
    if var <= 0:
        return DMResult(mean, math.nan, math.nan, lag, t)
    stat = mean / math.sqrt(var / t)
    return DMResult(mean, stat, float(2.0 * norm.sf(abs(stat))), lag, t)


def block_bootstrap_mae_diff(
    sum_abs_a: FloatArray,
    sum_abs_b: FloatArray,
    counts: FloatArray,
    rng: np.random.Generator,
    reps: int = 2000,
    block: int | None = None,
    confidence: float = 0.95,
) -> tuple[float, float, float]:
    """(point, lo, hi) for pooled MAE_A - MAE_B with a circular moving-block day bootstrap.

    Inputs are per day: the sums of absolute errors of A and B over the same observations, and
    their count.
    """
    sa = np.asarray(sum_abs_a, dtype=np.float64)
    sb = np.asarray(sum_abs_b, dtype=np.float64)
    n = np.asarray(counts, dtype=np.float64)
    t = len(n)
    if t == 0 or n.sum() == 0:
        return (math.nan, math.nan, math.nan)
    point = float((sa.sum() - sb.sum()) / n.sum())
    b = max(1, math.ceil(t ** (1.0 / 3.0))) if block is None else block
    n_blocks = math.ceil(t / b)
    starts = rng.integers(0, t, size=(reps, n_blocks))
    idx = (starts[:, :, None] + np.arange(b)[None, None, :]) % t
    idx = idx.reshape(reps, -1)[:, :t]
    diff = sa - sb
    stats = diff[idx].sum(axis=1) / np.maximum(n[idx].sum(axis=1), 1e-300)
    a = (1.0 - confidence) / 2.0
    lo, hi = np.quantile(stats, [a, 1.0 - a])
    return (point, float(lo), float(hi))


def winkler_score(lo: FloatArray, hi: FloatArray, y: FloatArray, alpha: float) -> FloatArray:
    """Winkler interval score per observation (NaN where the interval is not finite)."""
    lo_, hi_, y_ = (np.asarray(v, dtype=np.float64) for v in (lo, hi, y))
    out: FloatArray = (
        (hi_ - lo_)
        + (2.0 / alpha) * np.maximum(lo_ - y_, 0.0)
        + (2.0 / alpha) * np.maximum(y_ - hi_, 0.0)
    )
    return out
