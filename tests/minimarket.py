"""Build small synthetic MarketData objects for engine tests.

Trades are stored as G-spreads over the ``riskfree`` curve (or as explicit clean prices) and
priced with bondmath when the tables are built, so tests can shift, perturb or corrupt them.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from ivengine.bondmath import DayCount, FixedRateBond, clean_price
from ivengine.data import MarketData, parse_tables

TENORS = (0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 15.0, 30.0)


def business_days(start: dt.date, count: int) -> list[dt.date]:
    out, d = [], start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return out


def riskfree(t: float | np.ndarray, shift: float = 0.0) -> np.ndarray:
    """Smooth upward-sloping semiannual risk-free yield."""
    return np.asarray(0.065 + shift + 0.008 * (1 - np.exp(-np.asarray(t) / 3.0)))


@dataclass
class Spec:
    isin: str
    issuer: str
    sector: str = "NBFC"
    seniority: str = "senior_unsecured"
    coupon: float = 0.08
    freq: int = 1
    day_count: str = "ACT/365F"
    issue: dt.date = dt.date(2022, 1, 15)
    maturity: dt.date = dt.date(2030, 1, 15)
    size: float = 500.0

    def bond(self) -> FixedRateBond:
        return FixedRateBond(
            self.coupon, self.freq, DayCount.parse(self.day_count), self.issue, self.maturity
        )


@dataclass
class Trade:
    trade_id: str
    date: dt.date
    isin: str
    spread: float | None
    notional: float = 5e7
    price: float | None = None


@dataclass
class MiniMarket:
    specs: list[Spec]
    ratings: list[tuple[str, dt.date, str]]
    quote_days: list[dt.date]
    trades: list[Trade] = field(default_factory=list)
    quote_shift: dict[dt.date, float] = field(default_factory=dict)

    def spec(self, isin: str) -> Spec:
        return next(s for s in self.specs if s.isin == isin)

    def price_of(self, t: Trade) -> float:
        if t.price is not None:
            return t.price
        assert t.spread is not None
        spec = self.spec(t.isin)
        tau = (spec.maturity - t.date).days / 365.0
        rf_semi = float(riskfree(tau, self.quote_shift.get(t.date, 0.0)))
        eay = (1 + rf_semi / 2) ** 2 - 1 + t.spread
        y = spec.freq * ((1 + eay) ** (1 / spec.freq) - 1)
        return clean_price(spec.bond(), t.date, y)

    def raw(self) -> dict[str, pd.DataFrame | None]:
        bonds = pd.DataFrame(
            [
                {
                    "isin": s.isin,
                    "issuer_id": s.issuer,
                    "sector": s.sector,
                    "seniority": s.seniority,
                    "coupon_rate": repr(s.coupon),
                    "coupon_freq": str(s.freq),
                    "day_count": s.day_count,
                    "issue_date": s.issue.isoformat(),
                    "maturity_date": s.maturity.isoformat(),
                    "face_value": "100000",
                    "issue_size": repr(s.size),
                    "eom": "true",
                }
                for s in self.specs
            ]
        )
        ratings = pd.DataFrame(
            [
                {"issuer_id": i, "effective_date": d.isoformat(), "rating": r}
                for i, d, r in self.ratings
            ],
            columns=["issuer_id", "effective_date", "rating"],
        )
        trades = pd.DataFrame(
            [
                {
                    "trade_id": t.trade_id,
                    "trade_date": t.date.isoformat(),
                    "isin": t.isin,
                    "clean_price": repr(self.price_of(t)),
                    "notional": repr(t.notional),
                }
                for t in self.trades
            ],
            columns=["trade_id", "trade_date", "isin", "clean_price", "notional"],
        )
        quotes = pd.DataFrame(
            [
                {
                    "quote_date": d.isoformat(),
                    "tenor_years": repr(t),
                    "yield": repr(float(riskfree(t, self.quote_shift.get(d, 0.0)))),
                    "compounding_freq": "2",
                }
                for d in self.quote_days
                for t in TENORS
            ]
        )
        return {
            "bonds.csv": bonds,
            "rating_actions.csv": ratings,
            "trades.csv": trades,
            "riskfree_quotes.csv": quotes,
        }

    def market(self) -> MarketData:
        return parse_tables(self.raw())[0]


BASE_SPREAD = {"AAA": 0.008, "AA": 0.014, "A": 0.025, "BBB": 0.035}


def standard_market(
    n_issuers: int = 12,
    n_days: int = 40,
    seed: int = 0,
    ratings: tuple[str, ...] = ("AAA", "AA", "A"),
    trade_prob: float = 0.5,
    noise: float = 0.0003,
) -> MiniMarket:
    """Issuers cycling through ``ratings`` and 3 sectors, 2 bonds each, trades with spread noise
    of standard deviation ``noise`` (0 gives exact prints; the random draws are the same)."""
    rng = np.random.default_rng(seed)
    days = business_days(dt.date(2025, 3, 3), n_days)
    sectors = ["PSU", "NBFC", "Bank"]
    specs, rating_rows = [], []
    for k in range(n_issuers):
        issuer = f"ISS{k:03d}"
        rating_rows.append((issuer, dt.date(2020, 1, 1), ratings[k % len(ratings)]))
        for j, years in enumerate((3, 8)):
            specs.append(
                Spec(
                    isin=f"INE{k:03d}{j}",
                    issuer=issuer,
                    sector=sectors[k % 3],
                    maturity=dt.date(2025 + years, 1, 15),
                )
            )
    mm = MiniMarket(specs, rating_rows, days)
    issuer_effect = {f"ISS{k:03d}": rng.normal(0, 0.002) for k in range(n_issuers)}
    rating_of = {i: r for i, _, r in rating_rows}
    tid = 0
    for d in days:
        for s in specs:
            if rng.random() < trade_prob:
                spread = (
                    BASE_SPREAD[rating_of[s.issuer]]
                    + issuer_effect[s.issuer]
                    + noise * rng.normal(0, 1.0)
                )
                mm.trades.append(
                    Trade(f"T{tid:06d}", d, s.isin, spread, float(rng.choice([1e7, 5e7, 2e8])))
                )
                tid += 1
    return mm
