"""Parity tests need QuantLib; the directory is not collected if it is not installed."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
for path in (HERE, HERE.parent):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

if importlib.util.find_spec("QuantLib") is None:
    collect_ignore_glob = ["test_*.py"]
