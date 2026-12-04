"""engine.value and engine.holdout: outliers, invariance, consistency, flags, hold-out exclusion."""

from __future__ import annotations

import copy
import datetime as dt

import numpy as np
import pandas as pd
import pytest

from ivengine import engine, flags
from ivengine.bondmath import clean_price
from ivengine.data import parse_tables
from minimarket import Spec, Trade, standard_market

METHODS = engine.METHODS


@pytest.fixture(scope="module")
def mm_and_md():  # type: ignore[no-untyped-def]
    mm = standard_market()
    return mm, mm.market()


def _last_day(mm) -> dt.date:  # type: ignore[no-untyped-def]
    return mm.quote_days[-1]


@pytest.mark.parametrize("method", METHODS)
def test_value_returns_every_alive_bond_with_finite_numbers(mm_and_md, method: str) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_and_md
    v = engine.value(_last_day(mm), md, method=method)
    assert len(v.frame) == len(mm.specs)
    assert v.frame["spread"].notna().all()
    assert (v.frame["clean_price"] > 0).all()


@pytest.mark.parametrize("method", METHODS)
def test_output_prices_are_consistent_with_bondmath(mm_and_md, method: str) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_and_md
    t = _last_day(mm)
    f = engine.value(t, md, method=method).frame
    for r in f.to_dict("records"):
        bond = md.bond(r["isin"])
        assert r["clean_price"] == pytest.approx(clean_price(bond, t, r["yield"]), abs=1e-9)
        assert r["dirty_price"] == pytest.approx(r["clean_price"] + r["accrued"], abs=1e-12)
        eay = (1 + r["yield"] / bond.freq) ** bond.freq - 1
        assert eay - r["curve_eay"] == pytest.approx(r["spread"], abs=1e-12)


