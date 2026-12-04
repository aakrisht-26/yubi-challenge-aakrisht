"""value(t) and holdout(t) never depend on records dated after t."""

from __future__ import annotations

import copy
import datetime as dt

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ivengine import engine
from minimarket import Trade, standard_market

BASE = standard_market(n_issuers=9, n_days=30, seed=4)


@settings(max_examples=12, deadline=None)
@given(
    cut=st.integers(min_value=10, max_value=27),
    seed=st.integers(0, 10_000),
    method=st.sampled_from(engine.METHODS),
)
@pytest.mark.slow
def test_perturbing_records_after_t_leaves_value_and_holdout_at_t_unchanged(
    cut: int, seed: int, method: str
) -> None:
    import numpy as np

    rng = np.random.default_rng(seed)
    t = BASE.quote_days[cut]
    changed = copy.deepcopy(BASE)
    for x in changed.trades:
        if x.date > t and x.spread is not None:
            x.spread += float(rng.normal(0, 0.01))
            x.notional *= float(rng.uniform(0.1, 10))
    later = [d for d in BASE.quote_days if d > t]
    for k in range(int(rng.integers(1, 20))):
        d = later[int(rng.integers(len(later)))]
        isin = BASE.specs[int(rng.integers(len(BASE.specs)))].isin
        changed.trades.append(Trade(f"NEW{k}", d, isin, float(rng.uniform(0.0, 0.08))))
    changed.ratings.append(("ISS001", later[0], "BBB"))
    changed.ratings.append(("ISS002", later[-1], "AAA"))
    for d in later:
        changed.quote_shift[d] = float(rng.normal(0, 0.005))
    a, b = BASE.market(), changed.market()
    pd.testing.assert_frame_equal(
        engine.value(t, a, method=method).frame, engine.value(t, b, method=method).frame
    )
    pd.testing.assert_frame_equal(
        engine.holdout(t, a, method=method), engine.holdout(t, b, method=method)
    )


def test_weekend_trade_is_invisible_on_friday_and_visible_on_saturday() -> None:
    mm = copy.deepcopy(BASE)
    friday = next(d for d in mm.quote_days if d.weekday() == 4 and d > mm.quote_days[10])
    saturday = friday + dt.timedelta(days=1)
    isin = mm.specs[0].isin
    base_md = mm.market()
    mm.trades.append(Trade("SAT", saturday, isin, 0.02))
    with_sat = mm.market()
    for method in engine.METHODS:
        pd.testing.assert_frame_equal(
            engine.value(friday, base_md, method=method).frame,
            engine.value(friday, with_sat, method=method).frame,
        )
    sat = engine.value(saturday, with_sat, method="last_spread").frame.set_index("isin")
    assert str(sat.at[isin, "last_obs_date"]) == saturday.isoformat()
    assert engine.holdout(saturday, with_sat).shape[0] == 1
