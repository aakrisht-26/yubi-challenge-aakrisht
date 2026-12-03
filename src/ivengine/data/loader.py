"""Load and validate the four input CSV files into :class:`MarketData`.

Policy (see docs/data-contract.md):

- Structural problems (missing file or column, unparseable date or number, unknown enumeration
  value, empty required field, duplicate isin, conflicting duplicates) are collected across all
  files and raised together as one :class:`DataValidationError`.
- Row-level trade problems (unknown isin, trade outside the bond's life, non-positive price or
  notional) quarantine the row: it is dropped and recorded in the :class:`DataQualityReport`.
- Exact duplicates (same key and identical contract columns) are removed and counted, so loading
  is idempotent. The same key with different content is a structural problem.
- Cells are stripped of surrounding whitespace. Columns outside the contract are ignored.
- Only the four contract files are opened; nothing else in the directory is read.
"""

from __future__ import annotations

import io
import math
import re
from collections.abc import Callable, Iterable
from pathlib import Path

import numpy as np
import pandas as pd

from ivengine.bondmath import DayCount
from ivengine.data.errors import DataQualityReport, DataValidationError, Issue, QuarantinedRecord
from ivengine.data.market import MarketData
from ivengine.data.schema import (
    BONDS_FILE,
    COUPON_FREQUENCIES,
    DEFAULT_RISKFREE_COMPOUNDING,
    FILE_SPECS,
    INPUT_FILES,
    RATING_ACTIONS_FILE,
    RATING_SCALE,
    RISKFREE_FILE,
    TRADES_FILE,
    Seniority,
    rating_ordinal,
)

_ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_INTEGER = re.compile(r"^[+-]?\d+$")
_TRUE = {"true", "1", "yes", "y"}
_FALSE = {"false", "0", "no", "n"}

QUARANTINE_UNKNOWN_ISIN = "unknown isin"
QUARANTINE_BEFORE_ISSUE = "trade date before issue date"
QUARANTINE_AT_OR_AFTER_MATURITY = "trade date on or after maturity date"
QUARANTINE_PRICE = "non-positive clean price"
QUARANTINE_NOTIONAL = "non-positive notional"


def read_text(path: Path) -> str:
    """Read one input file as UTF-8 (a leading byte-order mark is accepted)."""
    return path.read_bytes().decode("utf-8-sig")


# --- column parsers -----------------------------------------------------------------------------


class _Table:
    """String cells of one file with CSV line numbers, collecting issues as columns are parsed."""

    def __init__(self, name: str, df: pd.DataFrame, issues: list[Issue]) -> None:
        self.name = name
        self.df = df
        self.issues = issues
        self.lines = [i + 2 for i in range(len(df))]  # header is line 1

    def _bad(self, i: int, column: str, reason: str) -> None:
        self.issues.append(Issue(self.name, self.lines[i], column, reason))

    def _apply(self, column: str, parse: Callable[[str], object], what: str) -> list[object]:
        out: list[object] = []
        for i, raw in enumerate(self.df[column].tolist()):
            if raw == "":
                self._bad(i, column, "empty value")
                out.append(None)
                continue
            try:
                out.append(parse(raw))
            except ValueError as exc:
                detail = f": {exc}" if str(exc) else ""
                self._bad(i, column, f"cannot parse {raw!r} as {what}{detail}")
                out.append(None)
        return out

    def text(self, column: str) -> list[object]:
        return self._apply(column, lambda s: s, "text")

    def date(self, column: str) -> list[object]:
        def parse(s: str) -> pd.Timestamp:
            if not _ISO_DATE.match(s):
                raise ValueError("expected YYYY-MM-DD")
            return pd.Timestamp(pd.to_datetime(s, format="%Y-%m-%d"))

        return self._apply(column, parse, "an ISO date")

    def number(
        self, column: str, check: Callable[[float], str | None] | None = None
    ) -> list[object]:
        def parse(s: str) -> float:
            v = float(s)
            if not math.isfinite(v):
                raise ValueError("not a finite number")
            if check is not None:
                problem = check(v)
                if problem:
                    raise ValueError(problem)
            return v

        return self._apply(column, parse, "a number")

    def choice_int(self, column: str, allowed: Iterable[int]) -> list[object]:
        allowed_set = set(allowed)

        def parse(s: str) -> int:
            if not _INTEGER.match(s) or int(s) not in allowed_set:
                raise ValueError(f"allowed: {', '.join(str(a) for a in sorted(allowed_set))}")
            return int(s)

        return self._apply(column, parse, "an allowed integer")

    def choice(self, column: str, normalize: Callable[[str], str]) -> list[object]:
        return self._apply(column, normalize, "an allowed value")


