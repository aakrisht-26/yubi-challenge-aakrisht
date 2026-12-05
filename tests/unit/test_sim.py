"""Simulator: determinism, validity, exact pricing, events, spread ordering, contamination."""

from __future__ import annotations

import dataclasses
import datetime as dt
import hashlib
import itertools
import json
import math
import time
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ivengine import cli
from ivengine.bondmath import clean_price
from ivengine.data import load_market_data, rating_ordinal
from ivengine.sim import (
    SCENARIOS,
    SimConfig,
    SimResult,
    generate_market,
    run_simulation,
    scenario_config,
)
from ivengine.sim.config import CalendarConfig, IssuerConfig
from ivengine.sim.generate import isin_check_digit
from ivengine.sim.writer import MANIFEST

SMALL = SimConfig(
    calendar=CalendarConfig(horizon_days=60),
    issuers=IssuerConfig(count=30),
    events=dataclasses.replace(SimConfig().events, rate_shock_day=20, credit_stress_day=40),
)


def _files(root: Path) -> dict[str, bytes]:
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


@pytest.fixture(scope="module")
def default_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[SimResult, Path, float]:
    out = tmp_path_factory.mktemp("default")
    start = time.perf_counter()
    result = generate_market(SimConfig(), seed=11)
    elapsed = time.perf_counter() - start
    from ivengine.sim import write_market

    write_market(result, SimConfig(), 11, "baseline", out)
    return result, out, elapsed


# --- determinism --------------------------------------------------------------------------------


def test_same_seed_gives_byte_identical_files(tmp_path: Path) -> None:
    run_simulation(tmp_path / "a", seed=5, config=SMALL)
    run_simulation(tmp_path / "b", seed=5, config=SMALL)
    a, b = _files(tmp_path / "a"), _files(tmp_path / "b")
    assert a.keys() == b.keys()
    assert a == b


def test_different_seed_gives_different_files(tmp_path: Path) -> None:
    run_simulation(tmp_path / "a", seed=5, config=SMALL)
    run_simulation(tmp_path / "b", seed=6, config=SMALL)
    a, b = _files(tmp_path / "a"), _files(tmp_path / "b")
    for name in ("bonds.csv", "trades.csv", "riskfree_quotes.csv", "truth/fair_values.csv"):
        assert a[name] != b[name], name


def test_manifest_records_seed_scenario_config_and_file_hashes(tmp_path: Path) -> None:
    run_simulation(tmp_path, seed=5, scenario="dirty_data", config=SMALL)
    manifest = json.loads((tmp_path / MANIFEST).read_text(encoding="utf-8"))
    assert manifest["seed"] == 5 and manifest["scenario"] == "dirty_data"
    assert manifest["config"]["contamination"]["fat_finger_rate"] == pytest.approx(0.03)
    for rel, digest in manifest["files"].items():
        assert hashlib.sha256((tmp_path / rel).read_bytes()).hexdigest() == digest
    assert set(manifest["files"]) == {
        "bonds.csv",
        "rating_actions.csv",
        "trades.csv",
        "riskfree_quotes.csv",
        "truth/fair_values.csv",
        "truth/curve_params.csv",
        "truth/events.csv",
    }


# --- validity and exact pricing -----------------------------------------------------------------


def test_default_market_passes_validation_and_generates_under_10_seconds(
    default_run: tuple[SimResult, Path, float],
) -> None:
    result, out, elapsed = default_run
    md, report = load_market_data(out)
    assert elapsed < 10.0
    assert 300 <= len(md.bonds) <= 500
    assert md.bonds["issuer_id"].nunique() == 120
    assert len(result.business_days) == 260
    assert report.duplicates_removed["trades.csv"] == int(
        (result.events["event_type"] == "duplicate_record").sum()
    )


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_every_scenario_preset_produces_valid_data(tmp_path: Path, scenario: str) -> None:
    run = run_simulation(tmp_path, seed=3, scenario=scenario, config=SMALL)
    assert len(run.market.trades) > 0