def test_hier_spread_is_the_sum_of_its_components(mm_and_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_and_md
    f = engine.value(_last_day(mm), md, method="hier").frame
    total = f["surface"] + f["issuer_effect"] + f["residual_effect"]
    assert np.allclose(total, f["spread"], atol=1e-12)
    assert (f[["var_surface", "var_issuer", "var_residual", "var_noise"]] >= 0).all().all()


@pytest.mark.parametrize("method", METHODS)
def test_duplicated_and_shuffled_trades_give_identical_outputs(mm_and_md, method: str) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_and_md
    raw = mm.raw()
    trades = raw["trades.csv"]
    assert trades is not None
    raw["trades.csv"] = pd.concat([trades, trades.iloc[::3]]).sample(frac=1.0, random_state=1)
    for name in ("bonds.csv", "rating_actions.csv", "riskfree_quotes.csv"):
        df = raw[name]
        assert df is not None
        raw[name] = df.sample(frac=1.0, random_state=2)
    md2 = parse_tables(raw)[0]
    t = _last_day(mm)
    a = engine.value(t, md, method=method).frame
    b = engine.value(t, md2, method=method).frame
    pd.testing.assert_frame_equal(a, b)
    ha = engine.holdout(t, md, method=method)
    hb = engine.holdout(t, md2, method=method)
    pd.testing.assert_frame_equal(ha, hb)


def test_300bp_fat_finger_is_dropped_and_barely_moves_other_bonds() -> None:
    mm = standard_market()
    t = mm.quote_days[-1]
    quiet = next(
        s.isin for s in mm.specs if not any(x.date == t and x.isin == s.isin for x in mm.trades)
    )
    clean_md = mm.market()
    bad = copy.deepcopy(mm)
    base = next(x for x in mm.trades if x.isin == quiet)
    bad.trades.append(Trade("FAT", t, quiet, (base.spread or 0.0) + 0.03, 5e7))
    bad_md = bad.market()
    a = engine.value(t, clean_md, method="hier")
    b = engine.value(t, bad_md, method="hier")
    others = a.frame["isin"] != quiet
    diff = (a.frame.loc[others, "spread"] - b.frame.loc[others, "spread"]).abs().max()
    assert diff * 1e4 < 0.5
    dropped = [(o.date, o.isin) for o in b.diagnostics["outliers_stage_b"]]
    assert (t, quiet) in dropped


def test_market_wide_100bp_move_is_not_dropped() -> None:
    mm = standard_market()
    t = mm.quote_days[-1]
    moved = copy.deepcopy(mm)
    for x in moved.trades:
        if x.date == t and x.spread is not None:
            x.spread += 0.01
    a = engine.value(t, mm.market(), method="hier")
    b = engine.value(t, moved.market(), method="hier")
    assert not [o for o in b.diagnostics["outliers_stage_b"] if o.date == t]
    traded = {x.isin for x in mm.trades if x.date == t}
    sel = b.frame["isin"].isin(traded)
    shift = (b.frame.loc[sel, "spread"] - a.frame.loc[sel, "spread"]).mean() * 1e4
    # The move is kept and passes through upward. In this test market the bond residuals are pure
    # noise, so the noise-aware residual shrinkage attributes most of a one-day deviation to noise
    # and the surface adapts over its half-life: the pass-through is partial, not 100 bp.
    assert shift > 5.0


def test_holdout_never_uses_the_bonds_own_same_day_observation(mm_and_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_and_md
    t = _last_day(mm)
    target = next(x for x in mm.trades if x.date == t)
    nudged = copy.deepcopy(mm)
    for x in nudged.trades:
        if x.date == t and x.isin == target.isin and x.spread is not None:
            x.spread += 0.002  # 20 bp: well inside the outlier thresholds
    for method in METHODS:
        a = engine.holdout(t, md, method=method).set_index("isin")
        b = engine.holdout(t, nudged.market(), method=method).set_index("isin")
        assert b.at[target.isin, "predicted_spread"] == pytest.approx(
            a.at[target.isin, "predicted_spread"], abs=1e-15
        )
        assert b.at[target.isin, "observed_spread"] - a.at[
            target.isin, "observed_spread"
        ] == pytest.approx(0.002, abs=1e-9)


def test_holdout_covers_every_bond_observed_on_the_day_in_five_folds(mm_and_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_and_md
    t = _last_day(mm)
    h = engine.holdout(t, md, method="hier")
    assert set(h["isin"]) == {x.isin for x in mm.trades if x.date == t}
    assert set(h["fold"]) == set(range(5))
    assert h["predicted_spread"].notna().all()
    assert (np.abs(h["error"]) < 0.003).all()


def test_holdout_on_a_day_without_observations_is_empty(mm_and_md) -> None:  # type: ignore[no-untyped-def]
    _, md = mm_and_md
    assert engine.holdout(dt.date(2025, 3, 1), md).empty


def test_unknown_method_raises(mm_and_md) -> None:  # type: ignore[no-untyped-def]
    _, md = mm_and_md
    with pytest.raises(ValueError, match="unknown method"):
        engine.value("2025-04-01", md, method="magic")


def test_bonds_not_alive_are_excluded(mm_and_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_and_md
    early = engine.value("2021-06-01", md, method="hier").frame
    assert early.empty or set(early["isin"]) <= {
        s.isin for s in mm.specs if s.issue <= dt.date(2021, 6, 1)
    }


def test_fit_history_is_reused_across_calls(mm_and_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_and_md
    engine.value(mm.quote_days[20], md, method="hier")
    est = engine.estimator_for(md, engine.EngineConfig())
    before = len(est.history.fits)
    engine.value(mm.quote_days[-1], md, method="matrix")
    engine.value(mm.quote_days[-1], md, method="hier")
    assert len(est.history.fits) >= before
    assert est.history.hits > 0


# --- flags --------------------------------------------------------------------------------------


def _with(mm, **changes):  # type: ignore[no-untyped-def]
    out = copy.deepcopy(mm)
    for k, v in changes.items():
        setattr(out, k, v)
    return out


def test_unseen_sector_and_unseen_rating_are_flagged() -> None:
    mm = standard_market()
    mm.specs.append(Spec("INE9990", "ISS999", sector="Telecom", maturity=dt.date(2029, 6, 15)))
    mm.ratings.append(("ISS999", dt.date(2020, 1, 1), "BBB"))
    f = engine.value(mm.quote_days[-1], mm.market(), method="hier").frame.set_index("isin")
    fl_new = f.at["INE9990", "flags"].split("|")
    assert flags.UNSEEN_SECTOR in fl_new
    assert flags.RATING_EXTRAPOLATED in fl_new
    assert flags.NEVER_TRADED in fl_new
    assert np.isfinite(f.at["INE9990", "spread"])
    a_bond = f[f["rating"] == "A"]["spread"].max()
    assert f.at["INE9990", "spread"] >= a_bond - 0.01  # monotone extension above A


def test_missing_rating_gives_nan_and_no_rating_flag() -> None:
    mm = standard_market()
    mm.specs.append(Spec("INE8880", "ISS888", maturity=dt.date(2029, 6, 15)))
    f = engine.value(mm.quote_days[-1], mm.market(), method="hier").frame.set_index("isin")
    assert np.isnan(f.at["INE8880", "spread"]) and np.isnan(f.at["INE8880", "clean_price"])
    assert flags.NO_RATING in f.at["INE8880", "flags"].split("|")


def test_curve_staleness_flags_propagate() -> None:
    mm = standard_market()
    last = mm.quote_days[-1]
    md = mm.market()
    stale = engine.value(last + dt.timedelta(days=3), md, method="hier").frame  # Monday after
    assert stale["flags"].str.contains(flags.CURVE_STALE).all()
    gone = engine.value(last + dt.timedelta(days=30), md, method="hier").frame
    assert gone["flags"].str.contains(flags.NO_CURVE).all()
    assert gone["spread"].isna().all() or gone["clean_price"].isna().all()


def test_stale_flag_after_the_threshold() -> None:
    mm = standard_market()
    t = mm.quote_days[-1]
    old = mm.quote_days[5]
    mm.trades = [x for x in mm.trades if not (x.isin == "INE0000" and x.date > old)]
    f = engine.value(t, mm.market(), method="hier").frame.set_index("isin")
    assert f.at["INE0000", "staleness_bd"] > 20
    assert flags.STALE in f.at["INE0000", "flags"].split("|")
