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


@pytest.mark.slow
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


def test_issuer_switch_off_zeroes_issuer_effects_and_their_variance(mm_md) -> None:  # type: ignore[no-untyped-def]
    import dataclasses

    mm, md = mm_md
    # Level index off: the index uses the previous surface + issuer fit, so with it on the
    # surface legitimately depends on the issuer switch.
    cfg = EngineConfig()
    cfg = dataclasses.replace(cfg, level_index=dataclasses.replace(cfg.level_index, enabled=False))
    off = dataclasses.replace(cfg, issuer=dataclasses.replace(cfg.issuer, enabled=False))
    t = mm.quote_days[80]
    v_on = engine.value(t, md, cfg).frame
    v_off = engine.value(t, md, off).frame
    assert (v_on["issuer_effect"].abs() > 0).any()
    assert (v_off["issuer_effect"] == 0).all() and (v_off["var_issuer"] == 0).all()
    np.testing.assert_allclose(  # the surface does not depend on the issuer switch
        v_off["surface"].to_numpy(), v_on["surface"].to_numpy(), equal_nan=True
    )


def test_residual_switch_off_drops_the_residual_and_uses_its_unconditional_variance(mm_md) -> None:  # type: ignore[no-untyped-def]
    import dataclasses

    mm, md = mm_md
    cfg = EngineConfig()
    off = dataclasses.replace(cfg, residual=dataclasses.replace(cfg.residual, enabled=False))
    t = mm.quote_days[80]
    v = engine.value(t, md, off)
    f = v.frame
    assert (f["residual_effect"] == 0).all()
    rated = f["spread"].notna()
    np.testing.assert_allclose(
        f.loc[rated, "spread"], (f["surface"] + f["issuer_effect"])[rated], rtol=0, atol=1e-12
    )
    np.testing.assert_allclose(f["var_residual"], v.diagnostics["sigma2_e"], rtol=1e-12)


def test_value_reports_the_stress_factor_and_widths_scale_with_it(mm_md) -> None:  # type: ignore[no-untyped-def]
    import dataclasses

    mm, md = mm_md
    t = mm.quote_days[80]
    on = engine.value(t, md, EngineConfig()).frame
    cfg_off = EngineConfig()
    cfg_off = dataclasses.replace(
        cfg_off, uncertainty=dataclasses.replace(cfg_off.uncertainty, vol_filter=False)
    )
    off = engine.value(t, md, cfg_off).frame
    m = float(on["stress_factor"].iloc[0])
    assert (on["stress_factor"] == m).all() and m > 0
    assert (off["stress_factor"] == 1.0).all()
    ok = on["spread_hi_90"].notna().to_numpy()
    half = ((on["spread_hi_90"] - on["spread_lo_90"]) / 2).to_numpy()[ok]
    est = engine.estimator_for(md, EngineConfig())
    cal = engine._calibrator(est, "hier").calibration_at(day_key(t))
    assert cal.scale == m
    j = cal.levels.index(0.9)
    q = np.array([cal.groups[str(g)].quantiles[j] for g in on["calib_group"]])
    expected = (q * on["sigma_hat"].to_numpy() * m)[ok]
    np.testing.assert_allclose(half, expected, rtol=0, atol=1e-12)
