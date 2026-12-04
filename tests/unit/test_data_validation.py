"""Structural validation rules (fatal) and trade quarantine rules (non-fatal)."""

from __future__ import annotations

from pathlib import Path

import pytest

from datafix import FIXTURE, append_row, copy_fixture, read_lines, replace_cell, write_lines
from ivengine.data import DataValidationError, load_market_data
from ivengine.data.errors import MAX_PRINTED_ISSUES


@pytest.fixture
def market_dir(tmp_path: Path) -> Path:
    return copy_fixture(tmp_path)


def _issues(root: Path) -> list[tuple[str, int | None, str | None, str]]:
    with pytest.raises(DataValidationError) as exc:
        load_market_data(root)
    return [(i.file, i.row, i.column, i.reason) for i in exc.value.issues]


def test_fixture_loads_cleanly() -> None:
    md, report = load_market_data(FIXTURE)
    assert len(md.bonds) == 3 and len(md.trades) == 5
    assert report.quarantined_count == 1
    assert report.duplicates_removed["trades.csv"] == 1


# --- structural rules ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["bonds.csv", "rating_actions.csv", "trades.csv", "riskfree_quotes.csv"]
)
def test_missing_file_is_a_structural_error(market_dir: Path, name: str) -> None:
    (market_dir / name).unlink()
    assert (name, None, None, "file not found") in _issues(market_dir)


def test_missing_required_column_is_reported_with_file_row_and_column(market_dir: Path) -> None:
    lines = read_lines(market_dir, "bonds.csv")
    lines = [",".join(c for j, c in enumerate(row.split(",")) if j != 4) for row in lines]
    write_lines(market_dir, "bonds.csv", lines)
    with pytest.raises(DataValidationError) as exc:
        load_market_data(market_dir)
    assert ("bonds.csv", 1, "coupon_rate", "missing required column") in [
        (i.file, i.row, i.column, i.reason) for i in exc.value.issues
    ]
    assert "bonds.csv, row 1, column coupon_rate: missing required column" in str(exc.value)


@pytest.mark.parametrize("value", ["2025/01/06", "06-01-2025", "2025-13-01", "2025-1-6", "soon"])
def test_unparseable_date_is_a_structural_error(market_dir: Path, value: str) -> None:
    replace_cell(market_dir, "trades.csv", 3, "trade_date", value)
    issues = _issues(market_dir)
    assert any(f == "trades.csv" and r == 3 and c == "trade_date" for f, r, c, _ in issues)


@pytest.mark.parametrize("value", ["abc", "nan", "inf", "1,5"])
def test_unparseable_number_is_a_structural_error(market_dir: Path, value: str) -> None:
    replace_cell(market_dir, "riskfree_quotes.csv", 4, "yield", value.replace(",", ";"))
    issues = _issues(market_dir)
    assert any(f == "riskfree_quotes.csv" and r == 4 and c == "yield" for f, r, c, _ in issues)


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("seniority", "mezzanine"),
        ("coupon_freq", "3"),
        ("coupon_freq", "2.0"),
        ("day_count", "ACT/365"),
        ("eom", "maybe"),
    ],
)
def test_unknown_enum_value_in_bonds_is_a_structural_error(
    market_dir: Path, column: str, value: str
) -> None:
    replace_cell(market_dir, "bonds.csv", 2, column, value)
    issues = _issues(market_dir)
    assert any(
        f == "bonds.csv" and r == 2 and c == column and "allowed" in reason
        for f, r, c, reason in issues
    )


def test_unknown_rating_is_a_structural_error(market_dir: Path) -> None:
    replace_cell(market_dir, "rating_actions.csv", 3, "rating", "AAA+")
    assert any(c == "rating" and r == 3 for _, r, c, _ in _issues(market_dir))


def test_unknown_riskfree_compounding_is_a_structural_error(market_dir: Path) -> None:
    replace_cell(market_dir, "riskfree_quotes.csv", 2, "compounding_freq", "365")
    assert any(c == "compounding_freq" and r == 2 for _, r, c, _ in _issues(market_dir))


def test_duplicate_isin_is_a_structural_error(market_dir: Path) -> None:
    replace_cell(market_dir, "bonds.csv", 4, "isin", "INE001A07011")
    issues = _issues(market_dir)
    assert ("bonds.csv", 4, "isin", "duplicate isin 'INE001A07011' (first at row 2)") in issues


