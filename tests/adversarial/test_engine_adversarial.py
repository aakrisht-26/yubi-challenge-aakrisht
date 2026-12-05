"""Degenerate and hostile inputs: no crash, NaN plus a flag where nothing defensible exists."""

from __future__ import annotations

import copy
import datetime as dt

import numpy as np

from ivengine import engine, flags
from minimarket import Spec, Trade, standard_market


def test_no_trades_at_all_gives_nan_and_no_market_data_for_every_method() -> None:
    mm = standard_market(n_issuers=6, n_days=10)
    mm.trades = []
    md = mm.market()
    t = mm.quote_days[-1]
    for method in engine.METHODS:
        f = engine.value(t, md, method=method).frame
        assert len(f) == len(mm.specs)
        assert f["spread"].isna().all()
        assert f["clean_price"].isna().all()
        assert f["flags"].str.contains(flags.NO_MARKET_DATA).all()
        assert engine.holdout(t, md, method=method).empty


def test_no_trades_inside_the_lookback_window_gives_no_market_data() -> None:
    mm = standard_market(n_issuers=6, n_days=100)
    cutoff = mm.quote_days[10]
    mm.trades = [x for x in mm.trades if x.date <= cutoff]
    f = engine.value(mm.quote_days[-1], mm.market(), method="hier").frame
    assert f["spread"].isna().all()
    assert f["flags"].str.contains(flags.NO_MARKET_DATA).all()


def test_single_rating_market_values_every_bond() -> None:
    mm = standard_market(ratings=("AA",))
    f = engine.value(mm.quote_days[-1], mm.market(), method="hier").frame
    assert f["spread"].notna().all()
    assert not f["flags"].str.contains(flags.RATING_EXTRAPOLATED).any()


def test_single_bond_universe() -> None:
    mm = standard_market(n_issuers=1)
    mm.specs = mm.specs[:1]
    mm.trades = [x for x in mm.trades if x.isin == mm.specs[0].isin]
    md = mm.market()
    t = mm.quote_days[-1]
    for method in engine.METHODS:
        f = engine.value(t, md, method=method).frame
        assert len(f) == 1 and np.isfinite(f["spread"].iloc[0])
    h = engine.holdout(t, md, method="hier")
    if not h.empty:
        # Holding out the only bond's same-day print still leaves its earlier days in the window.
        assert np.isfinite(h["predicted_spread"]).all()


def test_defaulted_issuer_is_flagged_and_still_valued_monotonically() -> None:
    # The issuer keeps trading at its old level on both bonds after the D rating, so its prints
    # corroborate each other and enter the fit; the surface must stay monotone in rating at the
    # bond's own sector, seniority and tenor.
    mm = standard_market()
    mm.ratings.append(("ISS000", mm.quote_days[-5], "D"))
    md = mm.market()
    t = mm.quote_days[-1]
    f = engine.value(t, md, method="hier").frame
    d_rows = f[f["issuer_id"] == "ISS000"]
    assert d_rows["flags"].str.contains(flags.DEFAULTED).all()
    assert np.isfinite(d_rows["spread"]).all()
    est = engine.estimator_for(md, engine.EngineConfig())
    surface = est.fit_at(t.toordinal()).surface
    assert surface is not None
    ords = np.arange(1, engine.D_ORDINAL + 1, dtype=np.int64)
    for isin, lt in zip(d_rows["isin"], np.log1p(d_rows["tenor_years"]), strict=True):
        b = est.bond_index[isin]
        sec = np.full(ords.size, est.bond_sector[b])
        sen = np.full(ords.size, est.bond_seniority[b])
        curve = surface.value(ords, sec, sen, np.full(ords.size, lt))
        assert np.all(np.diff(curve) >= -1e-12)
        assert float(d_rows.loc[d_rows["isin"] == isin, "surface"].iloc[0]) == curve[-1]


def test_extreme_prices_do_not_crash_and_are_contained() -> None:
    mm = standard_market()
    t = mm.quote_days[-1]
    bad = copy.deepcopy(mm)
    bad.trades += [
        Trade("X1", t, mm.specs[0].isin, None, 5e7, price=1e-6),
        Trade("X2", t, mm.specs[1].isin, None, 5e7, price=1e6),
        Trade("X3", t, mm.specs[2].isin, 0.5, 5e7),
    ]
    f = engine.value(t, bad.market(), method="hier").frame
    assert f["spread"].notna().all()
    assert (f["spread"].abs() < 0.2).all()


def test_bond_issued_after_asof_is_not_valued() -> None:
    mm = standard_market()
    mm.specs.append(
        Spec("INE7770", "ISS000", issue=dt.date(2026, 1, 1), maturity=dt.date(2031, 1, 1))
    )
    f = engine.value(mm.quote_days[-1], mm.market(), method="hier").frame
    assert "INE7770" not in set(f["isin"])
