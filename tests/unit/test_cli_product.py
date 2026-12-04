"""CLI end to end on the hand-written fixture: validate, value, check-quote, degenerate inputs."""

from __future__ import annotations

import json
import os
import re
import shutil
import stat
from collections.abc import Iterator
from pathlib import Path

import pandas as pd
import pytest

from ivengine import cli
from ivengine.report.outputs import valuation_columns
from ivengine.report.schema import DATA_QUALITY_JSON, SUMMARY_JSON, VALUATIONS_JSON, check

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "tiny_market"
DOCS = Path(__file__).resolve().parents[2] / "docs" / "outputs.md"
OUTPUT_FILES = (
    "valuations.csv",
    "valuations.json",
    "data_quality.json",
    "summary.json",
    "report.html",
)
DEFAULT_LEVELS = (0.5, 0.8, 0.9, 0.95, 0.99)


def _copy(tmp: Path) -> Path:
    dst = tmp / "data"
    shutil.copytree(FIXTURE, dst)
    return dst


@pytest.fixture
def readonly_data(tmp_path: Path) -> Iterator[Path]:
    """A copy of the fixture with read-only files and directory."""
    d = _copy(tmp_path)
    for f in d.iterdir():
        f.chmod(stat.S_IREAD)
    d.chmod(stat.S_IREAD | stat.S_IEXEC)
    yield d
    d.chmod(stat.S_IRWXU)
    for f in d.iterdir():
        f.chmod(stat.S_IREAD | stat.S_IWRITE)


def _sections(html_text: str) -> list[str]:
    m = re.search(r'<script type="application/json" id="report-meta">(.*?)</script>', html_text)
    assert m, "report-meta block missing"
    return list(json.loads(m.group(1))["sections"])