def test_noise_free_clean_trades_equal_bondmath_price_of_true_yield(tmp_path: Path) -> None:
    cfg = dataclasses.replace(
        SMALL,
        trading=dataclasses.replace(SMALL.trading, noise_enabled=False),
        contamination=dataclasses.replace(SMALL.contamination, enabled=False),
    )
    run = run_simulation(tmp_path, seed=9, config=cfg)
    fair = run.result.fair_values.set_index(["date", "isin"])["fair_yield"]
    trades = run.market.trades  # read back from CSV
    assert len(trades) > 50
    worst = 0.0
    for r in trades.itertuples(index=False):
        d = r.trade_date.date()
        y = float(fair.loc[(d, r.isin)])
        expected = clean_price(run.market.bond(r.isin), d, y)
        worst = max(worst, abs(float(r.clean_price) - expected))
    assert worst <= 1e-9


# --- events -------------------------------------------------------------------------------------


def test_rate_shock_day_moves_curve_level_by_configured_amount() -> None:
    on = generate_market(SMALL, seed=4).curve_params
    off_cfg = dataclasses.replace(
        SMALL, events=dataclasses.replace(SMALL.events, rate_shock_enabled=False)
    )
    off = generate_market(off_cfg, seed=4).curve_params
    day = SMALL.events.rate_shock_day
    diff = (on["level"] - off["level"]).to_numpy()
    assert np.all(diff[:day] == 0.0)
    assert diff[day] == pytest.approx(SMALL.events.rate_shock_size, abs=1e-15)
    k = np.arange(len(diff) - day)
    assert np.allclose(diff[day:], SMALL.events.rate_shock_size * SMALL.curve.phi**k, atol=1e-15)


def test_downgrades_are_more_frequent_than_upgrades(
    default_run: tuple[SimResult, Path, float],
) -> None:
    counts = default_run[0].events["event_type"].value_counts()
    assert counts.get("rating_downgrade", 0) > counts.get("rating_upgrade", 0)
    assert counts.get("rate_shock", 0) == 1 and counts.get("credit_stress", 0) == 1


def test_rating_actions_match_rating_events(default_run: tuple[SimResult, Path, float]) -> None:
    result, out, _ = default_run
    md, _ = load_market_data(out)
    ev = result.events[result.events["event_type"].str.startswith("rating_")]
    for r in ev.itertuples(index=False):
        before = md.rating_at(r.issuer_id, r.date - dt.timedelta(days=1))
        after = md.rating_at(r.issuer_id, r.date)
        assert before is not None and after is not None
        assert rating_ordinal(after) - rating_ordinal(before) == int(r.value)


# --- spreads ------------------------------------------------------------------------------------


def test_mean_true_spread_increases_across_rating_buckets(
    default_run: tuple[SimResult, Path, float],
) -> None:
    fv = default_run[0].fair_values
    bucket = {
        "AAA": "AAA",
        "AA+": "AA",
        "AA": "AA",
        "AA-": "AA",
        "A+": "A",
        "A": "A",
        "A-": "A",
        "BBB+": "BBB",
        "BBB": "BBB",
        "BBB-": "BBB",
    }
    b = fv["rating"].map(lambda r: bucket.get(r, "HY"))
    means = fv.groupby(b)["fair_spread"].mean()
    ordered = [means[k] for k in ("AAA", "AA", "A", "BBB", "HY") if k in means.index]
    assert len(ordered) >= 4
    assert all(x < y for x, y in itertools.pairwise(ordered))


# --- contamination ------------------------------------------------------------------------------


@pytest.mark.parametrize("scenario", ["baseline", "dirty_data"])
def test_contamination_rates_are_within_binomial_tolerance(
    default_run: tuple[SimResult, Path, float], scenario: str
) -> None:
    cfg = scenario_config(scenario)
    result = default_run[0] if scenario == "baseline" else generate_market(cfg, seed=11)
    events = result.events["event_type"].value_counts()
    n_dup = int(events.get("duplicate_record", 0))
    n_original = len(result.trades) - n_dup
    n_price = int(events.get("fat_finger_price", 0))
    n_yield = int(events.get("fat_finger_yield", 0))
    c = cfg.contamination
    for observed, p in (
        (n_price + n_yield, c.fat_finger_rate),
        (n_price, c.fat_finger_rate * c.fat_finger_gross_share),
        (n_yield, c.fat_finger_rate * (1 - c.fat_finger_gross_share)),
        (n_dup, c.duplicate_rate),
    ):
        mean = n_original * p
        sd = math.sqrt(n_original * p * (1 - p))
        assert abs(observed - mean) <= 4 * sd + 1, (observed, mean)


