"""Walk-forward backtest: smoke, determinism, jobs invariance, outputs and helpers."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import time
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest

from ivengine import cli
from ivengine.backtest import BacktestConfig, Task, plan_tasks, run_backtest, run_task
from ivengine.backtest import metrics as mx
from ivengine.backtest.runner import TABLE_FILES
from ivengine.backtest.walkforward import rating_bucket

pytestmark = pytest.mark.slow  # integration: runs in the slow-tests CI job

SMALL = BacktestConfig(
    issuers=15,
    horizon_days=80,
    start_day=45,
    methods=("hier", "last_spread"),
    scenarios=("baseline",),
    seeds=(11, 12),
    robustness_scenarios=("baseline",),
    ablations=("full", "no_vol_filter"),
    filter_comparison=(),
    bootstrap_reps=100,
)


@pytest.fixture(scope="module")
def serial_run(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, dict[str, Any], list[dict[str, Any]]]:
    out = tmp_path_factory.mktemp("bt_serial")
    metrics, results = run_backtest(out, SMALL, jobs=1)
    return out, metrics, results


def test_plan_has_no_duplicates_and_variants_run_hier_only() -> None:
    tasks = plan_tasks(SMALL)
    keys = [t.key for t in tasks]
    assert keys == ["baseline/seed11/full", "baseline/seed12/full", "baseline/seed11/no_vol_filter"]
    assert tasks[-1].methods == ("hier",)
    full = plan_tasks(BacktestConfig())
    # 8 scenarios + 8 more robustness seeds + 6 ablations + 4 filter comparisons
    assert len({t.key for t in full}) == len(full) == 26


def test_smoke_backtest_on_a_small_market_runs_under_20_seconds() -> None:
    start = time.perf_counter()
    res = run_task(Task("baseline", 11, "full", SMALL.methods), SMALL)
    elapsed = time.perf_counter() - start
    assert elapsed < 20.0, f"smoke backtest took {elapsed:.1f} s"
    t = res["tables"]
    hc = t["coverage_holdout"]
    assert set(hc["method"]) == {"hier", "last_spread"}
    assert hc["coverage"].between(0, 1).all()
    has = hc[hc["n"] > 0]
    assert (has["wilson_lo"] <= has["coverage"] + 1e-12).all()
    assert (has["coverage"] <= has["wilson_hi"] + 1e-12).all()
    curve = t["calibration_curve"]
    assert len(curve[curve["method"] == "hier"]) == 20  # 0.05 .. 0.95 and 0.99
    assert (np.diff(curve[curve["method"] == "hier"]["holdout_coverage"].to_numpy()) >= 0).all()
    assert set(t["interval_tests"]["level"]) == set(SMALL.report_levels)
    assert set(t["comparisons"]["target"]) == {"holdout", "fair"}
    assert res["headline"]["n_holdout"] > 50
    assert 0 <= res["headline"]["cov90"] <= 1


def test_backtest_is_deterministic(
    serial_run: tuple[Path, dict[str, Any], list[dict[str, Any]]],
) -> None:
    # Rerun one task of the serial run from scratch: every table is identical.
    a = run_task(Task("baseline", 12, "full", SMALL.methods), SMALL)
    b = next(r for r in serial_run[2] if r["key"] == "baseline/seed12/full")
    assert a["headline"] == b["headline"]
    for name in a["tables"]:
        pd.testing.assert_frame_equal(a["tables"][name], b["tables"][name])


def test_jobs_one_and_jobs_four_give_identical_outputs(
    serial_run: tuple[Path, dict[str, Any], list[dict[str, Any]]], tmp_path: Path
) -> None:
    out_serial = serial_run[0]
    run_backtest(tmp_path, SMALL, jobs=4)
    for name in ("metrics.json", *(f"{t}.csv" for t in TABLE_FILES), "scenarios.csv"):
        assert (tmp_path / name).read_bytes() == (out_serial / name).read_bytes(), name


def test_outputs_are_written_atomically_with_timings_kept_apart(
    serial_run: tuple[Path, dict[str, Any], list[dict[str, Any]]],
) -> None:
    out, metrics, _ = serial_run
    assert not list(out.glob(".*.tmp"))
    on_disk = json.loads((out / "metrics.json").read_text(encoding="utf-8"))
    assert set(on_disk["tasks"]) == {t.key for t in plan_tasks(SMALL)}
    assert "seconds" not in json.dumps(on_disk)
    timings = json.loads((out / "timings.json").read_text(encoding="utf-8"))
    assert set(timings["seconds"]) == set(on_disk["tasks"])
    scen = pd.read_csv(out / "scenarios.csv")
    assert list(scen["scenario"]) == ["baseline"]
    assert "cov90_wilson_lo" in scen.columns and "kupiec_p90" in scen.columns
    seeds = pd.read_csv(out / "seeds_summary.csv")
    assert set(seeds["scenario"]) == {"baseline"} and (seeds["seeds"] <= 2).all()
    # Headline metrics exist on both seeds; a thin staleness group may be absent on one.
    by_metric = seeds.set_index("metric")["seeds"]
    assert by_metric["cov90"] == 2 and by_metric["mae_holdout_bp"] == 2
    abl = pd.read_csv(out / "ablations.csv")
    assert list(abl["variant"]) == ["full", "no_vol_filter"]
    assert metrics["summary"]["scenarios"][0]["scenario"] == "baseline"


def test_rating_buckets() -> None:
    assert [rating_bucket(r) for r in ("AAA", "AA+", "AA-", "A", "BBB-", "BB+", "D", None)] == [
        "AAA",
        "AA",
        "AA",
        "A",
        "BBB",
        "BB and below",
        "BB and below",
        "unrated",
    ]


def test_event_windows_are_indexed_by_business_day_offset() -> None:
    days = [dt.date(2025, 1, 1) + dt.timedelta(days=i) for i in range(30)]
    series = pd.DataFrame({"method": "hier", "asof": days, "roll_cov_90": np.linspace(0, 1, 30)})
    events = pd.DataFrame(
        {"date": [days[10], days[20]], "event_type": ["rate_shock", "rating_downgrade"]}
    )
    w = mx.event_windows(series, events, days, (-2, 3))
    assert list(w["offset"]) == [-2, -1, 0, 1, 2, 3]
    assert (w["event_type"] == "rate_shock").all()
    assert w.loc[w["offset"] == 0, "asof"].iloc[0] == days[10]


def test_cli_backtest_rejects_unknown_scenarios_and_seed_counts(
    capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    assert cli.main(["backtest", "--out", str(tmp_path), "--scenarios", "nope"]) == 2
    assert "unknown scenario" in capsys.readouterr().err
    assert cli.main(["backtest", "--out", str(tmp_path), "--seeds", "9"]) == 2


def test_cli_backtest_runs_and_prints_the_scenario_table(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    import ivengine.backtest as bt

    seen: dict[str, Any] = {}
    original = bt.run_backtest

    def small(out: Path, cfg: BacktestConfig, jobs: int, progress: Any) -> Any:
        seen["cfg"] = cfg
        tiny = dataclasses.replace(
            SMALL,
            ablations=(),
            seeds=(11,),
            methods=("hier",),
            issuers=12,
            horizon_days=60,
            start_day=40,
        )
        return original(out, tiny, jobs, progress)

    monkeypatch.setattr(bt, "run_backtest", small)
    assert cli.main(["backtest", "--out", str(tmp_path), "--quick", "--jobs", "1"]) == 0
    out = capsys.readouterr().out
    assert "baseline" in out and "cov90" in out
    assert seen["cfg"].scenarios == ("baseline", "credit_stress")
    assert (tmp_path / "metrics.json").is_file()
