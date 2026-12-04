"""Split-conformal primitives.

Scores are normalized absolute errors S = |s_obs - s_hat| / sigma_hat. With n calibration scores,
the level 1 - alpha quantile is the k-th smallest score, k = ceil((n + 1)(1 - alpha)); if k > n the
quantile is +inf (no finite interval can be certified). For a new exchangeable score S_new,

    1 - alpha <= P(S_new <= q) <= 1 - alpha + 1 / (n + 1)

(the upper bound needs continuous scores without ties). The conformal p-value of a test score s is
p = (1 + #{calibration scores >= s}) / (n + 1), super-uniform under exchangeability.
"""

from __future__ import annotations

import math

import numpy as np
from numpy.typing import NDArray
from scipy.stats import norm  # type: ignore[import-untyped]

FloatArray = NDArray[np.float64]

GROUPS: tuple[str, ...] = ("<=5", "6-20", "21-60", ">60", "never")
POOLED = "pooled"


def conformal_index(n: int, alpha: float) -> int:
    """k = ceil((n + 1)(1 - alpha)), robust to binary rounding (0.9 * 10 is 9.000000000000002)."""
    return math.ceil(round((n + 1) * (1.0 - alpha), 9))


def conformal_quantile(sorted_scores: FloatArray, alpha: float) -> float:
    """k-th smallest of ``sorted_scores`` (ascending); +inf when k > n."""
    n = len(sorted_scores)
    k = conformal_index(n, alpha)
    if k > n:
        return math.inf
    if k < 1:
        return 0.0
    return float(sorted_scores[k - 1])


def conformal_pvalue(scores: FloatArray, score: float) -> float:
    """(1 + #{scores >= score}) / (n + 1)."""
    return float((1 + np.sum(scores >= score)) / (len(scores) + 1))


def staleness_group(staleness: FloatArray, edges: tuple[int, ...]) -> NDArray[np.object_]:
    """Bucket label from business days since the last observation (NaN = never traded)."""
    s = np.asarray(staleness, dtype=np.float64)
    out = np.full(s.shape, GROUPS[-1], dtype=object)
    finite = np.isfinite(s)
    idx = np.searchsorted(np.asarray(edges, dtype=np.float64), s[finite], side="left")
    out[finite] = np.asarray(GROUPS[: len(edges) + 1], dtype=object)[idx]
    return out


def nest(quantiles: FloatArray) -> FloatArray:
    """Cumulative maximum over levels sorted ascending, so higher levels are never narrower."""
    out: FloatArray = np.maximum.accumulate(np.asarray(quantiles, dtype=np.float64))
    return out


def aci_update(alpha_t: float, alpha: float, miss_rate: float, gamma: float) -> float:
    """Adaptive conformal inference (Gibbs and Candes 2021), batch form."""
    return alpha_t + gamma * (alpha - miss_rate)


def wilson_interval(k: int, n: int, confidence: float = 0.95) -> tuple[float, float]:
    """Wilson score interval for a binomial proportion k / n."""
    if n == 0:
        return (math.nan, math.nan)
    z = float(norm.ppf(0.5 + confidence / 2))
    p = k / n
    den = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / den
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / den
    return (centre - half, centre + half)
