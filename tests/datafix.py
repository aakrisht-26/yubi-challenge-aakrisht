"""Helpers for data tests: copy the tiny fixture and edit its CSV files."""

from __future__ import annotations

import shutil
from pathlib import Path

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "tiny_market"


def copy_fixture(dest: Path) -> Path:
    target = dest / "market"
    shutil.copytree(FIXTURE, target)
    return target


def read_lines(root: Path, name: str) -> list[str]:
    return (root / name).read_text(encoding="utf-8").splitlines()


def write_lines(root: Path, name: str, lines: list[str]) -> None:
    (root / name).write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def replace_cell(root: Path, name: str, row: int, column: str, value: str) -> None:
    """Set one cell; ``row`` is the CSV line number (header = 1)."""
    lines = read_lines(root, name)
    header = lines[0].split(",")
    cells = lines[row - 1].split(",")
    cells[header.index(column)] = value
    lines[row - 1] = ",".join(cells)
    write_lines(root, name, lines)


def append_row(root: Path, name: str, row: str) -> None:
    write_lines(root, name, [*read_lines(root, name), row])
