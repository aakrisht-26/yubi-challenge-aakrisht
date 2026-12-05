"""Generalization study: variants change what they claim, the study runs end to end on small
markets, and the engine configuration is never changed by it."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pandas as pd
import pytest

from ivengine import cli
from ivengine.backtest import BacktestConfig
from ivengine.backtest.generalization import (
    UNSEEN_SECTORS,
    VARIANT_NAMES,
    GenConfig,
    run_study,
    variant,
)
from ivengine.config import EngineConfig
from ivengine.sim import SimConfig
from ivengine.sim.config import SECTORS


def test_every_variant_changes_only_what_it_names() -> None:
    base = SimConfig()
    assert variant("reference").sim(base) == base
    x2 = variant("spread_x2").sim(base)
    assert x2.spreads.base_aaa == 2 * base.spreads.base_aaa
    assert x2.trading == base.trading and x2.curve == base.curve
    assert variant("noise_x3").sim(base).trading.yield_noise == 3 * base.trading.yield_noise
    assert variant("intensity_x0.3").sim(base).trading.intensity_multiplier == 0.3
    assert variant("curve_inverted").sim(base).curve.slope_mean > 0 > base.curve.slope_mean
    assert variant("curve_level_10pct").sim(base).curve.level_mean == 0.10
    semi = variant("semiannual_30360").sim(base).bonds
    assert semi.freq_weights[1] == 0.75
    assert variant("universe_4000").sim(base).issuers.count > 1000
    rep = variant("issuer_repricing").sim(base).events
    assert rep.repricing_days and len(rep.repricing_days) == len(rep.repricing_sizes)
    assert rep.downgrade_intensity == rep.upgrade_intensity == 0.0
    assert set(UNSEEN_SECTORS) == set(SECTORS)
    assert not set(UNSEEN_SECTORS.values()) & set(SECTORS)
    with pytest.raises(ValueError, match="unknown variant"):
        variant("nope")


def test_study_uses_the_default_engine_config() -> None:
    cfg = GenConfig()
    levels = cfg.backtest.engine_config().uncertainty.levels
    default = dataclasses.replace(
        EngineConfig(),
        uncertainty=dataclasses.replace(EngineConfig().uncertainty, levels=levels),
    )
    assert cfg.backtest.engine_config() == default
    assert set(cfg.seeds).isdisjoint(BacktestConfig().seeds)


@pytest.mark.slow
def test_small_study_runs_end_to_end(tmp_path: Path) -> None:
    cfg = GenConfig(
        variants=(
            "reference",
            "unseen_sectors_low_ratings",
            "short_history",
            "short_history_control",
            "issuer_repricing",
        ),
        seeds=(31001,),
        backtest=dataclasses.replace(BacktestConfig(), start_day=60, bootstrap_reps=100),
        issuers=12,
        horizon_days=100,
    )
    frames = run_study(tmp_path, cfg, jobs=1)
    s = frames["summary"].set_index("variant")
    assert list(s.index) == list(cfg.variants)
    assert (s["holdouts_hier"] > 0).all()
    assert s["cov90"].between(0, 1).all()
    assert (
        s.loc["short_history", "live_valuations_hier"]
        == s.loc["short_history_control", "live_valuations_hier"]
    )
    assert (
        s.loc["unseen_sectors_low_ratings", "initial_rating_ordinal_mean"]
        > s.loc["reference", "initial_rating_ordinal_mean"]
    )
    v = frames["variants"].set_index("variant")
    assert set(v.loc["unseen_sectors_low_ratings", "sectors"].split(";")) <= set(
        UNSEEN_SECTORS.values()
    )
    for name in ("summary", "seeds", "calib_sources", "flags", "variants"):
        assert (tmp_path / f"{name}.csv").is_file()
    study = json.loads((tmp_path / "study.json").read_text(encoding="utf-8"))
    assert study["variants"] == list(cfg.variants)
    seeds = pd.read_csv(tmp_path / "seeds.csv")
    assert len(seeds) == len(cfg.variants)
    # The 100-day market holds the repricings of days 60 and 90; each is followed at every
    # offset that fits in the market.
    ev = pd.read_csv(tmp_path / "repricing_events.csv")
    assert set(ev["event_date"]) and set(ev["offset"]) <= {0, 2, 5, 10, 20, 40}
    assert (ev["bonds"] > 0).all() and ev["fair_mae_bp"].notna().all()


def test_cli_generalize_rejects_an_unknown_variant(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["generalize", "--variants", "reference,bogus"]) == 2
    err = capsys.readouterr().err
    assert "bogus" in err and VARIANT_NAMES[1] in err
