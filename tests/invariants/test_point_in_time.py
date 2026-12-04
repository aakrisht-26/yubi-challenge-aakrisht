"""Changing or adding any record dated after t never changes the as_of(t) view."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest
from hypothesis import given
from hypothesis import strategies as st

from datafix import FIXTURE
from ivengine.data import parse_tables
from ivengine.data.schema import INPUT_FILES, RATING_SCALE

ISINS = ["INE001A07011", "INE002B07022", "INE002B08033"]


def _raw() -> dict[str, pd.DataFrame | None]:
    return {
        name: pd.read_csv(FIXTURE / name, dtype=str, keep_default_na=False, na_filter=False)
        for name in INPUT_FILES
    }


@st.composite
def future_changes(draw: st.DrawFn) -> tuple[dt.date, dict[str, pd.DataFrame | None]]:
    t = draw(st.dates(min_value=dt.date(2024, 1, 31), max_value=dt.date(2025, 6, 30)))
    raw = _raw()
    after = st.dates(min_value=t + dt.timedelta(days=1), max_value=dt.date(2027, 12, 31))

    trades = raw["trades.csv"]
    assert trades is not None
    # Rewrite the price of every existing trade dated after t.
    late = pd.to_datetime(trades["trade_date"]) > pd.Timestamp(t)
    trades.loc[late, "clean_price"] = str(draw(st.floats(50, 150)))
    # Add new trades after t (some valid, some that will be quarantined).
    for k in range(draw(st.integers(0, 6))):
        isin = draw(st.sampled_from([*ISINS, "INE000X00000"]))
        price = draw(st.sampled_from(["99.5", "101.25", "-3"]))
        new = {
            "trade_id": f"N{k:04d}",
            "trade_date": draw(after).isoformat(),
            "isin": isin,
            "clean_price": price,
            "notional": "1000000",
            "reported_yield": "",
        }
        trades = pd.concat([trades, pd.DataFrame([new])], ignore_index=True)
    raw["trades.csv"] = trades

    ratings = raw["rating_actions.csv"]
    assert ratings is not None
    for _ in range(draw(st.integers(0, 4))):
        new = {
            "issuer_id": draw(st.sampled_from(["ISS001", "ISS002", "ISS003"])),
            "effective_date": draw(after).isoformat(),
            "rating": draw(st.sampled_from(RATING_SCALE)),
        }
        ratings = pd.concat([ratings, pd.DataFrame([new])], ignore_index=True)
    raw["rating_actions.csv"] = ratings.drop_duplicates(
        subset=["issuer_id", "effective_date"], keep="first"
    )

    quotes = raw["riskfree_quotes.csv"]
    assert quotes is not None
    late = pd.to_datetime(quotes["quote_date"]) > pd.Timestamp(t)
    quotes.loc[late, "yield"] = str(draw(st.floats(-0.01, 0.2)))
    raw["riskfree_quotes.csv"] = quotes
    return t, raw


@given(future_changes())
@pytest.mark.slow
def test_records_dated_after_t_never_change_the_as_of_t_view(
    case: tuple[dt.date, dict[str, pd.DataFrame | None]],
) -> None:
    t, changed = case
    base, _ = parse_tables(_raw())
    modified, _ = parse_tables(changed)
    assert modified.as_of(t) == base.as_of(t)
    for issuer in ("ISS001", "ISS002", "ISS003"):
        assert modified.rating_at(issuer, t) == base.rating_at(issuer, t)
