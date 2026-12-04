"""The demo end to end on a tiny market: every stage, every output and every report section."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any

import pytest

from ivengine.report.demo import DemoConfig, format_summary, run_demo
from ivengine.report.html import SECTION_TITLES
from ivengine.report.schema import DEMO_SUMMARY_EXTRA, SUMMARY_JSON, VALUATIONS_JSON, check

pytestmark = pytest.mark.slow  # integration: runs in the slow-tests CI job

TINY = DemoConfig(issuers=15, horizon_days=200, start_day=100, bootstrap_reps=100)


@pytest.fixture(scope="module")
def demo_run(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, Any], float]:
    out = tmp_path_factory.mktemp("demo")
    t0 = time.perf_counter()
    summary = run_demo(out, TINY)
    return out, summary, time.perf_counter() - t0


def test_demo_smoke_on_a_tiny_market(demo_run: tuple[Path, dict[str, Any], float]) -> None:
    out, summary, seconds = demo_run
    assert seconds < 60, seconds
    stages = list(summary["timings_seconds"])
    for name in (
        "simulate",
        "validate",
        "backtest",
        "stress (credit_stress, parallel)",
        "value",
        "fan charts",
        "check-quote",
        "report",
        "total",
    ):
        assert name in stages, name
    for f in (
        "valuations.csv",
        "valuations.json",
        "data_quality.json",
        "summary.json",
        "report.html",
        "backtest/calibration_curve.csv",
        "backtest/credit_stress/event_windows.csv",
        "data/bonds.csv",
    ):
        assert (out / f).is_file(), f
    assert check(summary, {**SUMMARY_JSON, **DEMO_SUMMARY_EXTRA}) == []
    on_disk = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert on_disk["quote_check"]["verdict"] in {"consistent", "suspicious", "unavailable"}
    vals = json.loads((out / "valuations.json").read_text(encoding="utf-8"))
    assert check(vals, VALUATIONS_JSON) == []
    text = format_summary(summary)
    assert "hold-out MAE" in text and "coverage" in text and "timings" in text


def test_demo_report_has_every_section_and_no_external_reference(
    demo_run: tuple[Path, dict[str, Any], float],
) -> None:
    page = (demo_run[0] / "report.html").read_text(encoding="utf-8")
    assert "http://" not in page and "https://" not in page
    assert "<link" not in page and " src=" not in page and "url(" not in page
    meta = re.search(r'<script type="application/json" id="report-meta">(.*?)</script>', page)
    assert meta is not None
    assert json.loads(meta.group(1))["sections"] == list(SECTION_TITLES)
    for title in SECTION_TITLES.values():
        assert title in page
    assert page.count("<svg") >= 7  # 3 fan charts, 2 calibration, coverage, error, events
