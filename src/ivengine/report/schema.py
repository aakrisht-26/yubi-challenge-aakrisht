"""Documented structure of the JSON outputs, and a small checker (no external dependency).

A schema maps a key to its type, or to a nested schema for a dict. docs/outputs.md describes the
same keys; a test checks that every output written by ``value`` and ``demo`` matches.
"""

from __future__ import annotations

from typing import Any

Schema = dict[str, Any]

NUMBER = (int, float)
OPTIONAL_NUMBER = (int, float, type(None))

VALUATIONS_JSON: Schema = {
    "asof": str,
    "method": str,
    "levels": list,
    "columns": list,
    "meta": {"data_dir": str, "data_sha256": dict, "config_sha256": str, "method": str},
    "diagnostics": dict,
    "valuations": list,
}

DATA_QUALITY_JSON: Schema = {
    "structural_errors": list,
    "structural_error_count": int,
    "quarantined_count": int,
    "quarantined_by_reason": dict,
    "quarantined": list,
    "duplicates_removed": dict,
}

SUMMARY_JSON: Schema = {
    "asof": str,
    "method": str,
    "levels": list,
    "data_dir": str,
    "data_sha256": dict,
    "config_sha256": str,
    "ivengine_version": str,
    "valuation": {
        "bonds_live": int,
        "bonds_valued": int,
        "bonds_with_interval_90": int,
        "grades": dict,
        "flags": dict,
        "yield_half_width_90_bp_median": OPTIONAL_NUMBER,
        "yield_half_width_90_bp_mean": OPTIONAL_NUMBER,
    },
    "data_quality": dict,
    "environment": dict,
    "timings_seconds": dict,
}

DEMO_SUMMARY_EXTRA: Schema = {
    "demo": dict,
    "backtest_headline": dict,
    "backtest_accuracy": {"holdout_mae_bp": dict, "holdout_n": dict, "coverage": list},
    "quote_check": {"isin": str, "clean_price": NUMBER, "verdict": str},
}


def check(obj: Any, schema: Schema, path: str = "") -> list[str]:
    """Problems found: missing keys and wrong types (an empty list means it matches)."""
    if not isinstance(obj, dict):
        return [f"{path or '<root>'}: expected an object, got {type(obj).__name__}"]
    problems: list[str] = []
    for key, spec in schema.items():
        where = f"{path}.{key}" if path else key
        if key not in obj:
            problems.append(f"{where}: missing")
            continue
        value = obj[key]
        if isinstance(spec, dict):
            problems += check(value, spec, where)
        elif not isinstance(value, spec) or (spec is int and isinstance(value, bool)):
            problems.append(f"{where}: expected {spec}, got {type(value).__name__}")
    return problems
