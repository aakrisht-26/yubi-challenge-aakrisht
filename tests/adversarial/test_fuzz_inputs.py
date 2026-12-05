"""Malformed-input fuzzing: random corruptions of the four contract files.

Properties:

- loading either succeeds (row-level problems quarantined with file, row and reason) or raises
  DataValidationError whose every issue names a contract file and, for a cell, its row and column;
- the CLI (validate and value) exits 0 or 3, never 4, prints no traceback and emits no numeric
  RuntimeWarning;
- after a successful valuation, no output value is NaN unless the row carries a flag.

Corruptions: dropped, duplicated and extra columns; garbage cells (text, NaN, inf, negative,
huge and tiny numbers, unicode, very long strings, other date formats, blanks); duplicated,
shortened, lengthened and shuffled rows; empty, header-only and missing files; a byte-order
mark, CRLF line endings, invalid UTF-8 bytes and an unterminated quote.
"""

from __future__ import annotations

import contextlib
import csv
import dataclasses
import io
import random
import shutil
import tempfile
import warnings
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd
import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from ivengine import cli
from ivengine.data import DataValidationError, load_market_data
from ivengine.data.schema import INPUT_FILES

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "tiny_market"

GARBAGE = (
    "",
    " ",
    "abc",
    "NaN",
    "nan",
    "inf",
    "-inf",
    "Infinity",
    "-1",
    "0",
    "-0",
    "-1e-9",
    "1e308",
    "-1e308",
    "1e-320",
    "1e300",
    "1e-300",
    "9" * 400,
    "".join(map(chr, (0x20B9, 0x967, 0x968, 0x969))),  # rupee sign, Devanagari digits
    "".join(map(chr, (0x6570, 0x5B57))),  # CJK text
    "".join(map(chr, (0xFF11, 0xFF12, 0xFF13))),  # full-width digits
    "x" * 5000,
    "2025/01/06",
    "06-01-2025",
    "20250106",
    "2025-1-6",
    "2025-02-30",
    "1700-01-01",
    "2300-01-01",
    "9999-12-31",
    "0001-01-01",
    "TRUE",
    "1,5",
    "+",
    ".",
    "0x10",
    "1_000",
    "null",
    "None",
    chr(0xA0),  # no-break space
    '"quoted"',
)

NUMERIC_OUTPUTS = (
    "spread",
    "yield",
    "clean_price",
    "dirty_price",
    "modified_duration",
    "dv01",
    "sigma_hat",
    "spread_lo_90",
    "spread_hi_90",
    "yield_lo_90",
    "yield_hi_90",
    "price_lo_90",
    "price_hi_90",
)

files_st = st.sampled_from(INPUT_FILES)
idx_st = st.integers(min_value=0, max_value=50)

op_st = st.one_of(
    st.tuples(st.just("cell"), files_st, idx_st, idx_st, st.sampled_from(GARBAGE)),
    st.tuples(st.just("drop_col"), files_st, idx_st),
    st.tuples(st.just("dup_col"), files_st, idx_st),
    st.tuples(st.just("extra_col"), files_st, st.sampled_from(GARBAGE)),
    st.tuples(st.just("dup_row"), files_st, idx_st),
    st.tuples(st.just("short_row"), files_st, idx_st, st.integers(1, 5)),
    st.tuples(st.just("long_row"), files_st, idx_st),
    st.tuples(st.just("shuffle"), files_st, st.integers(0, 10_000)),
    st.tuples(st.just("header_only"), files_st),
    st.tuples(st.just("empty"), files_st),
    st.tuples(st.just("missing"), files_st),
    st.tuples(st.just("bom"), files_st),
    st.tuples(st.just("crlf"), files_st),
    st.tuples(st.just("bad_utf8"), files_st),
    st.tuples(st.just("unclosed_quote"), files_st),
)
ops_st = st.lists(op_st, min_size=1, max_size=4)


def _rows(text: str) -> list[list[str]]:
    return [r for r in csv.reader(io.StringIO(text))]


def _write(rows: list[list[str]]) -> str:
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows(rows)
    return buf.getvalue()


