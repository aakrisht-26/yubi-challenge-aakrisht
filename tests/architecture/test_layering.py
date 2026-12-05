"""Package layering: the engine side never imports the simulator, and only the simulator
(which writes it) and the backtest (which reads it) refer to the ground-truth folder."""

from __future__ import annotations

import ast
from pathlib import Path

import ivengine

SRC = Path(ivengine.__file__).resolve().parent
ENGINE_SIDE = (
    "bondmath",
    "curves",
    "data",
    "models",
    "uncertainty",
    "engine",
    "config",
    "flags",
    "overrides",
    "explain",
)
TRUTH_ALLOWED = ("sim", "backtest")
TRUTH_NAMES = {"truth", "fair_values.csv", "curve_params.csv", "events.csv"}


def _modules(package: str) -> list[Path]:
    root = SRC / package
    if root.is_dir():
        return sorted(root.rglob("*.py"))
    single = SRC / f"{package}.py"
    return [single] if single.is_file() else []


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    package = ".".join(path.relative_to(SRC.parent).with_suffix("").parts[:-1])
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = package.split(".")[: len(package.split(".")) - node.level + 1]
                names.append(".".join([*base, node.module] if node.module else base))
            elif node.module:
                names.append(node.module)
    return names


def test_engine_side_packages_exist_where_expected() -> None:
    assert _modules("bondmath") and _modules("data") and _modules("sim")


def test_engine_side_never_imports_sim() -> None:
    offenders = [
        f"{path.relative_to(SRC)}: {name}"
        for package in ENGINE_SIDE
        for path in _modules(package)
        for name in _imports(path)
        if name == "ivengine.sim" or name.startswith("ivengine.sim.")
    ]
    assert offenders == []


def _mentions_truth(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            text = node.value.strip().lower()
            if text in TRUTH_NAMES or "truth/" in text or "truth\\" in text:
                hits.append(f"{path.relative_to(SRC)}:{node.lineno}: {node.value!r}")
    return hits


def test_only_sim_and_backtest_refer_to_the_truth_folder() -> None:
    offenders: list[str] = []
    for path in sorted(SRC.rglob("*.py")):
        top = path.relative_to(SRC).parts[0].removesuffix(".py")
        if top in TRUTH_ALLOWED:
            continue
        offenders += _mentions_truth(path)
    assert offenders == []


def test_truth_scan_detects_a_reference() -> None:
    probe = SRC / "sim" / "writer.py"
    assert _mentions_truth(probe), "the scanner should see the writer's truth paths"
