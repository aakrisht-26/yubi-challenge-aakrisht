"""The bond math core depends only on the standard library and NumPy."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

import ivengine.bondmath

BONDMATH_DIR = Path(ivengine.bondmath.__file__).resolve().parent
ALLOWED_THIRD_PARTY = {"numpy"}
OWN_PACKAGE = "ivengine.bondmath"


def _imported_modules(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                names.append(OWN_PACKAGE)
            elif node.module is not None:
                names.append(node.module)
    return names


def test_bondmath_imports_only_stdlib_numpy_and_itself() -> None:
    files = sorted(BONDMATH_DIR.glob("*.py"))
    assert files, "no bondmath modules found"
    offenders = []
    for path in files:
        for module in _imported_modules(path):
            top = module.split(".")[0]
            if module == OWN_PACKAGE or module.startswith(OWN_PACKAGE + "."):
                continue
            if top in sys.stdlib_module_names or top in ALLOWED_THIRD_PARTY:
                continue
            offenders.append(f"{path.name}: {module}")
    assert offenders == []


def test_bondmath_does_not_import_other_ivengine_packages() -> None:
    for path in sorted(BONDMATH_DIR.glob("*.py")):
        for module in _imported_modules(path):
            if module.startswith("ivengine."):
                assert module.startswith(OWN_PACKAGE), f"{path.name}: {module}"
