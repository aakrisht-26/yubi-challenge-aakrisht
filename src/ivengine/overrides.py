"""Configuration overrides from the command line: ``--set section.field=value``.

Every override is checked against the type annotation of the ``EngineConfig`` field it names
(bool, int, float, str, tuples of those, and ``X | None``), then against the value rules in
:func:`config_problems`. Unknown keys, sections given instead of fields, unparseable values and
values outside their range are reported with the key and the reason, so a mistyped key never
silently falls back to the default.

The effective configuration is listed by :func:`describe`; :func:`config_diff` gives the fields
that differ from the defaults (recorded in summary.json and the backtest's metrics.json).
"""

from __future__ import annotations

import dataclasses
import difflib
import itertools
import math
import types
import typing
from collections.abc import Iterable, Sequence
from typing import Any

from ivengine.config import EngineConfig


class ConfigOverrideError(ValueError):
    """An override that names no field, cannot be parsed or breaks a value rule."""


_TRUE = {"true", "1", "yes", "on"}
_FALSE = {"false", "0", "no", "off"}
_NONE = {"none", "null"}


def _hints(cls: type) -> dict[str, Any]:
    return typing.get_type_hints(cls)


def leaf_paths(cfg: Any = None, prefix: str = "") -> dict[str, Any]:
    """Every field path of the config (``section.field`` or ``field``) with its current value."""
    cfg = EngineConfig() if cfg is None else cfg
    out: dict[str, Any] = {}
    for f in dataclasses.fields(cfg):
        value = getattr(cfg, f.name)
        path = f"{prefix}{f.name}"
        if dataclasses.is_dataclass(value) and not isinstance(value, type):
            out.update(leaf_paths(value, path + "."))
        else:
            out[path] = value
    return out


def _field_type(path: str) -> Any:
    cls: type = EngineConfig
    parts = path.split(".")
    for i, name in enumerate(parts):
        hints = _hints(cls)
        if name not in hints:
            raise KeyError(path)
        t = hints[name]
        if i == len(parts) - 1:
            return t
        if not (isinstance(t, type) and dataclasses.is_dataclass(t)):
            raise KeyError(path)
        cls = t
    raise KeyError(path)


def _parse_scalar(text: str, t: Any, key: str) -> Any:
    s = text.strip()
    if t is bool:
        if s.lower() in _TRUE:
            return True
        if s.lower() in _FALSE:
            return False
        raise ConfigOverrideError(f"{key}: {text!r} is not a bool (use true or false)")
    if t is int:
        try:
            return int(s)
        except ValueError:
            raise ConfigOverrideError(f"{key}: {text!r} is not an integer") from None
    if t is float:
        try:
            v = float(s)
        except ValueError:
            raise ConfigOverrideError(f"{key}: {text!r} is not a number") from None
        if not math.isfinite(v):
            raise ConfigOverrideError(f"{key}: {text!r} is not a finite number")
        return v
    if t is str:
        if not s:
            raise ConfigOverrideError(f"{key}: empty text")
        return s
    raise ConfigOverrideError(f"{key}: fields of type {t} cannot be set from the command line")


def parse_value(text: str, t: Any, key: str) -> Any:
    """Parse ``text`` as a value of the annotated type ``t``."""
    origin = typing.get_origin(t)
    args = typing.get_args(t)
    if origin in (typing.Union, types.UnionType):
        inner = [a for a in args if a is not type(None)]
        if text.strip().lower() in _NONE and type(None) in args:
            return None
        if len(inner) == 1:
            return parse_value(text, inner[0], key)
        raise ConfigOverrideError(f"{key}: unsupported type {t}")
    if origin is tuple:
        item = args[0]
        body = text.strip().strip("()[]")
        parts = [p for p in (x.strip() for x in body.split(",")) if p]
        if not parts:
            raise ConfigOverrideError(f"{key}: give at least one value, comma-separated")
        return tuple(_parse_scalar(p, item, key) for p in parts)
    return _parse_scalar(text, t, key)


def _suggest(key: str, paths: Iterable[str]) -> str:
    close = difflib.get_close_matches(key, list(paths), n=3, cutoff=0.6)
    return f"; did you mean {', '.join(close)}?" if close else ""


def parse_assignment(text: str) -> tuple[str, str]:
    """Split ``key=value``; the key is a dotted field path."""
    if "=" not in text:
        raise ConfigOverrideError(f"{text!r}: expected key=value, e.g. uncertainty.aci_gamma=0.01")
    key, value = text.split("=", 1)
    key = key.strip()
    if not key:
        raise ConfigOverrideError(f"{text!r}: empty key")
    return key, value


def _replace(cfg: Any, parts: list[str], value: Any) -> Any:
    if len(parts) == 1:
        return dataclasses.replace(cfg, **{parts[0]: value})
    child = getattr(cfg, parts[0])
    return dataclasses.replace(cfg, **{parts[0]: _replace(child, parts[1:], value)})