def test_fat_finger_prints_have_the_configured_size(tmp_path: Path) -> None:
    from ivengine.bondmath import yield_from_clean_price

    cfg = dataclasses.replace(
        SMALL,
        trading=dataclasses.replace(SMALL.trading, noise_enabled=False),
        contamination=dataclasses.replace(SMALL.contamination, fat_finger_rate=0.05),
    )
    run = run_simulation(tmp_path, seed=8, config=cfg)
    result, market = run.result, run.market
    fair = result.fair_values.set_index(["date", "isin"])
    trades = result.trades.drop_duplicates("trade_id").set_index("trade_id")
    ev = result.events
    gross = ev[ev["event_type"] == "fat_finger_price"]
    subtle = ev[ev["event_type"] == "fat_finger_yield"]
    assert len(gross) >= 5 and len(subtle) >= 5
    for r in gross.itertuples(index=False):
        price = float(trades.at[r.trade_id, "clean_price"])
        fair_price = float(fair.at[(r.date, r.isin), "fair_clean_price"])
        assert price - fair_price == pytest.approx(r.value, abs=1e-9)
        assert 2.0 <= abs(r.value) <= 5.0
    for r in subtle.itertuples(index=False):
        price = float(trades.at[r.trade_id, "clean_price"])
        implied = yield_from_clean_price(market.bond(r.isin), r.date, price)
        fair_y = float(fair.at[(r.date, r.isin), "fair_yield"])
        assert implied - fair_y == pytest.approx(r.value, abs=1e-9)
        assert 0.0040 <= abs(r.value) <= 0.0120


def test_liquidity_drought_reduces_trading(tmp_path: Path) -> None:
    base = generate_market(SMALL, seed=2)
    dry = generate_market(scenario_config("liquidity_drought", SMALL), seed=2)
    assert len(dry.trades) < 0.4 * len(base.trades)


def test_calm_scenario_has_no_shocks_and_no_rating_actions() -> None:
    base = generate_market(SMALL, seed=4)
    calm = generate_market(scenario_config("calm", SMALL), seed=4)
    kinds = set(calm.events["event_type"])
    assert not kinds & {"rate_shock", "credit_stress", "rating_downgrade", "rating_upgrade"}
    assert {"rate_shock", "credit_stress"} <= set(base.events["event_type"])
    start = SMALL.calendar.start_date
    assert (pd.to_datetime(calm.rating_actions["effective_date"]).dt.date < start).all()
    assert (calm.curve_params["rate_shock"] == 0).all()
    # Same random streams: the curve factors differ only from the shock day on.
    shock_day = SMALL.events.rate_shock_day
    pd.testing.assert_frame_equal(
        calm.curve_params.iloc[:shock_day][["level", "slope", "curvature"]],
        base.curve_params.iloc[:shock_day][["level", "slope", "curvature"]],
    )


def test_each_stress_scenario_is_calm_plus_one_effect_and_differs_from_baseline() -> None:
    from ivengine.sim.config import CREDIT_STRESS_MULTIPLE, RATE_SHOCK_SIZE

    seed = 4
    shocks = {"rate_shock", "credit_stress"}
    actions = {"rating_downgrade", "rating_upgrade"}
    runs = {n: generate_market(scenario_config(n, SMALL), seed=seed) for n in SCENARIOS}
    kinds = {n: set(r.events["event_type"]) for n, r in runs.items()}
    assert shocks <= kinds["baseline"]
    for name in ("calm", "liquidity_drought", "dirty_data"):
        assert not kinds[name] & (shocks | actions), name
    ev = runs["rate_shock"].events
    assert kinds["rate_shock"] & (shocks | actions) == {"rate_shock"}
    assert ev.loc[ev["event_type"] == "rate_shock", "value"].tolist() == [RATE_SHOCK_SIZE]
    ev = runs["credit_stress"].events
    assert kinds["credit_stress"] & (shocks | actions) == {"credit_stress"}
    size = ev.loc[ev["event_type"] == "credit_stress", "value"].tolist()
    assert size == [pytest.approx(CREDIT_STRESS_MULTIPLE * SMALL.events.credit_stress_size)]
    assert size[0] > SMALL.events.credit_stress_size
    assert kinds["downgrade_wave"] & (shocks | actions) == {"rating_downgrade"}
    calm_trades = len(runs["calm"].trades)
    assert len(runs["liquidity_drought"].trades) < 0.4 * calm_trades
    fat = {
        n: int(runs[n].events["event_type"].str.startswith("fat_finger").sum())
        for n in ("calm", "dirty_data")
    }
    assert fat["dirty_data"] > 3 * max(fat["calm"], 1)
    base = runs["baseline"]
    for name, r in runs.items():
        if name == "baseline":
            continue
        same = r.events.reset_index(drop=True).equals(base.events.reset_index(drop=True)) and (
            r.trades.reset_index(drop=True).equals(base.trades.reset_index(drop=True))
        )
        assert not same, name