def test_validate_prints_the_report_and_writes_data_quality(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main(["validate", "--data", str(FIXTURE), "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "OK" in out and "quarantined rows: 1" in out and "exact duplicates removed: 1" in out
    dq = json.loads((tmp_path / "data_quality.json").read_text(encoding="utf-8"))
    assert check(dq, DATA_QUALITY_JSON) == []
    assert dq["quarantined_count"] == 1


def test_validate_exits_3_on_structural_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    d = _copy(tmp_path)
    bonds = (d / "bonds.csv").read_text(encoding="utf-8").replace("2032-03-15", "2032-13-45")
    (d / "bonds.csv").write_text(bonds, encoding="utf-8")
    assert cli.main(["validate", "--data", str(d)]) == 3
    err = capsys.readouterr().err
    first = err.splitlines()[0]
    assert first.startswith("ivengine validate: input data failed validation")
    assert "bonds.csv, row 2, column maturity_date" in err


def test_value_on_a_read_only_input_writes_every_documented_file(
    readonly_data: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    code = cli.main(
        ["value", "--data", str(readonly_data), "--asof", "2025-02-18", "--out", str(out)]
    )
    assert code == 0, capsys.readouterr().err
    for name in OUTPUT_FILES:
        assert (out / name).is_file(), name
    assert not list(out.glob(".*.tmp"))
    table = pd.read_csv(out / "valuations.csv")
    assert list(table.columns) == valuation_columns(DEFAULT_LEVELS)
    assert len(table) == 3
    for name, schema in (
        ("valuations.json", VALUATIONS_JSON),
        ("summary.json", SUMMARY_JSON),
        ("data_quality.json", DATA_QUALITY_JSON),
    ):
        obj = json.loads((out / name).read_text(encoding="utf-8"))
        assert check(obj, schema) == [], name
    summary = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    assert summary["data_sha256"]["all"] and summary["valuation"]["bonds_live"] == 3


def test_value_report_is_offline_and_omits_backtest_sections(tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert (
        cli.main(["value", "--data", str(FIXTURE), "--asof", "2025-02-18", "--out", str(out)]) == 0
    )
    page = (out / "report.html").read_text(encoding="utf-8")
    assert "http://" not in page and "https://" not in page
    assert "<link" not in page and "src=" not in page
    sections = _sections(page)
    assert sections[:2] == ["summary", "valuations"] and "data_quality" in sections
    for absent in ("calibration", "coverage_groups", "error_groups", "events", "quote"):
        assert absent not in sections
    assert 'id="vt"' in page  # the sortable valuation table


def test_value_levels_are_parsed_and_the_grade_level_is_added(tmp_path: Path) -> None:
    out = tmp_path / "out"
    assert (
        cli.main(
            [
                "value",
                "--data",
                str(FIXTURE),
                "--asof",
                "2025-02-18",
                "--levels",
                "50,99",
                "--out",
                str(out),
            ]
        )
        == 0
    )
    table = pd.read_csv(out / "valuations.csv")
    assert list(table.columns) == valuation_columns((0.5, 0.9, 0.99))


@pytest.mark.parametrize(
    ("argv", "code"),
    [
        (["value", "--asof", "2025-13-01"], 2),
        (["value", "--asof", "2025-02-18", "--method", "nope"], 2),
        (["value", "--asof", "2025-02-18", "--levels", "1.5,abc"], 2),
        (["check-quote", "--asof", "2025-02-18", "--isin", "NOPE", "--price", "100"], 2),
    ],
)
def test_bad_arguments_exit_2_with_one_line_error(
    argv: list[str], code: int, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        cli.main(
            [
                *argv[:1],
                "--data",
                str(FIXTURE),
                *argv[1:],
                *(["--out", str(tmp_path)] if argv[0] == "value" else []),
            ]
        )
        == code
    )
    err = capsys.readouterr().err.splitlines()
    assert err[0].startswith(f"ivengine {argv[0]}: error: ")


def test_missing_data_directory_is_a_usage_error(tmp_path: Path) -> None:
    assert cli.main(["validate", "--data", str(tmp_path / "nope")]) == 2


def test_check_quote_prints_p_value_verdict_and_range(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = cli.main(
        [
            "check-quote",
            "--data",
            str(FIXTURE),
            "--asof",
            "2025-02-18",
            "--isin",
            "INE001A07011",
            "--price",
            "101.10",
        ]
    )
    assert code == 0
    out = capsys.readouterr().out
    assert "p-value" in out and "verdict:" in out and "90% range" in out
    # Two calibration scores cannot certify anything: the verdict says so.
    assert "verdict: unavailable" in out


def _value_ok(data: Path, asof: str, out: Path) -> pd.DataFrame:
    assert cli.main(["value", "--data", str(data), "--asof", asof, "--out", str(out)]) == 0
    return pd.read_csv(out / "valuations.csv", keep_default_na=True)


def test_value_with_no_trades_at_all_flags_every_bond(tmp_path: Path) -> None:
    d = _copy(tmp_path)
    header = (d / "trades.csv").read_text(encoding="utf-8").splitlines()[0]
    (d / "trades.csv").write_text(header + "\n", encoding="utf-8")
    t = _value_ok(d, "2025-02-18", tmp_path / "out")
    assert t["spread"].isna().all()
    assert t["flags"].str.contains("NO_MARKET_DATA").all()
    assert (t["grade"] == "D").all()


def test_value_before_any_trade_and_before_the_curve(tmp_path: Path) -> None:
    t = _value_ok(FIXTURE, "2024-12-31", tmp_path / "out")
    assert t["spread"].isna().all()
    assert t["flags"].str.contains("NO_CURVE").all()


def test_value_on_a_weekend_uses_the_latest_data(tmp_path: Path) -> None:
    sat = _value_ok(FIXTURE, "2025-02-22", tmp_path / "sat")  # a Saturday
    assert len(sat) == 3 and sat["asof"].eq("2025-02-22").all()
    assert sat["flags"].str.contains("CURVE_STALE").all()


def test_every_valuation_column_is_documented() -> None:
    doc = DOCS.read_text(encoding="utf-8")
    for col in valuation_columns(DEFAULT_LEVELS):
        generic = re.sub(r"_(50|80|90|95|99)$", "_<L>", col)
        assert f"`{generic}`" in doc, col
    for key in [*SUMMARY_JSON, *VALUATIONS_JSON, *DATA_QUALITY_JSON]:
        assert f"`{key}`" in doc, key


def test_runtime_errors_exit_4(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    import ivengine.report.run as run

    def boom(*_a: object, **_k: object) -> None:
        raise RuntimeError("simulated failure")

    monkeypatch.setattr(run, "run_value", boom)
    monkeypatch.delenv("IVE_DEBUG", raising=False)
    code = cli.main(
        ["value", "--data", str(FIXTURE), "--asof", "2025-02-18", "--out", str(tmp_path)]
    )
    assert code == 4
    err = capsys.readouterr().err
    assert err.splitlines()[0] == "ivengine value: runtime error: RuntimeError: simulated failure"
    assert os.environ.get("IVE_DEBUG") is None
