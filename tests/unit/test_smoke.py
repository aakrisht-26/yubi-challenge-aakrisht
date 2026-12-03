"""Smoke tests for the package scaffold and the CLI contract."""

from __future__ import annotations

import subprocess
import sys

import pytest

import ivengine
from ivengine import cli

UNIMPLEMENTED = ["value", "backtest", "simulate", "bench"]


def test_package_imports_and_exposes_version() -> None:
    assert isinstance(ivengine.__version__, str)
    assert ivengine.__version__ == "0.1.0"


def test_help_exits_zero(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--help"])
    assert exc.value.code == 0
    assert "demo" in capsys.readouterr().out


def test_version_flag_prints_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main(["--version"])
    assert exc.value.code == 0
    assert ivengine.__version__ in capsys.readouterr().out


def test_demo_exits_zero_and_reports_scaffold_ok(capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["demo"]) == 0
    assert "scaffold ok" in capsys.readouterr().out


@pytest.mark.parametrize("command", UNIMPLEMENTED)
def test_unimplemented_subcommands_exit_two(
    command: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert cli.main([command]) == 2
    assert "not implemented yet" in capsys.readouterr().err


def test_missing_subcommand_is_a_usage_error() -> None:
    with pytest.raises(SystemExit) as exc:
        cli.main([])
    assert exc.value.code == 2


def test_module_entry_point_runs_demo_in_subprocess() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "ivengine.cli", "demo"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
    assert "scaffold ok" in result.stdout