def test_issuer_repricing_moves_one_issuer_per_event_by_its_size_with_no_rating_action() -> None:
    from ivengine.sim.config import REPRICING_SIZES

    days = (10, 20, 30, 40, 45, 50)  # inside SMALL's 60-day horizon
    cfg = scenario_config("issuer_repricing", SMALL)
    cfg = dataclasses.replace(cfg, events=dataclasses.replace(cfg.events, repricing_days=days))
    seed = 4
    rep = generate_market(cfg, seed=seed)
    calm = generate_market(scenario_config("calm", SMALL), seed=seed)
    ev = rep.events[rep.events["event_type"] == "issuer_repricing"]
    assert not set(rep.events["event_type"]) & {"rating_downgrade", "rating_upgrade"}
    assert len(rep.rating_actions) == len(calm.rating_actions)
    assert ev["value"].tolist() == list(REPRICING_SIZES)
    assert ev["issuer_id"].is_unique
    assert (ev["value"] > 0).any() and (ev["value"] < 0).any()
    issuer_of = rep.bonds.set_index("isin")["issuer_id"]
    diff = rep.fair_values.merge(calm.fair_values, on=["date", "isin"], suffixes=("", "_calm"))
    diff["move"] = diff["fair_spread"] - diff["fair_spread_calm"]
    diff["issuer"] = diff["isin"].map(issuer_of)
    moved = diff[diff["move"].abs() > 1e-12]
    assert set(moved["issuer"]) == set(ev["issuer_id"])
    for e in ev.itertuples():
        mine = diff[diff["issuer"] == e.issuer_id]
        assert (mine.loc[mine["date"] < e.date, "move"].abs() < 1e-12).all()
        after = mine.loc[mine["date"] >= e.date, "move"]
        assert after.to_numpy() == pytest.approx(e.value, abs=1e-12)
    assert (rep.bonds.groupby("issuer_id").size()[ev["issuer_id"]] >= 2).all()


# --- misc ---------------------------------------------------------------------------------------


def test_isin_check_digit_matches_a_known_isin() -> None:
    assert isin_check_digit("US037833100") == "5"  # US0378331005
    assert isin_check_digit("INE009A0102") == "1"  # INE009A01021 (Infosys equity)


def test_generated_isins_are_unique_with_valid_check_digits(
    default_run: tuple[SimResult, Path, float],
) -> None:
    isins = default_run[0].bonds["isin"]
    assert isins.is_unique
    assert all(len(i) == 12 and isin_check_digit(i[:11]) == i[11] for i in isins)


def test_cli_simulate_writes_market_and_prints_realism_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    import ivengine.sim as sim

    original = sim.run_simulation
    monkeypatch.setattr(
        sim, "run_simulation", lambda out, seed, scenario: original(out, seed, scenario, SMALL)
    )
    assert cli.main(["simulate", "--out", str(tmp_path), "--seed", "1"]) == 0
    out = capsys.readouterr().out
    assert "Realism summary" in out and "mean true spread by rating" in out
    assert (tmp_path / "trades.csv").is_file() and (tmp_path / MANIFEST).is_file()
    assert cli.main(["simulate", "--out", str(tmp_path), "--scenario", "nope"]) == 2


def test_fair_values_cover_every_live_bond_every_day(
    default_run: tuple[SimResult, Path, float],
) -> None:
    result = default_run[0]
    bonds = result.bonds
    days = pd.Series(result.business_days)
    expected = sum(
        int(((bonds["issue_date"] <= d) & (bonds["maturity_date"] > d)).sum()) for d in days
    )
    assert len(result.fair_values) == expected
