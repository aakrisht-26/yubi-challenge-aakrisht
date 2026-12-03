"""Realism summary of a simulated market.

Computed from the in-memory :class:`SimResult` (for ground truth) and from the market data loaded
back through :func:`ivengine.data.load_market_data` (for what the engine will actually see), so it
never reads the truth folder from disk.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from ivengine.data import DataQualityReport, MarketData
from ivengine.data.schema import RATING_SCALE
from ivengine.sim.generate import SimResult


@dataclass(frozen=True)
class RealismSummary:
    bonds: int
    issuers: int
    business_days: int
    trades_loaded: int
    share_bonds_trading_per_day: float
    share_no_trade_last_30_days: float
    share_never_traded: float
    median_days_between_trades: float
    mean_true_spread_bp_by_rating: dict[str, float]
    event_counts: dict[str, int]
    quarantined: int
    duplicates_removed: int

    def render(self) -> str:
        lines = [
            "Realism summary",
            f"  bonds {self.bonds}, issuers {self.issuers}, business days {self.business_days}, "
            f"trades after loading {self.trades_loaded}",
            f"  share of live bonds trading per day (mean): {self.share_bonds_trading_per_day:.3f}",
            "  share of live bonds with no trade in the last 30 days: "
            f"{self.share_no_trade_last_30_days:.3f}",
            f"  share of bonds never traded: {self.share_never_traded:.3f}",
            f"  median calendar days between trades: {self.median_days_between_trades:.1f}",
            "  mean true spread by rating (bp):",
        ]
        lines += [f"    {r:<4} {v:8.1f}" for r, v in self.mean_true_spread_bp_by_rating.items()]
        lines.append("  events:")
        lines += [f"    {k:<18} {v}" for k, v in self.event_counts.items()]
        lines.append(f"  quarantined rows after loading: {self.quarantined}")
        lines.append(f"  exact duplicates removed after loading: {self.duplicates_removed}")
        return "\n".join(lines)


def realism_summary(
    result: SimResult, market: MarketData, report: DataQualityReport
) -> RealismSummary:
    trades = market.trades
    bonds = market.bonds
    days = pd.to_datetime(pd.Series(result.business_days))
    issue = bonds.set_index("isin")["issue_date"]
    maturity = bonds.set_index("isin")["maturity_date"]

    traded_per_day = trades.groupby("trade_date")["isin"].nunique()
    shares = []
    for d in days:
        live = int(((issue <= d) & (maturity > d)).sum())
        if live:
            shares.append(traded_per_day.get(d, 0) / live)
    last = days.iloc[-1]
    live_last = bonds[(bonds["issue_date"] <= last) & (bonds["maturity_date"] > last)]["isin"]
    recent = set(trades[trades["trade_date"] > last - pd.Timedelta(days=30)]["isin"])
    no_recent = float(np.mean([i not in recent for i in live_last])) if len(live_last) else 0.0
    never = 1.0 - trades["isin"].nunique() / max(len(bonds), 1)

    gaps: list[float] = []
    for _, g in trades.groupby("isin"):
        dates = np.sort(g["trade_date"].unique())
        if len(dates) > 1:
            gaps += list(np.diff(dates).astype("timedelta64[D]").astype(float))
    median_gap = float(np.median(gaps)) if gaps else float("nan")

    fv = result.fair_values
    by_rating = fv.groupby("rating")["fair_spread"].mean() * 1e4
    spread_by_rating = {r: float(by_rating[r]) for r in RATING_SCALE if r in by_rating.index}
    counts = result.events["event_type"].value_counts()
    event_counts = {k: int(counts[k]) for k in sorted(counts.index)}
    return RealismSummary(
        bonds=len(bonds),
        issuers=bonds["issuer_id"].nunique(),
        business_days=len(days),
        trades_loaded=len(trades),
        share_bonds_trading_per_day=float(np.mean(shares)) if shares else 0.0,
        share_no_trade_last_30_days=no_recent,
        share_never_traded=float(never),
        median_days_between_trades=median_gap,
        mean_true_spread_bp_by_rating=spread_by_rating,
        event_counts=event_counts,
        quarantined=report.quarantined_count,
        duplicates_removed=sum(report.duplicates_removed.values()),
    )
