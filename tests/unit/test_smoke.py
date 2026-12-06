"""Smoke tests for the package and the CLI contract."""

from __future__ import annotations

import subprocess
import sys

import pytest

import ivengine
from ivengine import cli

COMMANDS = [
    "validate",
    "value",
    "check-quote",
    "explain",
    "serve",
    "demo",
    "simulate",
    "backtest",
    "generalize",
    "config",
    "bench",
]


def test_package_imports_and_exposes_version() -> None:
    assert isinstance(ivengine.__version__, str)
    assert ivengine.__version__ == "1.2.1"


def test_help_lists_every_command_and_the_exit_codes(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    out = capsys.readouterr().out
    for c in COMMANDS:
        assert c in out
    assert "3 data validation error" in out and "4 runtime error" in out


@pytest.mark.parametrize("command", COMMANDS)
def test_every_command_has_help_with_an_example(
    command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main([command, "--help"])
    assert exc.value.code == 0
    assert "example" in capsys.readouterr().out


def test_version_flag_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert ivengine.__version__ in capsys.readouterr().out


def test_missing_subcommand_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2


def test_missing_required_argument_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["value", "--data", "x"])
    assert exc.value.code == 2


def test_module_entry_point_runs_in_a_subprocess() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "ivengine.cli", "--version"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert ivengine.__version__ in result.stdout
