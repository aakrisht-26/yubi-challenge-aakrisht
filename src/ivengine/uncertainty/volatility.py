"""Volatility filter for conformal scores: a daily market stress factor m_t.

Hold-out scores are z_j = |s_obs - s_hat| / sigma_hat. sigma_hat has no market-wide volatility term,
so in a stress period every z_j is larger by a common factor. Model z_j = m_d |eps_j| on day d with
eps_j exchangeable across days. If eps_j is standard normal, z_j^2 / m_d^2 is chi-square with one
degree of freedom, whose median is 0.45494, so

    v_d = median_j(z_j^2) / 0.45494

is a robust estimate of m_d^2 from the hold-outs of observation day d. (Only ratios of m over time
matter: the conformal quantile absorbs the level, so the normal assumption only fixes the scale.)

The factor follows an EWMA over observation days in date order (RiskMetrics, lambda = 0.94):

    m_(next)^2 = lambda m^2 + (1 - lambda) v_d

- Days with fewer than ``vol_min_scores`` finite scores, or with v_d not finite or not positive,
  carry m forward.
- Start: while observation day d lies in the first ``calib_window_days`` business days after the
  first observation day, m^2 is the mean of the usable v over the days processed so far. At the end
  of that window it equals the mean of v over the first calibration window; the EWMA starts from
  there. Before any usable day m = 1.
- m_t at valuation date t uses only observation days strictly before t.

This is the filtered historical simulation idea from Value-at-Risk (Barone-Adesi et al. 1999,
Hull and White 1998): devolatilise past scores by their own day's factor, z~_j = z_j / m_(day j),
take the conformal quantile q~ of the devolatilised scores, and rescale by today's factor, giving
the interval s_hat +/- q~ sigma_hat m_t.
"""

from __future__ import annotations

import bisect
import datetime as dt
import math
from collections.abc import Callable

import numpy as np
from numpy.typing import NDArray

FloatArray = NDArray[np.float64]

CHI2_1_MEDIAN = 0.454936423119572676
"""Median of the chi-square distribution with one degree of freedom."""


def daily_variance(scores: FloatArray, min_scores: int) -> float:
    """v = median(z^2) / 0.45494 over the finite scores; NaN if fewer than ``min_scores``."""
    z = np.asarray(scores, dtype=np.float64)
    z = z[np.isfinite(z)]
    if len(z) < max(min_scores, 1):
        return math.nan
    return float(np.median(z * z)) / CHI2_1_MEDIAN


def ewma_update(m2: float, v: float, lam: float) -> float:
    """m^2 <- lambda m^2 + (1 - lambda) v."""
    return lam * m2 + (1.0 - lam) * v


def _busdays(a: int, b: int) -> int:
    return int(
        np.busday_count(
            np.datetime64(dt.date.fromordinal(a)), np.datetime64(dt.date.fromordinal(b))
        )
    )


class StressFactor:
    """Sequential stress factor over observation days (calendar ordinals), computed lazily."""

    def __init__(
        self,
        lam: float,
        min_scores: int,
        init_window_days: int,
        obs_days: Callable[[], list[int]],
        scores_fn: Callable[[int], FloatArray],
    ) -> None:
        self.lam = lam
        self.min_scores = min_scores
        self.init_window_days = init_window_days
        self._obs_days = obs_days
        self._scores_fn = scores_fn
        self.keys: list[int] = []
        """Processed observation days, ascending."""
        self.v: list[float] = []
        """v_d per processed day (NaN when the day carried m forward)."""
        self.m2_after: list[float] = []
        """m^2 after processing each day: the factor for any date after it, up to the next day."""
        self._first: int | None = None
        self._init_sum = 0.0
        self._init_n = 0

    def _process(self, d: int) -> None:
        v = daily_variance(self._scores_fn(d), self.min_scores)
        m2 = self.m2_after[-1] if self.m2_after else 1.0
        usable = math.isfinite(v) and v > 0.0
        if self._first is None:
            self._first = d
        in_init = _busdays(self._first, d) < self.init_window_days
        if usable:
            if in_init:
                self._init_sum += v
                self._init_n += 1
                m2 = self._init_sum / self._init_n
            else:
                m2 = ewma_update(m2, v, self.lam)
        self.keys.append(d)
        self.v.append(v if usable else math.nan)
        self.m2_after.append(m2)

    def _advance(self, key: int) -> None:
        last = self.keys[-1] if self.keys else None
        for d in self._obs_days():
            if d >= key:
                break
            if last is not None and d <= last:
                continue
            self._process(d)

    def m2_at(self, key: int) -> float:
        """m_t^2 for valuation date ``key``: the state after the last observation day < key."""
        self._advance(key)
        j = bisect.bisect_left(self.keys, key)
        return self.m2_after[j - 1] if j else 1.0

    def at(self, key: int) -> float:
        """m_t (1.0 before any usable observation day)."""
        return math.sqrt(self.m2_at(key))
