"""Scalar price, yield and risk (pure Python reference path).

Yield convention (QuantLib ``Compounded`` at the bond's frequency f):

    DF_k = (1 + y/f)^(-f T_k),  dirty = sum_k c_k DF_k,  clean = dirty - accrued,

with T_k from :func:`ivengine.bondmath.cashflows.settled_flows`, c_k per 100 of face, and y > -f.
Internally the solver works in x = log1p(y/f), so DF_k = exp(-f T_k x); the map y <-> x is
strictly increasing, which keeps the bracket and the monotonicity of price intact.

Risk measures (analytic, on the dirty price P, b = 1 + y/f):

    Macaulay duration  D_mac = sum_k T_k c_k DF_k / P
    Modified duration  D_mod = D_mac / b = -(dP/dy) / P
    Convexity          C     = sum_k c_k DF_k T_k (f T_k + 1) / (f b^2) / P = (d2P/dy2) / P
    DV01               = D_mod * P * 1e-4   (price change per 100 face for a 1 bp fall in yield)
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Sequence
from dataclasses import dataclass

from ivengine.bondmath.bond import FixedRateBond
from ivengine.bondmath.cashflows import SettledFlows, settled_flows

YIELD_TOLERANCE = 1e-12
MAX_ITERATIONS = 200
MAX_EXPONENT = 700.0
INITIAL_STEP = 0.05
BASIS_POINT = 1e-4


@dataclass(frozen=True)
class RiskMeasures:
    """Price and analytic risk at one yield. Prices and DV01 are per 100 of face."""

    yield_: float
    dirty_price: float
    clean_price: float
    accrued: float
    macaulay_duration: float
    modified_duration: float
    convexity: float
    dv01: float


def _check_yield(y: float, freq: int) -> float:
    if isinstance(y, bool) or not isinstance(y, int | float) or not math.isfinite(y):
        raise ValueError(f"yield must be a finite number, got {y!r}")
    if y <= -freq:
        raise ValueError(f"yield must be > -freq ({-freq}) for compounding {freq}x/yr, got {y!r}")
    return float(y)


def _discount_exponents(flows: SettledFlows, y: float) -> list[float]:
    x = math.log1p(y / flows.freq)
    return [-flows.freq * t * x for t in flows.times]


def dirty_price_from_flows(flows: SettledFlows, y: float) -> float:
    """Dirty price per 100 of face at yield ``y``."""
    _check_yield(y, flows.freq)
    total = 0.0
    for c, arg in zip(flows.amounts, _discount_exponents(flows, y), strict=True):
        if c == 0.0:
            continue
        if arg > MAX_EXPONENT:
            raise ValueError(f"price overflows at yield {y!r}")
        total += c * math.exp(arg)
    return total


def risk_from_flows(flows: SettledFlows, y: float) -> RiskMeasures:
    """Dirty and clean price with analytic durations, convexity and DV01."""
    p = dirty_price_from_flows(flows, y)
    f = flows.freq
    b = 1.0 + y / f
    s1 = 0.0
    s2 = 0.0
    for c, t, arg in zip(flows.amounts, flows.times, _discount_exponents(flows, y), strict=True):
        if c == 0.0:
            continue
        v = c * math.exp(arg)
        s1 += t * v
        s2 += v * t * (f * t + 1.0)
    macaulay = s1 / p
    modified = macaulay / b
    convexity = s2 / (f * b * b) / p
    return RiskMeasures(
        yield_=y,
        dirty_price=p,
        clean_price=p - flows.accrued,
        accrued=flows.accrued,
        macaulay_duration=macaulay,
        modified_duration=modified,
        convexity=convexity,
        dv01=modified * p * BASIS_POINT,
    )


def dirty_price(bond: FixedRateBond, settlement: dt.date, y: float) -> float:
    """Dirty price per 100 of face at yield ``y`` for settlement on ``settlement``."""
    return dirty_price_from_flows(settled_flows(bond, settlement), y)


def clean_price(bond: FixedRateBond, settlement: dt.date, y: float) -> float:
    """Clean price per 100 of face: dirty - accrued."""
    flows = settled_flows(bond, settlement)
    return dirty_price_from_flows(flows, y) - flows.accrued


def risk_measures(bond: FixedRateBond, settlement: dt.date, y: float) -> RiskMeasures:
    """Prices and analytic risk measures at yield ``y``."""
    return risk_from_flows(settled_flows(bond, settlement), y)


# --- yield solver -------------------------------------------------------------------------------


def _log_pv_x(amounts: Sequence[float], ft: Sequence[float], x: float) -> tuple[float, float]:
    """ln P(x) and d ln P / dx for P(x) = sum c exp(-a x), a = f T, all c > 0.

    Evaluated as a log-sum-exp shifted by the largest exponent m = max(-a x), so it never
    overflows: ln P = m + ln sum c exp(-a x - m), d ln P / dx = -sum a w / sum w.
    """
    m = max(-a * x for a in ft)
    s = 0.0
    sa = 0.0
    for c, a in zip(amounts, ft, strict=True):
        w = c * math.exp(-a * x - m)
        s += w
        sa += a * w
    return m + math.log(s), -sa / s


def safeguarded_step(x_newton: float, lo: float, hi: float, step: float) -> tuple[float, float]:
    """Next iterate and next expansion step given a Newton proposal and the current bracket.

    The Newton point is kept if it lies in [lo, hi]. Otherwise: bisect if both ends are known,
    else move ``step`` beyond the known end and double the step. ``lo``/``hi`` are -inf/inf
    while unknown; a NaN proposal is never kept.
    """
    if lo <= x_newton <= hi:
        return x_newton, step
    if math.isfinite(lo) and math.isfinite(hi):
        return 0.5 * (lo + hi), step
    if math.isfinite(lo):
        return lo + step, 2.0 * step
    return hi - step, 2.0 * step


def price_floor(flows: SettledFlows) -> float:
    """Limit of the dirty price as yield -> infinity: the flows with zero discounting time.

    Any target dirty price strictly above this floor is reached by exactly one valid yield,
    provided some flow with positive time has a positive amount.
    """
    return sum(c for c, t in zip(flows.amounts, flows.times, strict=True) if t == 0.0)


def yield_from_dirty_price_flows(
    flows: SettledFlows,
    price: float,
    tol: float = YIELD_TOLERANCE,
    max_iter: int = MAX_ITERATIONS,
) -> float:
    """Solve dirty(y) = ``price``: safeguarded Newton on ln P in x = log1p(y/f), with bisection.

    Raises ``ValueError`` if no valid yield produces ``price`` or the solver does not converge.
    """
    f = flows.freq
    if isinstance(price, bool) or not isinstance(price, int | float) or not math.isfinite(price):
        raise ValueError(f"price must be a finite number, got {price!r}")
    terms = [(c, f * t) for c, t in zip(flows.amounts, flows.times, strict=True) if c != 0.0]
    if not any(c > 0.0 and a > 0.0 for c, a in terms):
        raise ValueError("price does not depend on yield: every remaining flow has zero time")
    floor = price_floor(flows)
    if price <= floor:
        raise ValueError(
            f"dirty price {price!r} is not above {floor!r}, the limit as yield -> infinity; "
            "no valid yield produces it"
        )
    amounts = [c for c, _ in terms]
    ft = [a for _, a in terms]

    # Newton on h(x) = ln P(x) - ln price. ln P is a log-sum-exp of linear functions of x, so h
    # is convex and strictly decreasing: a Newton step from any point lands on or left of the
    # root, and from the left the iterates increase monotonically to it. ln P is close to linear
    # (exactly linear for a single flow), so few steps are needed. The start is one such step
    # from x = 0, clipped to [-1, 1].
    log_price = math.log(price)
    p0 = sum(amounts)
    slope0 = sum(c * a for c, a in terms) / p0
    x = min(max((math.log(p0) - log_price) / slope0, -1.0), 1.0)
    lo = -math.inf
    hi = math.inf
    step = INITIAL_STEP
    for _ in range(max_iter):
        log_p, slope = _log_pv_x(amounts, ft, x)
        g = log_p - log_price
        if g == 0.0:
            return f * math.expm1(x)
        if g > 0.0:
            lo = x
        else:
            hi = x
        newton = x - g / slope if slope < 0.0 else math.nan
        x_new, step = safeguarded_step(newton, lo, hi, step)
        if abs(f * math.expm1(x_new) - f * math.expm1(x)) <= tol:
            return f * math.expm1(x_new)
        x = x_new
    raise ValueError(f"yield solver did not converge for price {price!r}")


def yield_from_dirty_price(
    bond: FixedRateBond, settlement: dt.date, price: float, tol: float = YIELD_TOLERANCE
) -> float:
    """Yield (compounded at the bond's frequency) that reproduces a dirty price per 100."""
    return yield_from_dirty_price_flows(settled_flows(bond, settlement), price, tol)


def yield_from_clean_price(
    bond: FixedRateBond, settlement: dt.date, price: float, tol: float = YIELD_TOLERANCE
) -> float:
    """Yield (compounded at the bond's frequency) that reproduces a clean price per 100."""
    flows = settled_flows(bond, settlement)
    if isinstance(price, bool) or not isinstance(price, int | float) or not math.isfinite(price):
        raise ValueError(f"price must be a finite number, got {price!r}")
    return yield_from_dirty_price_flows(flows, price + flows.accrued, tol)