def _seniority(s: str) -> str:
    try:
        return Seniority(s.lower()).value
    except ValueError:
        raise ValueError("allowed: " + ", ".join(m.value for m in Seniority)) from None


def _day_count(s: str) -> str:
    try:
        return DayCount.parse(s).value
    except ValueError:
        raise ValueError("allowed: " + ", ".join(m.value for m in DayCount)) from None


def _rating(s: str) -> str:
    r = s.upper()
    if r not in RATING_SCALE:
        raise ValueError("allowed: " + ", ".join(RATING_SCALE))
    return r


def _parse_bool(s: str) -> bool:
    v = s.lower()
    if v in _TRUE:
        return True
    if v in _FALSE:
        return False
    raise ValueError("allowed: true, false, 1, 0")


def _positive(v: float) -> str | None:
    return None if v > 0 else "must be > 0"


# --- per-file parsing ---------------------------------------------------------------------------


def _parse_bonds(t: _Table) -> pd.DataFrame:
    df = t.df
    cols: dict[str, list[object]] = {
        "isin": t.text("isin"),
        "issuer_id": t.text("issuer_id"),
        "sector": t.text("sector"),
        "seniority": t.choice("seniority", _seniority),
        "coupon_rate": t.number(
            "coupon_rate", lambda v: None if 0.0 <= v < 1.0 else "must satisfy 0 <= r < 1"
        ),
        "coupon_freq": t.choice_int("coupon_freq", COUPON_FREQUENCIES),
        "day_count": t.choice("day_count", _day_count),
        "issue_date": t.date("issue_date"),
        "maturity_date": t.date("maturity_date"),
        "face_value": t.number("face_value", _positive),
        "issue_size": t.number("issue_size", _positive),
    }
    if "eom" in df.columns:
        eom: list[object] = []
        for i, raw in enumerate(df["eom"].tolist()):
            if raw == "":
                eom.append(True)
                continue
            try:
                eom.append(_parse_bool(raw))
            except ValueError as exc:
                t._bad(i, "eom", f"cannot parse {raw!r} as a bool: {exc}")
                eom.append(None)
        cols["eom"] = eom
    else:
        cols["eom"] = [True] * len(df)

    first_row: dict[object, int] = {}
    for i, isin in enumerate(cols["isin"]):
        if isin is None:
            continue
        if isin in first_row:
            t._bad(i, "isin", f"duplicate isin {isin!r} (first at row {first_row[isin]})")
        else:
            first_row[isin] = t.lines[i]
    for i, (a, b) in enumerate(zip(cols["issue_date"], cols["maturity_date"], strict=True)):
        if isinstance(a, pd.Timestamp) and isinstance(b, pd.Timestamp) and not b > a:
            t._bad(
                i, "maturity_date", f"maturity_date {b.date()} must be after issue_date {a.date()}"
            )
    return pd.DataFrame(cols)


def _parse_rating_actions(t: _Table) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "issuer_id": t.text("issuer_id"),
            "effective_date": t.date("effective_date"),
            "rating": t.choice("rating", _rating),
        }
    )


def _parse_trades(t: _Table) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "trade_id": t.text("trade_id"),
            "trade_date": t.date("trade_date"),
            "isin": t.text("isin"),
            "clean_price": t.number("clean_price"),
            "notional": t.number("notional"),
        }
    )


