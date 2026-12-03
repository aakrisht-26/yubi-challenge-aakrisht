"""Point-in-time behaviour of MarketData on the hand-written fixture."""

from __future__ import annotations

import datetime as dt

import pandas as pd
import pytest

from datafix import FIXTURE
from ivengine.bondmath import DayCount
from ivengine.data import MarketData, load_market_data


@pytest.fixture(scope="module")
def md() -> MarketData:
    return load_market_data(FIXTURE)[0]


def test_rating_at_uses_action_on_its_effective_date(md: MarketData) -> None:
    assert md.rating_at("ISS002", "2025-02-14") == "A+"


def test_rating_at_day_before_effective_date_uses_previous_action(md: MarketData) -> None:
    assert md.rating_at("ISS002", dt.date(2025, 2, 13)) == "AA-"


def test_rating_before_first_action_or_unknown_issuer_is_none(md: MarketData) -> None:
    assert md.rating_at("ISS002", "2021-05-09") is None
    assert md.rating_at("ISS002", "2021-05-10") == "AA-"
    assert md.rating_at("ISS999", "2030-01-01") is None


@pytest.mark.parametrize(
    "t", ["2021-01-01", "2023-06-30", "2025-01-06", "2025-02-16", "2025-12-31"]
)
def test_as_of_contains_nothing_dated_after_t(md: MarketData, t: str) -> None:
    view = md.as_of(t)
    ts = pd.Timestamp(t)
    assert (view.bonds["issue_date"] <= ts).all()
    assert (view.rating_actions["effective_date"] <= ts).all()
    assert (view.trades["trade_date"] <= ts).all()
    assert (view.riskfree_quotes["quote_date"] <= ts).all()
    assert view.as_of_date == ts


def test_as_of_keeps_everything_dated_on_or_before_t(md: MarketData) -> None:
    view = md.as_of("2025-01-06")
    assert sorted(view.trades["trade_id"]) == ["T0001", "T0002"]
    assert len(view.riskfree_quotes) == 4
    assert len(view.bonds) == 3


def test_as_of_cannot_move_forward_past_an_earlier_view(md: MarketData) -> None:
    early = md.as_of("2025-01-10")
    assert early.as_of("2025-12-31") == early


def test_accessors_return_copies(md: MarketData) -> None:
    trades = md.trades
    trades.loc[:, "clean_price"] = -1.0
    assert (md.trades["clean_price"] > 0).all()
    with pytest.raises(AttributeError):
        md.as_of_date = pd.Timestamp("2020-01-01")  # type: ignore[misc]


def test_bond_terms_convert_to_fixed_rate_bond(md: MarketData) -> None:
    b = md.bond("INE002B08033")
    assert (b.coupon_rate, b.freq, b.day_count, b.eom) == (0.0975, 12, DayCount.THIRTY_360, False)
    assert (b.issue_date, b.maturity_date) == (dt.date(2024, 1, 31), dt.date(2034, 1, 31))
    with pytest.raises(KeyError):
        md.bond("NOPE")
