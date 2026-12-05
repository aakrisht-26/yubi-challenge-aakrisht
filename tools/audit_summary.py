"""Summarize pip-audit JSON reports and CycloneDX SBOMs as Markdown for the CI job summary.

    python tools/audit_summary.py DIR

DIR holds, per dependency set S (``runtime``, ``all``): ``audit-S.json`` (``pip-audit --format
json``), ``audit-S.exit`` (its exit code) and ``sbom-S.cdx.json``. The Markdown goes to stdout.
For each set without a readable report, and for each set with known vulnerabilities, a GitHub
``::warning::`` line goes to stderr. The script always exits 0: the supply-chain job reports and
never fails the build (README, "Supply-chain checks").
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

SETS = ("runtime", "all")


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def summarize(directory: Path) -> tuple[str, list[str]]:
    """Return the Markdown summary and the warning lines for the reports in ``directory``."""
    rows: list[str] = []
    findings: list[str] = []
    warnings: list[str] = []
    for name in SETS:
        exit_file = directory / f"audit-{name}.exit"
        code = exit_file.read_text(encoding="utf-8").strip() if exit_file.is_file() else "missing"
        sbom = _read_json(directory / f"sbom-{name}.cdx.json")
        components = (
            str(len(sbom.get("components", []))) if isinstance(sbom, dict) else "not written"
        )
        report = _read_json(directory / f"audit-{name}.json")
        deps = report.get("dependencies") if isinstance(report, dict) else None
        if not isinstance(deps, list):
            rows.append(f"| {name} | - | - | - | {components} | no report (exit {code}) |")
            warnings.append(f"::warning::pip-audit produced no report for the {name} set")
            continue
        vulnerable = [d for d in deps if d.get("vulns")]
        advisories = sum(len(d["vulns"]) for d in vulnerable)
        rows.append(
            f"| {name} | {len(deps)} | {len(vulnerable)} | {advisories} | {components} "
            f"| exit {code} |"
        )
        for d in vulnerable:
            for v in d["vulns"]:
                aliases = ", ".join(v.get("aliases") or []) or "-"
                fixes = ", ".join(v.get("fix_versions") or []) or "none listed"
                findings.append(
                    f"| {name} | {d['name']} | {d['version']} | {v.get('id', '?')} "
                    f"| {aliases} | {fixes} |"
                )
        if vulnerable:
            warnings.append(
                f"::warning::pip-audit found {advisories} advisories in {len(vulnerable)} "
                f"packages of the {name} set (report only)"
            )
    lines = [
        "### supply chain (report only, never fails the build)",
        "",
        "| set | packages audited | vulnerable packages | advisories | SBOM components "
        "| pip-audit |",
        "| --- | --- | --- | --- | --- | --- |",
        *rows,
        "",
    ]
    if findings:
        lines += [
            "| set | package | version | advisory | aliases | fixed in |",
            "| --- | --- | --- | --- | --- | --- |",
            *findings,
        ]
    else:
        lines.append("No known vulnerabilities in the audited sets.")
    return "\n".join(lines) + "\n", warnings


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    text, warnings = summarize(Path(argv[1]))
    sys.stdout.write(text)
    for w in warnings:
        print(w, file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
