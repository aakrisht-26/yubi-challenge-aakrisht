"""Output files of a valuation run: valuations.csv / .json, data_quality.json, summary.json.

Every file is written atomically. Column meanings are documented in docs/outputs.md; the
column lists here are the single source for both the CSV and the JSON records.
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from ivengine.atomic import json_safe, write_csv, write_json
from ivengine.config import EngineConfig
from ivengine.data import INPUT_FILES, DataQualityReport
from ivengine.engine import Valuations
from ivengine.uncertainty.intervals import level_tag

BASE_COLUMNS: tuple[str, ...] = (
    "asof",
    "method",
    "isin",
    "issuer_id",
    "rating",
    "rating_ordinal",
    "sector",
    "tenor_years",
    "staleness_bd",
    "last_obs_date",
    "curve_eay",
    "spread",
    "spread_bp",
    "yield",
    "yield_eay",
    "clean_price",
    "dirty_price",
    "accrued",
    "modified_duration",
    "dv01",
    "surface",
    "issuer_effect",
    "residual_effect",
    "sigma_hat",
    "stress_factor",
    "calib_group",
    "calib_source",
    "calib_n",
)
LEVEL_COLUMNS: tuple[str, ...] = (
    "spread_lo",
    "spread_hi",
    "yield_lo",
    "yield_hi",
    "price_lo",
    "price_hi",
    "alpha_eff",
)
TAIL_COLUMNS: tuple[str, ...] = ("yield_half_width_bp", "grade", "flags")


def num(x: Any) -> float:
    """float() of a pandas scalar (NaN for None)."""
    return float("nan") if x is None else float(x)


def sequential_total(stages: list[tuple[str, float]]) -> float:
    """Sum of stage times, leaving out stages that ran in parallel with another stage."""
    return sum(sec for name, sec in stages if "parallel" not in name)


def valuation_columns(levels: tuple[float, ...]) -> list[str]:
    """Output columns in order: identifiers, point estimate, components, per-level intervals."""
    cols = list(BASE_COLUMNS)
    for lv in sorted(levels):
        cols += [f"{c}_{level_tag(lv)}" for c in LEVEL_COLUMNS]
    return cols + list(TAIL_COLUMNS)


def export_frame(v: Valuations, levels: tuple[float, ...]) -> pd.DataFrame:
    """The documented valuation table (missing interval columns appear as empty)."""
    f = v.frame.copy()
    f["spread_bp"] = f["spread"] * 1e4
    cols = valuation_columns(levels)
    for c in cols:
        if c not in f.columns:
            f[c] = np.nan
    out = f[cols].copy()
    out["asof"] = [str(x) for x in out["asof"]]
    out["last_obs_date"] = ["" if x is None or pd.isna(x) else str(x) for x in out["last_obs_date"]]
    return out


def _diagnostics(v: Valuations) -> dict[str, Any]:
    d = dict(v.diagnostics)
    d["outliers_stage_b"] = len(d.get("outliers_stage_b", []))
    d["outliers_confirmed"] = len(d.get("outliers_confirmed", []))
    d["curve_quote_date"] = (
        None if d.get("curve_quote_date") is None else str(d["curve_quote_date"])
    )
    return {k: json_safe(val) for k, val in d.items()}


def write_valuations(
    out_dir: Path, v: Valuations, levels: tuple[float, ...], meta: dict[str, Any]
) -> pd.DataFrame:
    """valuations.csv and valuations.json; returns the exported table."""
    table = export_frame(v, levels)
    write_csv(out_dir / "valuations.csv", table)
    records = json.loads(table.to_json(orient="records", double_precision=12))
    write_json(
        out_dir / "valuations.json",
        {
            "asof": str(v.asof),
            "method": v.method,
            "levels": sorted(levels),
            "columns": list(table.columns),
            "meta": meta,
            "diagnostics": _diagnostics(v),
            "valuations": records,
        },
    )
    return table


def data_quality_dict(report: DataQualityReport, issues: list[str] | None = None) -> dict[str, Any]:
    """Structural errors (if any), quarantined rows and removed duplicates."""
    return {
        "structural_errors": issues or [],
        "structural_error_count": len(issues or []),
        "quarantined_count": report.quarantined_count,
        "quarantined_by_reason": report.quarantined_by_reason(),
        "quarantined": [dataclasses.asdict(q) for q in report.quarantined],
        "duplicates_removed": dict(sorted(report.duplicates_removed.items())),
    }


def data_sha256(directory: Path) -> dict[str, str | None]:
    """sha256 of each contract file (None when absent) and of their concatenation by name."""
    digests: dict[str, str | None] = {}
    total = hashlib.sha256()
    for name in sorted(INPUT_FILES):
        path = directory / name
        if path.is_file():
            data = path.read_bytes()
            digests[name] = hashlib.sha256(data).hexdigest()
            total.update(name.encode() + b"\0" + data)
        else:
            digests[name] = None
    digests["all"] = total.hexdigest()
    return digests


def config_hash(cfg: EngineConfig) -> str:
    """sha256 of the engine config as sorted JSON: identifies the methodology settings."""
    text = json.dumps(json_safe(dataclasses.asdict(cfg)), sort_keys=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def valuation_headline(table: pd.DataFrame) -> dict[str, Any]:
    """Counts of bonds, grades, flags and the median 90% yield half-width."""
    flags: dict[str, int] = {}
    for s in table["flags"]:
        for f in str(s).split("|") if isinstance(s, str) and s else []:
            flags[f] = flags.get(f, 0) + 1
    grades = table["grade"].value_counts().to_dict() if "grade" in table else {}
    valued = table["spread"].notna()
    hw = table["yield_half_width_bp"].to_numpy(dtype=np.float64)
    hw = hw[np.isfinite(hw)]
    return {
        "bonds_live": len(table),
        "bonds_valued": int(valued.sum()),
        "bonds_with_interval_90": int(
            table.get("price_lo_90", pd.Series(dtype=float)).notna().sum()
        ),
        "grades": {str(k): int(v) for k, v in sorted(grades.items())},
        "flags": dict(sorted(flags.items())),
        "yield_half_width_90_bp_median": float(np.median(hw)) if len(hw) else None,
        "yield_half_width_90_bp_mean": float(np.mean(hw)) if len(hw) else None,
    }