def apply_overrides(
    assignments: Sequence[str], base: EngineConfig | None = None
) -> tuple[EngineConfig, dict[str, Any]]:
    """Apply ``key=value`` assignments to ``base`` (default: the defaults).

    Returns the new config and the parsed overrides by path. Raises ConfigOverrideError listing
    every problem.
    """
    cfg = base or EngineConfig()
    paths = leaf_paths(cfg)
    sections = {p.rsplit(".", 1)[0] for p in paths if "." in p}
    problems: list[str] = []
    parsed: dict[str, Any] = {}
    for text in assignments:
        try:
            key, raw = parse_assignment(text)
            if key in sections:
                fields = sorted(p for p in paths if p.startswith(key + "."))
                raise ConfigOverrideError(
                    f"{key} is a section, not a field; set one of: {', '.join(fields)}"
                )
            if key not in paths:
                raise ConfigOverrideError(f"unknown key {key!r}{_suggest(key, paths)}")
            parsed[key] = parse_value(raw, _field_type(key), key)
        except ConfigOverrideError as exc:
            problems.append(str(exc))
    if problems:
        raise ConfigOverrideError("; ".join(problems))
    for key, value in parsed.items():
        cfg = _replace(cfg, key.split("."), value)
    rule = config_problems(cfg)
    if rule:
        raise ConfigOverrideError("; ".join(rule))
    return cfg, parsed


def _increasing(xs: Sequence[float]) -> bool:
    return all(b > a for a, b in itertools.pairwise(xs))


def config_problems(cfg: EngineConfig) -> list[str]:
    """Value rules a config must satisfy beyond its types (an empty list means it is usable)."""
    out: list[str] = []
    for path, value in leaf_paths(cfg).items():
        name = path.rsplit(".", 1)[-1]
        if isinstance(value, bool) or value is None:
            continue
        positive = (
            name.endswith(("_days", "_rounds", "_size", "_folds", "half_life_days"))
            or (name.startswith("min_") and name != "min_return")
            or name in ("holdout_folds", "lambda_min", "lambda_max", "huber_c", "aci_gamma")
        )
        if positive and isinstance(value, (int, float)) and not value > 0:
            out.append(f"{path} must be > 0 (got {value})")
        nonneg = name.endswith("_bp") or name.startswith("kappa")
        if nonneg and isinstance(value, (int, float)) and value < 0:
            out.append(f"{path} must be >= 0 (got {value})")
    if not 0 < cfg.observations.outlier_confirm_ratio <= 1:
        out.append("observations.outlier_confirm_ratio must be in (0, 1]")
    u = cfg.uncertainty
    if not u.levels or not all(0 < x < 1 for x in u.levels):
        out.append("uncertainty.levels must be in (0, 1)")
    if not 0 < u.grade_level < 1:
        out.append("uncertainty.grade_level must be in (0, 1)")
    if not 0 < u.alpha_min < u.alpha_max < 1:
        out.append("uncertainty.alpha_min < uncertainty.alpha_max must both be in (0, 1)")
    if not 0 < u.vol_lambda < 1:
        out.append("uncertainty.vol_lambda must be in (0, 1)")
    if not 0 < u.check_alpha < 1:
        out.append("uncertainty.check_alpha must be in (0, 1)")
    if not (_increasing(u.staleness_edges) and all(e > 0 for e in u.staleness_edges)):
        out.append("uncertainty.staleness_edges must be positive and increasing")
    if not _increasing(u.grade_thresholds_bp):
        out.append("uncertainty.grade_thresholds_bp must be increasing")
    if u.calib_window_max < u.calib_window_days:
        out.append("uncertainty.calib_window_max must be >= uncertainty.calib_window_days")
    li = cfg.level_index
    if not (_increasing(li.band_edges) and all(1 <= e < 18 for e in li.band_edges)):
        out.append("level_index.band_edges must be increasing rating ordinals in 1..17")
    if not -1 < li.min_return < 0:
        out.append("level_index.min_return must be in (-1, 0)")
    r = cfg.residual
    if r.method not in ("autocov", "naive"):
        out.append("residual.method must be autocov or naive")
    if not 0 < r.rho_min <= r.rho_default <= r.rho_max < 1:
        out.append("residual: need 0 < rho_min <= rho_default <= rho_max < 1")
    if not 0 <= r.eta_share_default <= 1:
        out.append("residual.eta_share_default must be in [0, 1]")
    if not _increasing(cfg.matrix.tenor_edges):
        out.append("matrix.tenor_edges must be increasing")
    c = cfg.curve
    if not c.lambda_min < c.lambda_max:
        out.append("curve.lambda_min must be < curve.lambda_max")
    if cfg.holdout_folds < 2:
        out.append("holdout_folds must be >= 2")
    return out


def config_diff(cfg: EngineConfig, base: EngineConfig | None = None) -> dict[str, Any]:
    """Fields whose value differs from ``base`` (default: the defaults), by path."""
    ref = leaf_paths(base or EngineConfig())
    return {p: v for p, v in leaf_paths(cfg).items() if ref.get(p) != v}


def _fmt(v: Any) -> str:
    if isinstance(v, tuple):
        return ",".join(_fmt(x) for x in v)
    if v is None:
        return "none"
    if isinstance(v, bool):
        return "true" if v else "false"
    return str(v)


def describe(cfg: EngineConfig, overridden: Iterable[str] = ()) -> list[str]:
    """One line per field: ``path = value`` with the default noted when it differs."""
    marked = set(overridden)
    defaults = leaf_paths(EngineConfig())
    lines = []
    for path, value in leaf_paths(cfg).items():
        d = defaults[path]
        note = ""
        if value != d or path in marked:
            note = f"   (default {_fmt(d)}; set)"
        lines.append(f"{path} = {_fmt(value)}{note}")
    return lines