def corrupt(src: Path, dst: Path, ops: list[tuple[Any, ...]]) -> None:
    """Copy the four files from ``src`` to ``dst`` and apply ``ops`` in order."""
    text = {f: (src / f).read_text(encoding="utf-8") for f in INPUT_FILES}
    raw: dict[str, bytes | None] = {}
    post: dict[str, list[str]] = {f: [] for f in INPUT_FILES}
    for op in ops:
        kind, f = op[0], op[1]
        rows = _rows(text[f]) if text[f] else []
        header, body = (rows[0], rows[1:]) if rows else ([], [])
        if kind == "cell" and body and header:
            r, c = op[2] % len(body), op[3] % len(header)
            row = body[r] + [""] * max(0, len(header) - len(body[r]))
            row[c] = op[4]
            body[r] = row
        elif kind == "named_cell" and body and op[3] in header:
            r, c = op[2] % len(body), header.index(op[3])
            body[r] = [*body[r][:c], op[4], *body[r][c + 1 :]]
        elif kind == "drop_col" and header:
            c = op[2] % len(header)
            header = header[:c] + header[c + 1 :]
            body = [b[:c] + b[c + 1 :] for b in body]
        elif kind == "dup_col" and header:
            c = op[2] % len(header)
            header = [*header, header[c]]
            body = [[*b, b[c] if c < len(b) else ""] for b in body]
        elif kind == "extra_col" and header:
            header = [*header, "junk"]
            body = [[*b, op[2]] for b in body]
        elif kind == "dup_row" and body:
            body.append(list(body[op[2] % len(body)]))
        elif kind == "short_row" and body:
            r = op[2] % len(body)
            body[r] = body[r][: max(1, len(body[r]) - op[3])]
        elif kind == "long_row" and body:
            r = op[2] % len(body)
            body[r] = [*body[r], "surplus"]
        elif kind == "shuffle" and body:
            random.Random(op[2]).shuffle(body)
        elif kind == "header_only":
            body = []
        elif kind == "empty":
            text[f] = ""
            continue
        elif kind == "missing":
            raw[f] = None
            continue
        else:
            post[f].append(kind)
            continue
        text[f] = _write([header, *body]) if header else ""
    for f in INPUT_FILES:
        if f in raw and raw[f] is None:
            continue
        data = text[f]
        for kind in post[f]:
            if kind == "crlf":
                data = data.replace("\n", "\r\n")
            elif kind == "unclosed_quote":
                data += '"unterminated,field\n'
        b = data.encode("utf-8")
        for kind in post[f]:
            if kind == "bom":
                b = b"\xef\xbb\xbf" + b
            elif kind == "bad_utf8":
                b = b + b"\xff\xfe\xfa\n"
        (dst / f).write_bytes(b)


def _fresh_copy(ops: list[tuple[Any, ...]], src: Path = FIXTURE) -> Path:
    d = Path(tempfile.mkdtemp(prefix="ive_fuzz_"))
    corrupt(src, d, ops)
    return d


def check_load(d: Path) -> bool:
    """The loading property; returns whether the data loaded."""
    try:
        _, report = load_market_data(d)
    except DataValidationError as exc:
        assert exc.issues
        for issue in exc.issues:
            assert issue.file in INPUT_FILES, issue
            assert issue.reason, issue
            if issue.row is not None:
                assert issue.row >= 1, issue
                if issue.row >= 2:
                    assert issue.column is not None, issue
        return False
    for q in report.quarantined:
        assert q.file == "trades.csv" and q.row >= 2 and q.reason, q
    return True


