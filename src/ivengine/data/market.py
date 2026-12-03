"""Point-in-time market data container."""

from __future__ import annotations

import datetime as dt
import hashlib
from dataclasses import dataclass

import pandas as pd

from ivengine.bondmath import DayCount, FixedRateBond

DateLike = dt.date | pd.Timestamp | str


def to_timestamp(t: DateLike) -> pd.Timestamp:
    """Normalize a date-like value to a midnight ``pd.Timestamp``."""
    ts = pd.Timestamp(t)
    if ts.tzinfo is not None:
        raise ValueError(f"dates must be timezone-naive, got {t!r}")
    return ts.normalize()


def _readonly(df: pd.DataFrame) -> pd.DataFrame:
    return df.reset_index(drop=True).copy(deep=True)


@dataclass(frozen=True, eq=False)
class MarketData:
    """Validated bonds, rating actions, trades and risk-free quotes.

    Immutable: accessors return copies, and ``as_of`` returns a new container. Build one with
    :func:`ivengine.data.load_market_data` or :func:`ivengine.data.parse_tables`.

    ``as_of(t)`` keeps only records dated on or before t: bonds with ``issue_date <= t``, rating
    actions with ``effective_date <= t``, trades with ``trade_date <= t`` and quotes with
    ``quote_date <= t``.
    """

    _bonds: pd.DataFrame
    _rating_actions: pd.DataFrame
    _trades: pd.DataFrame
    _riskfree: pd.DataFrame
    as_of_date: pd.Timestamp | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "_bonds", _readonly(self._bonds))
        object.__setattr__(self, "_rating_actions", _readonly(self._rating_actions))
        object.__setattr__(self, "_trades", _readonly(self._trades))
        object.__setattr__(self, "_riskfree", _readonly(self._riskfree))

    # --- accessors (copies) ---------------------------------------------------------------------

    @property
    def bonds(self) -> pd.DataFrame:
        return self._bonds.copy()

    @property
    def rating_actions(self) -> pd.DataFrame:
        return self._rating_actions.copy()

    @property
    def trades(self) -> pd.DataFrame:
        return self._trades.copy()

    @property
    def riskfree_quotes(self) -> pd.DataFrame:
        return self._riskfree.copy()

    # --- point-in-time ----------------------------------------------------------------------------

    def as_of(self, t: DateLike) -> MarketData:
        """View restricted to records dated on or before ``t``."""
        ts = to_timestamp(t)
        if self.as_of_date is not None and ts > self.as_of_date:
            ts = self.as_of_date
        return MarketData(
            self._bonds[self._bonds["issue_date"] <= ts],
            self._rating_actions[self._rating_actions["effective_date"] <= ts],
            self._trades[self._trades["trade_date"] <= ts],
            self._riskfree[self._riskfree["quote_date"] <= ts],
            ts,
        )

    def rating_at(self, issuer_id: str, t: DateLike) -> str | None:
        """Rating from the latest action with ``effective_date <= t``; ``None`` if none exists."""
        ts = to_timestamp(t)
        ra = self._rating_actions
        rows = ra[(ra["issuer_id"] == issuer_id) & (ra["effective_date"] <= ts)]
        if rows.empty:
            return None
        return str(rows.iloc[-1]["rating"])  # sorted by (issuer_id, effective_date)

    def bond(self, isin: str) -> FixedRateBond:
        """Bond terms as a :class:`FixedRateBond`."""
        rows = self._bonds[self._bonds["isin"] == isin]
        if rows.empty:
            raise KeyError(f"unknown isin {isin!r}")
        r = rows.iloc[0]
        return FixedRateBond(
            coupon_rate=float(r["coupon_rate"]),
            freq=int(r["coupon_freq"]),
            day_count=DayCount.parse(str(r["day_count"])),
            issue_date=r["issue_date"].date(),
            maturity_date=r["maturity_date"].date(),
            face=float(r["face_value"]),
            eom=bool(r["eom"]),
        )

    # --- identity -------------------------------------------------------------------------------

    def fingerprint(self) -> str:
        """sha256 over a canonical CSV rendering of all four tables and the as-of date."""
        h = hashlib.sha256()
        h.update(str(self.as_of_date).encode())
        for df in (self._bonds, self._rating_actions, self._trades, self._riskfree):
            h.update(df.to_csv(index=False, lineterminator="\n", float_format="%.17g").encode())
        return h.hexdigest()

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, MarketData):
            return NotImplemented
        return (
            self.as_of_date == other.as_of_date
            and self._bonds.equals(other._bonds)
            and self._rating_actions.equals(other._rating_actions)
            and self._trades.equals(other._trades)
            and self._riskfree.equals(other._riskfree)
        )

    __hash__ = None  # type: ignore[assignment]

    def __repr__(self) -> str:
        return (
            f"MarketData(bonds={len(self._bonds)}, rating_actions={len(self._rating_actions)}, "
            f"trades={len(self._trades)}, riskfree_quotes={len(self._riskfree)}, "
            f"as_of={None if self.as_of_date is None else self.as_of_date.date()})"
        )