@pytest.mark.parametrize(
    ("column", "value", "reason"),
    [
        ("maturity_date", "2022-03-15", "must be after issue_date"),
        ("coupon_rate", "1.0", "0 <= r < 1"),
        ("coupon_rate", "-0.01", "0 <= r < 1"),
        ("face_value", "0", "must be > 0"),
        ("issue_size", "-5", "must be > 0"),
        ("isin", "", "empty value"),
        ("sector", "  ", "empty value"),
    ],
)
def test_invalid_bond_field_is_a_structural_error(
    market_dir: Path, column: str, value: str, reason: str
) -> None:
    replace_cell(market_dir, "bonds.csv", 2, column, value)
    issues = _issues(market_dir)
    assert any(f == "bonds.csv" and r == 2 and c == column and reason in m for f, r, c, m in issues)


def test_non_positive_tenor_is_a_structural_error(market_dir: Path) -> None:
    replace_cell(market_dir, "riskfree_quotes.csv", 2, "tenor_years", "0")
    assert any(c == "tenor_years" and "must be > 0" in m for _, _, c, m in _issues(market_dir))


def test_same_trade_id_with_different_content_is_a_structural_error(market_dir: Path) -> None:
    append_row(market_dir, "trades.csv", "T0001,2025-01-06,INE001A07011,101.3000,50000000,")
    issues = _issues(market_dir)
    assert any(
        f == "trades.csv" and r == 9 and c == "trade_id" and "first at row 2" in m
        for f, r, c, m in issues
    )


def test_conflicting_rating_actions_on_one_date_are_a_structural_error(market_dir: Path) -> None:
    append_row(market_dir, "rating_actions.csv", "ISS002,2025-02-14,A")
    assert any(f == "rating_actions.csv" and r == 5 for f, r, _, _ in _issues(market_dir))


def test_invalid_utf8_is_a_structural_error(market_dir: Path) -> None:
    (market_dir / "trades.csv").write_bytes(b"trade_id,trade_date\n\xff\xfe,2025-01-01\n")
    issues = _issues(market_dir)
    assert any(f == "trades.csv" and "UTF-8" in m for f, _, _, m in issues)


def test_all_problems_across_files_are_reported_together_and_print_is_capped(
    market_dir: Path,
) -> None:
    for row in range(2, 10):
        replace_cell(market_dir, "riskfree_quotes.csv", row, "yield", "x")
        replace_cell(market_dir, "riskfree_quotes.csv", row, "quote_date", "y")
    for row in range(2, 9):
        replace_cell(market_dir, "trades.csv", row, "notional", "z")
    replace_cell(market_dir, "bonds.csv", 2, "seniority", "junior")
    with pytest.raises(DataValidationError) as exc:
        load_market_data(market_dir)
    issues = exc.value.issues
    assert len(issues) == 8 * 2 + 7 + 1
    assert {i.file for i in issues} == {"riskfree_quotes.csv", "trades.csv", "bonds.csv"}
    message = str(exc.value)
    assert message.count("\n  - ") == MAX_PRINTED_ISSUES
    assert f"and {len(issues) - MAX_PRINTED_ISSUES} more" in message


# --- quarantine rules ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "value", "reason"),
    [
        ("isin", "INE000X00000", "unknown isin"),
        ("trade_date", "2022-03-14", "trade date before issue date"),
        ("trade_date", "2032-03-15", "trade date on or after maturity date"),
        ("trade_date", "2033-01-01", "trade date on or after maturity date"),
        ("clean_price", "0", "non-positive clean price"),
        ("clean_price", "-101.25", "non-positive clean price"),
        ("notional", "0", "non-positive notional"),
    ],
)
def test_bad_trade_row_is_quarantined_and_the_rest_is_kept(
    market_dir: Path, column: str, value: str, reason: str
) -> None:
    replace_cell(market_dir, "trades.csv", 2, column, value)
    md, report = load_market_data(market_dir)
    assert "T0001" not in set(md.trades["trade_id"])
    assert len(md.trades) == 4
    records = [(q.file, q.row, q.key, q.reason) for q in report.quarantined]
    assert ("trades.csv", 2, "T0001", reason) in records


def test_trade_on_issue_date_and_day_before_maturity_are_kept(market_dir: Path) -> None:
    append_row(market_dir, "trades.csv", "T0100,2022-03-15,INE001A07011,100,1000000,")
    append_row(market_dir, "trades.csv", "T0101,2032-03-14,INE001A07011,100,1000000,")
    md, _ = load_market_data(market_dir)
    assert {"T0100", "T0101"} <= set(md.trades["trade_id"])


# --- duplicates and idempotency -----------------------------------------------------------------


