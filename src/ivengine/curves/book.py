"""Daily curve fits with point-in-time staleness handling."""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ivengine import flags
from ivengine.config import CurveConfig
from ivengine.curves.nelson_siegel import CurveFit, fit_curve


def business_days_between(start: dt.date, end: dt.date) -> int:
    """Mon-Fri business days in [start, end) (negative if end < start)."""
    return int(np.busday_count(start, end))


@dataclass(frozen=True)
class CurveLookup:
    """The curve to use on a valuation date, or ``None`` with flag NO_CURVE."""

    curve: CurveFit | None
    quote_date: dt.date | None
    flags: frozenset[str]


class CurveBook:
    """Fits one curve per quote date (memoized) from effective annual yields.

    Each quote is converted to an effective annual yield with its own compounding frequency
    before fitting: eay = (1 + y/f)^f - 1. The fit for a quote date uses only that date's quotes.
    A quote whose effective annual yield is not a finite double (a yield so large that the
    compounding overflows) carries no usable information and is left out of the fit.
    """

    def __init__(self, quotes: pd.DataFrame, config: CurveConfig) -> None:
        self.config = config
        q = quotes
        f = q["compounding_freq"].to_numpy(dtype=np.float64)
        with np.errstate(over="ignore"):
            eay = np.expm1(f * np.log1p(q["yield"].to_numpy(dtype=np.float64) / f))
        usable = np.isfinite(eay)
        dates = [d.date() for d in pd.to_datetime(q["quote_date"])]
        self._quotes: dict[dt.date, tuple[np.ndarray, np.ndarray]] = {}
        tenors = q["tenor_years"].to_numpy(dtype=np.float64)
        order: dict[dt.date, list[int]] = {}
        for i, d in enumerate(dates):
            order.setdefault(d, []).append(i)
        for d, idx in order.items():
            keep = [i for i in idx if usable[i]]
            self._quotes[d] = (tenors[keep], eay[keep])
        self.quote_dates: tuple[dt.date, ...] = tuple(sorted(self._quotes))
        self._fits: dict[dt.date, CurveFit | None] = {}

    def fit_on(self, quote_date: dt.date) -> CurveFit | None:
        """The fit for an exact quote date (``None`` if it has fewer than 3 quotes)."""
        if quote_date not in self._fits:
            tenors, eays = self._quotes[quote_date]
            self._fits[quote_date] = (
                fit_curve(tenors, eays, self.config) if len(tenors) >= 3 else None
            )
        return self._fits[quote_date]

    def lookup(self, t: dt.date) -> CurveLookup:
        """Latest usable quote date <= t within ``max_staleness_days`` business days."""
        i = int(
            np.searchsorted(
                np.array(self.quote_dates, dtype="datetime64[D]"), np.datetime64(t), "right"
            )
        )
        while i > 0:
            qd = self.quote_dates[i - 1]
            if business_days_between(qd, t) > self.config.max_staleness_days:
                break
            fit = self.fit_on(qd)
            if fit is not None:
                stale = frozenset({flags.CURVE_STALE}) if qd < t else frozenset()
                return CurveLookup(fit, qd, stale)
            i -= 1
        return CurveLookup(None, None, frozenset({flags.NO_CURVE}))