@given(ops=ops_st)
def test_loading_corrupted_files_succeeds_or_raises_a_located_validation_error(
    ops: list[tuple[Any, ...]],
) -> None:
    d = _fresh_copy(ops)
    try:
        check_load(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def run_cli(argv: list[str]) -> tuple[int, str, list[warnings.WarningMessage]]:
    err = io.StringIO()
    with (
        warnings.catch_warnings(record=True) as caught,
        contextlib.redirect_stderr(err),
        contextlib.redirect_stdout(io.StringIO()),
    ):
        warnings.simplefilter("always")
        code = cli.main(argv)
    return code, err.getvalue(), list(caught)


def check_cli(d: Path, asof: str) -> None:
    """The CLI property on a data directory."""
    out = Path(tempfile.mkdtemp(prefix="ive_fuzz_out_"))
    try:
        for argv in (
            ["validate", "--data", str(d)],
            ["value", "--data", str(d), "--asof", asof, "--out", str(out)],
        ):
            code, err, caught = run_cli(argv)
            assert code in (0, 3), (argv[0], code, err)
            assert "Traceback" not in err, err
            numeric = [w for w in caught if issubclass(w.category, RuntimeWarning)]
            assert not numeric, [str(w.message) for w in numeric]
        if code == 0:
            v = pd.read_csv(out / "valuations.csv", keep_default_na=True)
            cols = [c for c in NUMERIC_OUTPUTS if c in v.columns]
            vals = v[cols].to_numpy(dtype=np.float64)
            no_flag = v["flags"].isna() | (v["flags"].astype(str).str.strip() == "")
            bad = np.isnan(vals).any(axis=1) & no_flag.to_numpy()
            assert not bad.any(), v.loc[bad, ["isin", *cols, "flags"]].to_string()
    finally:
        shutil.rmtree(out, ignore_errors=True)


@pytest.mark.slow
@given(ops=ops_st, asof=st.sampled_from(["2025-02-18", "2025-02-15", "2025-03-03", "2024-12-31"]))
def test_cli_on_corrupted_files_exits_0_or_3_and_never_returns_an_unflagged_nan(
    ops: list[tuple[Any, ...]], asof: str
) -> None:
    d = _fresh_copy(ops)
    try:
        check_cli(d, asof)
    finally:
        shutil.rmtree(d, ignore_errors=True)


EXTREME_NUMBERS = (
    "1e300",
    "1e-300",
    "1e308",
    "1e-320",
    "1e-12",
    "-1e-9",
    "0",
    "-0.99",
    "0.999999",
    "50",
    "1e9",
    "123456789",
)
EXTREME_CELLS: dict[str, dict[str, tuple[str, ...]]] = {
    "bonds.csv": {
        "coupon_rate": EXTREME_NUMBERS,
        "face_value": EXTREME_NUMBERS,
        "issue_size": EXTREME_NUMBERS,
        "coupon_freq": ("1", "2", "4", "12"),
        "issue_date": ("1900-01-02", "2024-12-31", "2025-03-01"),
        "maturity_date": ("2025-03-04", "2200-01-01", "2261-12-31"),
    },
    "rating_actions.csv": {
        "rating": ("AAA", "BBB-", "C", "D"),
        "effective_date": ("1900-01-01", "2025-03-01"),
    },
    "trades.csv": {
        "clean_price": EXTREME_NUMBERS,
        "notional": EXTREME_NUMBERS,
        "trade_date": ("2025-01-04", "2025-03-01", "1990-01-01"),
    },
    "riskfree_quotes.csv": {
        "yield": EXTREME_NUMBERS,
        "tenor_years": EXTREME_NUMBERS,
        "compounding_freq": ("1", "12"),
    },
}

extreme_op_st = st.sampled_from(sorted(EXTREME_CELLS)).flatmap(
    lambda f: st.sampled_from(sorted(EXTREME_CELLS[f])).flatmap(
        lambda c: st.tuples(
            st.just("named_cell"),
            st.just(f),
            st.integers(0, 10_000),
            st.just(c),
            st.sampled_from(EXTREME_CELLS[f][c]),
        )
    )
)

_SIM_MARKET: list[Path] = []


def sim_market() -> Path:
    """A small simulated market (8 issuers, 60 business days), built once per test session."""
    if not _SIM_MARKET:
        from ivengine.sim import SimConfig, run_simulation

        cfg = SimConfig()
        cfg = dataclasses.replace(
            cfg,
            issuers=dataclasses.replace(cfg.issuers, count=8),
            calendar=dataclasses.replace(cfg.calendar, horizon_days=60),
        )
        root = Path(tempfile.mkdtemp(prefix="ive_fuzz_sim_"))
        run_simulation(root, seed=11, scenario="baseline", config=cfg)
        _SIM_MARKET.append(root)
    return _SIM_MARKET[0]


@pytest.mark.slow
@settings(max_examples=60)
@example(ops=[("named_cell", "trades.csv", 1, "clean_price", "1e300")])
@given(ops=st.lists(extreme_op_st, min_size=1, max_size=3))
def test_extreme_but_parseable_values_never_crash_or_leave_an_unflagged_nan(
    ops: list[tuple[Any, ...]],
) -> None:
    src = sim_market()
    market, _ = load_market_data(src)
    asof = str(pd.to_datetime(market.riskfree_quotes["quote_date"]).max().date())
    d = _fresh_copy(ops, src)
    try:
        check_cli(d, asof)
    finally:
        shutil.rmtree(d, ignore_errors=True)


def test_fuzzer_corruptions_are_applied() -> None:
    d = _fresh_copy(
        [("drop_col", "trades.csv", 0), ("bom", "bonds.csv"), ("missing", "trades.csv")]
    )
    try:
        assert not (d / "trades.csv").exists()
        assert (d / "bonds.csv").read_bytes().startswith(b"\xef\xbb\xbf")
        assert not check_load(d)
    finally:
        shutil.rmtree(d, ignore_errors=True)