def test_loading_twice_gives_identical_market_data() -> None:
    a, ra = load_market_data(FIXTURE)
    b, rb = load_market_data(FIXTURE)
    assert a == b
    assert a.fingerprint() == b.fingerprint()
    assert ra == rb


def test_duplicated_trades_are_removed_and_counted(market_dir: Path) -> None:
    base, _ = load_market_data(FIXTURE)
    lines = read_lines(market_dir, "trades.csv")
    write_lines(market_dir, "trades.csv", lines + lines[1:])
    md, report = load_market_data(market_dir)
    assert md == base
    assert report.duplicates_removed["trades.csv"] == 1 + (len(lines) - 1)


def test_row_order_does_not_change_market_data(market_dir: Path) -> None:
    base, _ = load_market_data(FIXTURE)
    for name in ("bonds.csv", "trades.csv", "rating_actions.csv", "riskfree_quotes.csv"):
        lines = read_lines(market_dir, name)
        write_lines(market_dir, name, [lines[0], *reversed(lines[1:])])
    md, _ = load_market_data(market_dir)
    assert md == base


def test_extra_columns_whitespace_and_bom_are_tolerated(market_dir: Path) -> None:
    base, _ = load_market_data(FIXTURE)
    lines = read_lines(market_dir, "bonds.csv")
    lines = [lines[0] + ",note", *[row.replace(",", " , ") + ",x" for row in lines[1:]]]
    (market_dir / "bonds.csv").write_bytes(("﻿" + "\n".join(lines) + "\n").encode("utf-8"))
    md, _ = load_market_data(market_dir)
    assert md == base


def test_missing_optional_columns_use_documented_defaults(market_dir: Path) -> None:
    lines = read_lines(market_dir, "bonds.csv")
    write_lines(market_dir, "bonds.csv", [row.rsplit(",", 1)[0] for row in lines])
    lines = read_lines(market_dir, "riskfree_quotes.csv")
    write_lines(market_dir, "riskfree_quotes.csv", [row.rsplit(",", 1)[0] for row in lines])
    md, _ = load_market_data(market_dir)
    assert md.bonds["eom"].tolist() == [True, True, True]
    assert set(md.riskfree_quotes["compounding_freq"]) == {2}


def test_loader_reads_only_the_four_contract_files(
    market_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import ivengine.data.loader as loader

    (market_dir / "truth").mkdir()
    (market_dir / "truth" / "fair_values.csv").write_text("secret", encoding="utf-8")
    (market_dir / "notes.csv").write_text("not,a,contract,file\n", encoding="utf-8")
    read: list[str] = []
    original = loader.read_text

    def spy(path: Path) -> str:
        read.append(path.name)
        return original(path)

    monkeypatch.setattr(loader, "read_text", spy)
    load_market_data(market_dir)
    assert sorted(read) == sorted(
        ["bonds.csv", "rating_actions.csv", "trades.csv", "riskfree_quotes.csv"]
    )


def test_conflicting_riskfree_quotes_for_one_date_and_tenor_are_a_structural_error(
    market_dir: Path,
) -> None:
    append_row(market_dir, "riskfree_quotes.csv", "2025-01-06,10,0.0700,2")
    assert any(f == "riskfree_quotes.csv" and r == 10 for f, r, _, _ in _issues(market_dir))


def test_exact_duplicate_rating_action_and_quote_are_removed_and_counted(
    market_dir: Path,
) -> None:
    base, _ = load_market_data(FIXTURE)
    append_row(market_dir, "rating_actions.csv", "ISS002,2025-02-14,A+")
    append_row(market_dir, "riskfree_quotes.csv", "2025-01-06,10,0.0694,2")
    md, report = load_market_data(market_dir)
    assert md == base
    assert report.duplicates_removed["rating_actions.csv"] == 1
    assert report.duplicates_removed["riskfree_quotes.csv"] == 1


def test_quality_report_summary_counts_quarantine_reasons_and_duplicates() -> None:
    _, report = load_market_data(FIXTURE)
    assert report.quarantined_by_reason() == {"unknown isin": 1}
    text = report.summary()
    assert "quarantined rows: 1" in text and "unknown isin: 1" in text
    assert "exact duplicates removed: 1" in text and "trades.csv: 1" in text


def test_header_only_trades_file_loads_as_an_empty_table(market_dir: Path) -> None:
    write_lines(market_dir, "trades.csv", read_lines(market_dir, "trades.csv")[:1])
    md, report = load_market_data(market_dir)
    assert len(md.trades) == 0
    assert list(md.trades.columns) == ["trade_id", "trade_date", "isin", "clean_price", "notional"]
    assert report.quarantined_count == 0
