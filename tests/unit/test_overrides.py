"""--set overrides: typed parsing, clear errors for unknown or mistyped keys, recorded overrides."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ivengine import cli
from ivengine.config import EngineConfig
from ivengine.overrides import (
    ConfigOverrideError,
    apply_overrides,
    config_diff,
    config_problems,
    describe,
    leaf_paths,
)

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "tiny_market"


def test_defaults_satisfy_every_value_rule() -> None:
    assert config_problems(EngineConfig()) == []


def test_valid_overrides_are_parsed_with_the_field_types() -> None:
    cfg, parsed = apply_overrides(
        [
            "uncertainty.aci_gamma=0.01",
            "surface.lookback_days=40",
            "residual.enabled=false",
            "uncertainty.levels=0.5,0.9,0.99",
            "level_index.kappa_band=12",
            "residual.method=naive",
            "holdout_folds=4",
        ]
    )
    assert cfg.uncertainty.aci_gamma == 0.01
    assert cfg.surface.lookback_days == 40 and isinstance(cfg.surface.lookback_days, int)
    assert cfg.residual.enabled is False
    assert cfg.uncertainty.levels == (0.5, 0.9, 0.99)
    assert cfg.level_index.kappa_band == 12.0
    assert cfg.residual.method == "naive"
    assert cfg.holdout_folds == 4
    assert set(parsed) == set(config_diff(cfg))
    # Everything else keeps its default.
    others = {k: v for k, v in leaf_paths(cfg).items() if k not in parsed}
    assert others == {k: v for k, v in leaf_paths(EngineConfig()).items() if k not in parsed}


def test_optional_field_accepts_none() -> None:
    cfg, _ = apply_overrides(["level_index.kappa_band=7", "level_index.kappa_band=none"])
    assert cfg.level_index.kappa_band is None


@pytest.mark.parametrize(
    ("assignment", "message"),
    [
        ("uncertainty.aci_gama=0.01", "did you mean uncertainty.aci_gamma"),
        ("nonsense.key=1", "unknown key 'nonsense.key'"),
        ("uncertainty=1", "is a section, not a field"),
        ("uncertainty.aci_gamma=abc", "is not a number"),
        ("uncertainty.aci_gamma=inf", "is not a finite number"),
        ("surface.lookback_days=2.5", "is not an integer"),
        ("residual.enabled=maybe", "is not a bool"),
        ("uncertainty.levels=0.5,1.5", "uncertainty.levels must be in (0, 1)"),
        ("uncertainty.vol_lambda=1", "vol_lambda must be in (0, 1)"),
        ("surface.lookback_days=0", "surface.lookback_days must be > 0"),
        ("residual.method=garch", "residual.method must be autocov or naive"),
        ("uncertainty.aci_gamma", "expected key=value"),
        ("=3", "empty key"),
    ],
)
def test_unknown_or_mistyped_keys_raise_a_clear_error(assignment: str, message: str) -> None:
    with pytest.raises(ConfigOverrideError) as exc:
        apply_overrides([assignment])
    assert message in str(exc.value)


def test_every_problem_is_reported_together() -> None:
    with pytest.raises(ConfigOverrideError) as exc:
        apply_overrides(["a.b=1", "uncertainty.aci_gamma=x"])
    assert "unknown key 'a.b'" in str(exc.value) and "is not a number" in str(exc.value)


def test_describe_lists_every_field_and_marks_the_changed_ones() -> None:
    cfg, parsed = apply_overrides(["uncertainty.aci_gamma=0.01"])
    lines = describe(cfg, parsed)
    assert len(lines) == len(leaf_paths())
    hit = [x for x in lines if x.startswith("uncertainty.aci_gamma =")]
    assert hit == ["uncertainty.aci_gamma = 0.01   (default 0.005; set)"]
    assert "uncertainty.vol_lambda = 0.94" in lines


def test_cli_value_records_the_overrides_in_summary_json(tmp_path: Path) -> None:
    code = cli.main(
        [
            "value",
            "--data",
            str(FIXTURE),
            "--asof",
            "2025-02-18",
            "--out",
            str(tmp_path),
            "--set",
            "uncertainty.aci_gamma=0.01",
            "--set",
            "surface.lookback_days=40",
        ]
    )
    assert code == 0
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["config_overrides"] == {
        "surface.lookback_days": 40,
        "uncertainty.aci_gamma": 0.01,
    }


def test_cli_value_without_overrides_records_an_empty_set(tmp_path: Path) -> None:
    args = ["value", "--data", str(FIXTURE), "--asof", "2025-02-18", "--out", str(tmp_path)]
    assert cli.main(args) == 0
    summary = json.loads((tmp_path / "summary.json").read_text(encoding="utf-8"))
    assert summary["config_overrides"] == {}


@pytest.mark.parametrize("command", ["value", "check-quote", "demo", "backtest", "config"])
def test_cli_rejects_an_unknown_key_with_exit_2(
    command: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    argv = {
        "value": ["value", "--data", str(FIXTURE), "--asof", "2025-02-18", "--out", str(tmp_path)],
        "check-quote": [
            "check-quote",
            "--data",
            str(FIXTURE),
            "--asof",
            "2025-02-18",
            "--isin",
            "INE001A07011",
            "--price",
            "100",
        ],
        "demo": ["demo", "--out", str(tmp_path)],
        "backtest": ["backtest", "--out", str(tmp_path)],
        "config": ["config", "show"],
    }[command]
    assert cli.main([*argv, "--set", "uncertainty.aci_gama=0.01"]) == 2
    err = capsys.readouterr().err
    assert "unknown key 'uncertainty.aci_gama'" in err and "uncertainty.aci_gamma" in err


def test_cli_config_show_json_reports_the_overrides(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["config", "show", "--json", "--set", "holdout_folds=4"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["overrides"] == {"holdout_folds": 4}
    assert doc["config"]["holdout_folds"] == 4
    assert doc["config"]["uncertainty"]["aci_gamma"] == 0.005


def test_cli_check_quote_with_the_uncertainty_layer_off_is_unavailable(
    capsys: pytest.CaptureFixture[str],
) -> None:
    argv = ["check-quote", "--data", str(FIXTURE), "--asof", "2025-02-18"]
    argv += ["--isin", "INE001A07011", "--price", "101", "--set", "uncertainty.enabled=false"]
    assert cli.main(argv) == 0
    out = capsys.readouterr().out
    assert "verdict: unavailable" in out and "p-value nan" in out
