"""Engine-level conformal intervals, grades, flags, check_quote and point-in-time calibration."""

from __future__ import annotations

import copy
import itertools

import numpy as np
import pytest

from ivengine import engine, flags
from ivengine.config import EngineConfig
from ivengine.models.estimator import day_key
from ivengine.uncertainty.conformal import conformal_index
from ivengine.uncertainty.intervals import level_tag
from minimarket import standard_market

LEVELS = [level_tag(lv) for lv in EngineConfig().uncertainty.levels]


@pytest.fixture(scope="module")
def mm_md():  # type: ignore[no-untyped-def]
    mm = standard_market(n_issuers=15, n_days=90, seed=2)
    return mm, mm.market()


def test_intervals_are_nested_for_every_bond_and_pair_of_levels(mm_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_md
    for t in mm.quote_days[60::5]:
        for method in engine.METHODS:
            f = engine.value(t, md, method=method).frame
            for a, b in itertools.combinations(LEVELS, 2):  # a < b
                ok = f[f"spread_lo_{a}"].notna() & f[f"spread_lo_{b}"].notna()
                assert (f.loc[ok, f"spread_lo_{b}"] <= f.loc[ok, f"spread_lo_{a}"] + 1e-15).all()
                assert (f.loc[ok, f"spread_hi_{b}"] >= f.loc[ok, f"spread_hi_{a}"] - 1e-15).all()
                assert (f.loc[ok, f"price_lo_{b}"] <= f.loc[ok, f"price_lo_{a}"] + 1e-9).all()
                assert (f.loc[ok, f"price_hi_{b}"] >= f.loc[ok, f"price_hi_{a}"] - 1e-9).all()


def test_point_estimates_lie_inside_their_intervals(mm_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_md
    f = engine.value(mm.quote_days[-1], md).frame
    for tag in LEVELS:
        ok = f[f"spread_lo_{tag}"].notna()
        assert ok.any()
        sub = f[ok]
        assert (sub[f"spread_lo_{tag}"] <= sub["spread"]).all()
        assert (sub["spread"] <= sub[f"spread_hi_{tag}"]).all()
        assert (sub[f"yield_lo_{tag}"] <= sub["yield"]).all()
        assert (sub["yield"] <= sub[f"yield_hi_{tag}"]).all()
        assert (sub[f"price_lo_{tag}"] <= sub["clean_price"] + 1e-9).all()
        assert (sub["clean_price"] <= sub[f"price_hi_{tag}"] + 1e-9).all()


def test_sigma_hat_is_the_root_sum_of_the_variance_components(mm_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_md
    f = engine.value(mm.quote_days[-1], md).frame
    total = f["var_surface"] + f["var_issuer"] + f["var_residual"] + f["var_noise"]
    assert np.allclose(f["sigma_hat"] ** 2, total, rtol=1e-12)
    never = f["staleness_bd"].isna()
    if never.any():
        assert (f.loc[never, "var_residual"] >= f.loc[~never, "var_residual"].max() - 1e-18).all()


def test_early_days_have_no_finite_fake_bounds() -> None:
    mm = standard_market(n_issuers=6, n_days=12, seed=5)
    md = mm.market()
    first = engine.value(mm.quote_days[0], md).frame  # no earlier hold-outs at all
    assert first["flags"].str.contains(flags.INSUFFICIENT_CALIBRATION).all()
    for tag in LEVELS:
        assert first[f"spread_lo_{tag}"].isna().all() and first[f"price_lo_{tag}"].isna().all()
    assert (first["grade"] == "D").all()
    # A few days in: a level has finite bounds exactly when k = ceil((n + 1)(1 - alpha)) <= n.
    for t in mm.quote_days[1:4]:
        f = engine.value(t, md).frame
        cfg = EngineConfig().uncertainty
        for level in cfg.levels:
            tag = level_tag(level)
            rows = zip(f["calib_n"], f[f"alpha_eff_{tag}"], f[f"spread_lo_{tag}"], strict=True)
            for n, alpha, lo in rows:
                assert np.isfinite(lo) == (conformal_index(int(n), alpha) <= n)


def test_grades_follow_the_90pct_yield_half_width(mm_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_md
    f = engine.value(mm.quote_days[-1], md).frame
    t = EngineConfig().uncertainty.grade_thresholds_bp
    hw = f["yield_half_width_bp"]
    expected = np.where(hw <= t[0], "A", np.where(hw <= t[1], "B", np.where(hw <= t[2], "C", "D")))
    expected = np.where(hw.isna(), "D", expected)
    assert (f["grade"].to_numpy() == expected).all()


def test_changing_day_t_data_leaves_the_calibration_at_t_unchanged(mm_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_md
    t = mm.quote_days[-1]
    changed = copy.deepcopy(mm)
    for x in changed.trades:
        if x.date == t and x.spread is not None:
            x.spread += 0.004
    md2 = changed.market()
    for market in (md, md2):
        engine.value(t, market)
    cfg = EngineConfig()
    a = engine._calibrator(engine.estimator_for(md, cfg), "hier").calibration_at(day_key(t))
    b = engine._calibrator(engine.estimator_for(md2, cfg), "hier").calibration_at(day_key(t))
    for g in a.groups:
        assert np.array_equal(a.groups[g].quantiles, b.groups[g].quantiles)
        assert np.array_equal(a.groups[g].alphas, b.groups[g].alphas)
    ha, hb = engine.holdout(t, md), engine.holdout(t, md2)
    wa = (ha["spread_hi_90"] - ha["spread_lo_90"]) / ha["sigma_hat"]
    wb = (hb["spread_hi_90"] - hb["spread_lo_90"]) / hb["sigma_hat"]
    assert np.allclose(wa, wb, equal_nan=True)


def test_check_quote_gives_the_point_price_the_maximum_pvalue(mm_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_md
    t = mm.quote_days[-1]
    row = engine.value(t, md).frame.iloc[0]
    at_point = engine.check_quote(row["isin"], row["clean_price"], t, md)
    assert at_point.p_value == 1.0 and at_point.verdict == "consistent"
    assert at_point.score == pytest.approx(0.0, abs=1e-9)
    far = engine.check_quote(row["isin"], row["clean_price"] - 15.0, t, md)
    assert far.p_value <= EngineConfig().uncertainty.check_alpha and far.verdict == "suspicious"
    with pytest.raises(KeyError):
        engine.check_quote("NOPE", 100.0, t, md)


def test_holdout_rows_carry_scores_and_calibrated_intervals(mm_md) -> None:  # type: ignore[no-untyped-def]
    mm, md = mm_md
    h = engine.holdout(mm.quote_days[-1], md)
    assert np.allclose(h["score"], (h["error"].abs() / h["sigma_hat"]))
    assert {"spread_lo_90", "spread_hi_90", "calib_group", "calib_n", "alpha_eff_90"} <= set(
        h.columns
    )
    covered = (h["observed_spread"] >= h["spread_lo_99"]) & (
        h["observed_spread"] <= h["spread_hi_99"]
    )
    assert covered.mean() > 0.8
