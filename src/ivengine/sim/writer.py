"""Write a simulated market to disk: the four contract CSVs, a truth/ folder and a manifest.

Output is byte-reproducible for a given seed, scenario and platform: fixed float formats, LF line
endings, sorted rows, and no timestamps in the manifest. Every file is written atomically (temp
file in the same directory, then rename).
"""

from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import os
import tempfile
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import pandas as pd

from ivengine import __version__
from ivengine.data.schema import BONDS_FILE, RATING_ACTIONS_FILE, RISKFREE_FILE, TRADES_FILE
from ivengine.sim.config import SimConfig
from ivengine.sim.generate import SimResult

TRUTH_DIR = "truth"
MANIFEST = "manifest.json"
FAIR_VALUES_FILE = f"{TRUTH_DIR}/fair_values.csv"
CURVE_PARAMS_FILE = f"{TRUTH_DIR}/curve_params.csv"
EVENTS_FILE = f"{TRUTH_DIR}/events.csv"

Formatter = Callable[[Any], str]


def _date(v: Any) -> str:
    if isinstance(v, pd.Timestamp):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    raise TypeError(f"expected a date, got {v!r}")


def _fixed(decimals: int) -> Formatter:
    def fmt(v: Any) -> str:
        s = f"{float(v):.{decimals}f}"
        return "0." + "0" * decimals if s == "-0." + "0" * decimals else s

    return fmt


def _text(v: Any) -> str:
    return str(v)


def _int(v: Any) -> str:
    return str(int(v))


def _bool(v: Any) -> str:
    return "true" if bool(v) else "false"


RATE = _fixed(15)
PRICE = _fixed(10)
AMOUNT = _fixed(2)

COLUMN_FORMATS: dict[str, dict[str, Formatter]] = {
    BONDS_FILE: {
        "isin": _text,
        "issuer_id": _text,
        "sector": _text,
        "seniority": _text,
        "coupon_rate": _fixed(6),
        "coupon_freq": _int,
        "day_count": _text,
        "issue_date": _date,
        "maturity_date": _date,
        "face_value": AMOUNT,
        "issue_size": AMOUNT,
        "eom": _bool,
    },
    RATING_ACTIONS_FILE: {"issuer_id": _text, "effective_date": _date, "rating": _text},
    TRADES_FILE: {
        "trade_id": _text,
        "trade_date": _date,
        "isin": _text,
        "clean_price": PRICE,
        "notional": AMOUNT,
    },
    RISKFREE_FILE: {
        "quote_date": _date,
        "tenor_years": _fixed(4),
        "yield": RATE,
        "compounding_freq": _int,
    },
    FAIR_VALUES_FILE: {
        "date": _date,
        "isin": _text,
        "fair_yield": RATE,
        "fair_spread": RATE,
        "fair_clean_price": PRICE,
        "fair_accrued": PRICE,
        "rating": _text,
    },
    CURVE_PARAMS_FILE: {
        "date": _date,
        "level": RATE,
        "slope": RATE,
        "curvature": RATE,
        "decay_lambda": RATE,
        "rate_shock": RATE,
    },
    EVENTS_FILE: {
        "date": _date,
        "event_type": _text,
        "issuer_id": _text,
        "isin": _text,
        "trade_id": _text,
        "value": RATE,
    },
}


def render_csv(df: pd.DataFrame, formats: dict[str, Formatter]) -> bytes:
    cols = list(formats)
    buf = io.StringIO()
    buf.write(",".join(cols) + "\n")
    columns: Sequence[Iterable[Any]] = [df[c].tolist() for c in cols]
    fmts = [formats[c] for c in cols]
    for row in zip(*columns, strict=True):
        buf.write(",".join(f(v) for f, v in zip(fmts, row, strict=True)) + "\n")
    return buf.getvalue().encode("utf-8")


def write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def write_market(
    result: SimResult, config: SimConfig, seed: int, scenario: str, out_dir: str | Path
) -> dict[str, str]:
    """Write all files under ``out_dir``; returns {relative path: sha256}."""
    root = Path(out_dir)
    tables = {
        BONDS_FILE: result.bonds,
        RATING_ACTIONS_FILE: result.rating_actions,
        TRADES_FILE: result.trades,
        RISKFREE_FILE: result.riskfree_quotes,
        FAIR_VALUES_FILE: result.fair_values,
        CURVE_PARAMS_FILE: result.curve_params,
        EVENTS_FILE: result.events,
    }
    hashes: dict[str, str] = {}
    for rel, df in tables.items():
        data = render_csv(df, COLUMN_FORMATS[rel])
        write_atomic(root / rel, data)
        hashes[rel] = hashlib.sha256(data).hexdigest()
    manifest = {
        "generator": "ivengine.sim",
        "ivengine_version": __version__,
        "seed": seed,
        "scenario": scenario,
        "business_days": len(result.business_days),
        "first_day": result.business_days[0].isoformat(),
        "last_day": result.business_days[-1].isoformat(),
        "float_formats": {
            "rates": "15 decimals",
            "prices": "10 decimals",
            "amounts": "2 decimals",
        },
        "config": config.to_dict(),
        "files": dict(sorted(hashes.items())),
    }
    data = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    write_atomic(root / MANIFEST, data)
    return hashes
