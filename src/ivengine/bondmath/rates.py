"""Yield compounding conversions.

A yield y compounded f times per year and its effective annual yield (EAY) satisfy
(1 + y/f)^f = 1 + eay. Valid inputs: y > -f and eay > -1.
"""

from __future__ import annotations

import math

from ivengine.bondmath.schedule import validate_frequency


def effective_annual_yield(y: float, freq: int) -> float:
    """eay = (1 + y/f)^f - 1, computed as expm1(f * log1p(y/f))."""
    validate_frequency(freq)
    if not math.isfinite(y) or y <= -freq:
        raise ValueError(f"yield must be finite and > -freq ({-freq}), got {y!r}")
    return math.expm1(freq * math.log1p(y / freq))


def yield_from_effective_annual(eay: float, freq: int) -> float:
    """Inverse of :func:`effective_annual_yield`: y = f * ((1 + eay)^(1/f) - 1)."""
    validate_frequency(freq)
    if not math.isfinite(eay) or eay <= -1.0:
        raise ValueError(f"effective annual yield must be finite and > -1, got {eay!r}")
    return freq * math.expm1(math.log1p(eay) / freq)
