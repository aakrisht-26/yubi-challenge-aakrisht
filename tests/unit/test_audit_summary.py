"""tools/audit_summary.py: the supply-chain job summary lists every advisory and never fails."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from types import ModuleType

TOOL = Path(__file__).resolve().parents[2] / "tools" / "audit_summary.py"


def _load() -> ModuleType:
    spec = importlib.util.spec_from_file_location("audit_summary", TOOL)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _write(directory: Path, name: str, report: object, code: int, components: int) -> None:
    (directory / f"audit-{name}.json").write_text(json.dumps(report), encoding="utf-8")
    (directory / f"audit-{name}.exit").write_text(f"{code}\n", encoding="utf-8")
    sbom = {"bomFormat": "CycloneDX", "components": [{"name": str(i)} for i in range(components)]}
    (directory / f"sbom-{name}.cdx.json").write_text(json.dumps(sbom), encoding="utf-8")


def test_summary_lists_each_advisory_with_its_fix_and_warns(tmp_path: Path) -> None:
    clean = {"dependencies": [{"name": "numpy", "version": "2.5.5", "vulns": []}]}
    vulnerable = {
        "dependencies": [
            {"name": "numpy", "version": "2.5.5", "vulns": []},
            {
                "name": "examplepkg",
                "version": "1.0",
                "vulns": [
                    {"id": "PYSEC-0000-1", "aliases": ["CVE-0000-1"], "fix_versions": ["1.1"]}
                ],
            },
        ]
    }
    _write(tmp_path, "runtime", clean, 0, 3)
    _write(tmp_path, "all", vulnerable, 1, 24)
    text, warnings = _load().summarize(tmp_path)
    assert "| runtime | 1 | 0 | 0 | 3 | exit 0 |" in text
    assert "| all | 2 | 1 | 1 | 24 | exit 1 |" in text
    assert "| all | examplepkg | 1.0 | PYSEC-0000-1 | CVE-0000-1 | 1.1 |" in text
    assert len(warnings) == 1 and "all set" in warnings[0]


def test_missing_or_broken_report_is_reported_not_raised(tmp_path: Path) -> None:
    (tmp_path / "audit-runtime.json").write_text("{not json", encoding="utf-8")
    (tmp_path / "audit-runtime.exit").write_text("1\n", encoding="utf-8")
    text, warnings = _load().summarize(tmp_path)
    assert "| runtime | - | - | - | not written | no report (exit 1) |" in text
    assert "| all | - | - | - | not written | no report (exit missing) |" in text
    assert len(warnings) == 2


def test_main_always_exits_zero(tmp_path: Path, capsys: object) -> None:
    assert _load().main(["audit_summary.py", str(tmp_path)]) == 0
