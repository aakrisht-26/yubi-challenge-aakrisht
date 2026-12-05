"""tools/release_notes.py: the release body is exactly one CHANGELOG section."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
TOOL = ROOT / "tools" / "release_notes.py"

SAMPLE = """# Changelog

Intro.

## [2.0.0] - 2026-12-07

Second.

### Added

- b

## [1.0.0] - 2026-12-06

First.

[2.0.0]: https://example.invalid/compare/a...b
[1.0.0]: https://example.invalid/tree/a
"""


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("release_notes", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_section_stops_at_the_next_version_heading() -> None:
    assert _load().section(SAMPLE, "2.0.0") == "Second.\n\n### Added\n\n- b\n"


def test_last_section_stops_at_the_link_definitions() -> None:
    assert _load().section(SAMPLE, "1.0.0") == "First.\n"


def test_unknown_or_prefix_version_is_an_error_not_a_partial_match() -> None:
    mod = _load()
    for version in ("3.0.0", "2.0", "1.0.0.1"):
        with pytest.raises(KeyError):
            mod.section(SAMPLE, version)


def test_image_reference_is_appended_as_a_pull_command() -> None:
    ref = "ghcr.io/o/i@sha256:" + "0" * 64
    out = _load().notes(SAMPLE, "1.0.0", ref)
    assert out.startswith("First.\n")
    assert f"    docker pull {ref}\n" in out


def test_every_changelog_version_has_a_nonempty_section(capsys: pytest.CaptureFixture[str]) -> None:
    mod = _load()
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    versions = re.findall(r"^## \[(\d+\.\d+\.\d+)\]", text, flags=re.MULTILINE)
    assert versions
    for v in versions:
        assert mod.main([v]) == 0
        assert capsys.readouterr().out.strip()
    assert mod.main(["9.9.9"]) == 1
