"""Results never depend on which dates were valued earlier in the same process.

Fits are memoized per date, including fits for dates without observations. The residual dynamics
of a hold-out must come from the last observation day before it, never from whatever date was
fitted most recently, so ``value`` and ``holdout`` give identical frames in every call order.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

import pandas as pd
import pytest

from ivengine import engine
from ivengine.config import EngineConfig
from ivengine.data import MarketData
from minimarket import MiniMarket, standard_market

# Short windows, so the window start moves between a trade-free day and the next observation
# day and a fit cached for the trade-free day differs from the observation day's fit.
CFG = dataclasses.replace(
    EngineConfig(),
    surface=dataclasses.replace(EngineConfig().surface, lookback_days=10),
    issuer=dataclasses.replace(EngineConfig().issuer, lookback_days=10),
    residual=dataclasses.replace(EngineConfig().residual, min_pairs=5),
)
GAP = 30
ORDERS = (
    ("value_gap", "value_later", "holdout_after_gap", "holdout_later"),
    ("holdout_later", "holdout_after_gap", "value_later", "value_gap"),
    ("value_later", "holdout_after_gap", "value_gap", "holdout_later"),
    ("holdout_after_gap", "value_gap", "holdout_later", "value_later"),
    ("value_gap", "holdout_later", "value_later", "holdout_after_gap"),
)
"""Each call first and last at least once, the trade-free day both before and after the rest."""


@pytest.fixture(scope="module")
def gap_market() -> MiniMarket:
    mm = standard_market(n_days=40, seed=3)
    gap = mm.quote_days[GAP]
    mm.trades = [x for x in mm.trades if x.date != gap]  # curve quotes stay
    return mm


def _calls(mm: MiniMarket) -> dict[str, Callable[[MarketData], pd.DataFrame]]:
    days = mm.quote_days
    return {
        "value_gap": lambda md: engine.value(days[GAP], md, CFG).frame,
        "value_later": lambda md: engine.value(days[GAP + 4], md, CFG).frame,
        "holdout_after_gap": lambda md: engine.holdout(days[GAP + 1], md, CFG),
        "holdout_later": lambda md: engine.holdout(days[GAP + 3], md, CFG),
    }


def test_value_and_holdout_do_not_depend_on_call_order(gap_market: MiniMarket) -> None:
    calls = _calls(gap_market)
    reference: dict[str, pd.DataFrame] = {}
    for order in ORDERS:
        md = gap_market.market()  # a fresh MarketData object has a fresh estimator
        out = {name: calls[name](md) for name in order}
        for name, frame in out.items():
            if name not in reference:
                reference[name] = frame
            else:
                pd.testing.assert_frame_equal(frame, reference[name], check_exact=True)


def test_latest_fit_before_skips_fits_cached_for_trade_free_days(gap_market: MiniMarket) -> None:
    md = gap_market.market()
    days = gap_market.quote_days
    est = engine.estimator_for(md, CFG)
    engine.value(days[GAP], md, CFG)  # caches a fit for the trade-free day
    fit = est.latest_fit_before(days[GAP + 1].toordinal())
    assert fit is not None
    assert fit.day == days[GAP - 1].toordinal()