def _parse_riskfree(t: _Table) -> pd.DataFrame:
    df = t.df
    cols: dict[str, list[object]] = {
        "quote_date": t.date("quote_date"),
        "tenor_years": t.number("tenor_years", _positive),
        "yield": t.number("yield"),
    }
    if "compounding_freq" in df.columns:
        freq: list[object] = []
        for i, raw in enumerate(df["compounding_freq"].tolist()):
            if raw == "":
                freq.append(DEFAULT_RISKFREE_COMPOUNDING)
            elif _INTEGER.match(raw) and int(raw) in COUPON_FREQUENCIES:
                freq.append(int(raw))
            else:
                t._bad(i, "compounding_freq", f"cannot parse {raw!r}: allowed 1, 2, 4, 12")
                freq.append(None)
        cols["compounding_freq"] = freq
    else:
        cols["compounding_freq"] = [DEFAULT_RISKFREE_COMPOUNDING] * len(df)
    for i, (y, f) in enumerate(zip(cols["yield"], cols["compounding_freq"], strict=True)):
        if isinstance(y, float) and isinstance(f, int) and not y > -f:
            t._bad(i, "yield", f"yield {y} must be > -compounding_freq ({-f})")
    return pd.DataFrame(cols)


def _dedupe(
    t: _Table, parsed: pd.DataFrame, key: list[str], label: str
) -> tuple[pd.DataFrame, int]:
    """Drop exact duplicates of ``key``; report rows sharing a key with different content."""
    parsed = parsed.assign(src_line=t.lines)
    content = [c for c in parsed.columns if c != "src_line"]
    keep = ~parsed.duplicated(subset=content, keep="first")
    removed = int((~keep).sum())
    unique = parsed[keep]
    clash = unique.duplicated(subset=key, keep=False)
    if clash.any():
        for _, group in unique[clash].groupby(key, sort=False):
            lines = group["src_line"].tolist()
            first = lines[0]
            for line in lines[1:]:
                t.issues.append(
                    Issue(
                        t.name,
                        int(line),
                        key[-1] if len(key) == 1 else ",".join(key),
                        f"{label} repeated with different content (first at row {first})",
                    )
                )
    return unique, removed


# --- public API ---------------------------------------------------------------------------------


def parse_tables(
    raw: dict[str, pd.DataFrame | None], file_issues: list[Issue] | None = None
) -> tuple[MarketData, DataQualityReport]:
    """Validate string tables keyed by file name (``None`` = file missing).

    ``file_issues`` are problems already found while reading files (undecodable, unreadable);
    those files are passed as ``None`` and not reported again as missing. Raises
    :class:`DataValidationError` listing every structural problem.
    """
    issues: list[Issue] = list(file_issues or [])
    already = {i.file for i in issues}
    tables: dict[str, _Table] = {}
    for name in INPUT_FILES:
        df = raw.get(name)
        if df is None:
            if name not in already:
                issues.append(Issue(name, None, None, "file not found"))
            continue
        missing = [c for c in FILE_SPECS[name].required if c not in df.columns]
        for c in missing:
            issues.append(Issue(name, 1, c, "missing required column"))
        if missing:
            continue
        df = df.map(lambda v: v.strip() if isinstance(v, str) else v)
        tables[name] = _Table(name, df, issues)

    bonds = _parse_bonds(tables[BONDS_FILE]) if BONDS_FILE in tables else None
    ratings = (
        _parse_rating_actions(tables[RATING_ACTIONS_FILE])
        if RATING_ACTIONS_FILE in tables
        else None
    )
    trades = _parse_trades(tables[TRADES_FILE]) if TRADES_FILE in tables else None
    riskfree = _parse_riskfree(tables[RISKFREE_FILE]) if RISKFREE_FILE in tables else None

    removed: dict[str, int] = {}
    if issues:
        raise DataValidationError(issues)
    assert bonds is not None and ratings is not None and trades is not None and riskfree is not None

    ratings, removed[RATING_ACTIONS_FILE] = _dedupe(
        tables[RATING_ACTIONS_FILE], ratings, ["issuer_id", "effective_date"], "rating action"
    )
    trades, removed[TRADES_FILE] = _dedupe(tables[TRADES_FILE], trades, ["trade_id"], "trade_id")
    riskfree, removed[RISKFREE_FILE] = _dedupe(
        tables[RISKFREE_FILE], riskfree, ["quote_date", "tenor_years"], "quote"
    )
    if issues:
        raise DataValidationError(issues)

    trades, quarantined = _quarantine_trades(trades, bonds)

    bonds = bonds.astype({"coupon_freq": "int64", "eom": "bool"})
    bonds = bonds.sort_values("isin", kind="stable").reset_index(drop=True)
    ratings = ratings.drop(columns="src_line")
    ratings["rating_ordinal"] = [rating_ordinal(r) for r in ratings["rating"]]
    ratings = ratings.sort_values(["issuer_id", "effective_date"], kind="stable")
    trades = trades.drop(columns="src_line").sort_values(["trade_date", "trade_id"], kind="stable")
    riskfree = riskfree.drop(columns="src_line").astype({"compounding_freq": "int64"})
    riskfree = riskfree.sort_values(["quote_date", "tenor_years"], kind="stable")
    for df, cols in (
        (bonds, ["issue_date", "maturity_date"]),
        (ratings, ["effective_date"]),
        (trades, ["trade_date"]),
        (riskfree, ["quote_date"]),
    ):
        for c in cols:
            df[c] = pd.to_datetime(df[c])
    md = MarketData(bonds, ratings, trades, riskfree)
    report = DataQualityReport(quarantined=tuple(quarantined), duplicates_removed=removed)
    return md, report


