"""Bond math core: day counts, schedules, cash flows, price/yield and analytic risk.

Pure functions on ``datetime.date`` and floats (scalar path) or NumPy arrays (batch path).
This package imports only the standard library and NumPy. Conventions are documented in
``docs/conventions.md``.
"""

from ivengine.bondmath.batch import (
    STATUS_NOT_CONVERGED,
    STATUS_OK,
    STATUS_OUT_OF_RANGE,
    BatchRisk,
    BatchYieldResult,
    FlowMatrix,
    batch_clean_price,
    batch_dirty_price,
    batch_risk,
    batch_yield,
)
from ivengine.bondmath.bond import CouponPeriod, FixedRateBond
from ivengine.bondmath.cashflows import SettledFlows, accrued_interest, settled_flows
from ivengine.bondmath.daycount import DayCount, year_fraction
from ivengine.bondmath.pricing import (
    RiskMeasures,
    clean_price,
    dirty_price,
    risk_measures,
    yield_from_clean_price,
    yield_from_dirty_price,
)
from ivengine.bondmath.rates import effective_annual_yield, yield_from_effective_annual
from ivengine.bondmath.schedule import generate_schedule

__all__ = [
    "STATUS_NOT_CONVERGED",
    "STATUS_OK",
    "STATUS_OUT_OF_RANGE",
    "BatchRisk",
    "BatchYieldResult",
    "CouponPeriod",
    "DayCount",
    "FixedRateBond",
    "FlowMatrix",
    "RiskMeasures",
    "SettledFlows",
    "accrued_interest",
    "batch_clean_price",
    "batch_dirty_price",
    "batch_risk",
    "batch_yield",
    "clean_price",
    "dirty_price",
    "effective_annual_yield",
    "generate_schedule",
    "risk_measures",
    "settled_flows",
    "year_fraction",
    "yield_from_clean_price",
    "yield_from_dirty_price",
    "yield_from_effective_annual",
]