def _quarantine_trades(
    trades: pd.DataFrame, bonds: pd.DataFrame
) -> tuple[pd.DataFrame, list[QuarantinedRecord]]:
    issue: dict[str, pd.Timestamp] = dict(
        zip(bonds["isin"].tolist(), bonds["issue_date"].tolist(), strict=True)
    )
    maturity: dict[str, pd.Timestamp] = dict(
        zip(bonds["isin"].tolist(), bonds["maturity_date"].tolist(), strict=True)
    )
    keep: list[bool] = []
    quarantined: list[QuarantinedRecord] = []
    rows = zip(
        trades["trade_id"].tolist(),
        trades["trade_date"].tolist(),
        trades["isin"].tolist(),
        trades["clean_price"].tolist(),
        trades["notional"].tolist(),
        trades["src_line"].tolist(),
        strict=True,
    )
    for trade_id, trade_date, isin, price, notional, line in rows:
        reason = None
        if isin not in issue:
            reason = QUARANTINE_UNKNOWN_ISIN
        elif trade_date < issue[isin]:
            reason = QUARANTINE_BEFORE_ISSUE
        elif trade_date >= maturity[isin]:
            reason = QUARANTINE_AT_OR_AFTER_MATURITY
        elif not price > 0:
            reason = QUARANTINE_PRICE
        elif not notional > 0:
            reason = QUARANTINE_NOTIONAL
        keep.append(reason is None)
        if reason is not None:
            quarantined.append(QuarantinedRecord(TRADES_FILE, int(line), str(trade_id), reason))
    return trades.loc[np.asarray(keep, dtype=bool)], quarantined


def load_market_data(directory: str | Path) -> tuple[MarketData, DataQualityReport]:
    """Load the four contract files from ``directory``. Nothing else in it is read."""
    root = Path(directory)
    raw: dict[str, pd.DataFrame | None] = {}
    decode_issues: list[Issue] = []
    for name in INPUT_FILES:
        path = root / name
        if not path.is_file():
            raw[name] = None
            continue
        raw[name] = None
        try:
            text = read_text(path)
        except UnicodeDecodeError as exc:
            decode_issues.append(Issue(name, None, None, f"not valid UTF-8: {exc.reason}"))
            continue
        try:
            raw[name] = pd.read_csv(
                io.StringIO(text), dtype=str, keep_default_na=False, na_filter=False
            )
        except (pd.errors.ParserError, pd.errors.EmptyDataError) as exc:
            decode_issues.append(Issue(name, None, None, f"not a readable CSV: {exc}"))
    return parse_tables(raw, decode_issues)
