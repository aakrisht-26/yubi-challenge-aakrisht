"""Vectorized price, yield and risk on padded flow matrices.

Input layout: ``n`` bonds by ``m = max number of remaining flows``. Row i holds bond i's remaining
payments per 100 of face (``amounts``), their discounting times in years (``times``) and a boolean
``mask`` that is true for real flows and false for padding. Padding never contributes.

Evaluation layout: padded matrices are mostly padding when tenors and frequencies are mixed (a
30-year monthly bond sets m = 360 for every row), so the kernels work on the compressed list of
real, non-zero flows in row-major order and reduce per bond with ``np.bincount``. That also adds
each bond's terms in the same order as the scalar loop.

The formulas, solver and safeguards are the same as in :mod:`ivengine.bondmath.pricing`; this
module evaluates them with NumPy across all bonds at once and agrees with the scalar path to
1e-12. Invalid inputs do not raise here: they produce NaN and a status code.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Sequence
from dataclasses import dataclass
from functools import cached_property

import numpy as np
from numpy.typing import NDArray

from ivengine.bondmath.bond import FixedRateBond
from ivengine.bondmath.cashflows import SettledFlows, settled_flows
from ivengine.bondmath.pricing import (
    BASIS_POINT,
    INITIAL_STEP,
    MAX_EXPONENT,
    MAX_ITERATIONS,
    YIELD_TOLERANCE,
)

FloatArray = NDArray[np.float64]
BoolArray = NDArray[np.bool_]
IntArray = NDArray[np.int64]

STATUS_OK = 0
STATUS_OUT_OF_RANGE = 1
STATUS_NOT_CONVERGED = 2


@dataclass(frozen=True)
class _Flat:
    """Real, non-zero flows in row-major order."""

    rows: IntArray  # bond index of each flow
    amounts: FloatArray
    times: FloatArray
    ft: FloatArray  # f * T
    ft_max: FloatArray  # (n,) per-bond max of f * T (0 for bonds without flows)
    ft_min: FloatArray  # (n,) per-bond min of f * T


@dataclass(frozen=True)
class FlowMatrix:
    """Padded cash-flow arrays for a batch of (bond, settlement) pairs."""

    amounts: FloatArray  # (n, m), per 100 face
    times: FloatArray  # (n, m), years
    mask: BoolArray  # (n, m), true for real flows
    freq: IntArray  # (n,)
    accrued: FloatArray  # (n,), per 100 face

    def __post_init__(self) -> None:
        if self.amounts.ndim != 2:
            raise ValueError("amounts must be a 2-D (n, m) array")
        n, m = self.amounts.shape
        if self.times.shape != (n, m) or self.mask.shape != (n, m):
            raise ValueError("amounts, times and mask must have the same (n, m) shape")
        if self.freq.shape != (n,) or self.accrued.shape != (n,):
            raise ValueError("freq and accrued must have shape (n,)")

    @property
    def size(self) -> int:
        return int(self.amounts.shape[0])

    @classmethod
    def from_flows(cls, flows: Sequence[SettledFlows]) -> FlowMatrix:
        """Pad a sequence of scalar flow sets into matrices."""
        n = len(flows)
        m = max((len(f.amounts) for f in flows), default=0)
        amounts = np.zeros((n, m))
        times = np.zeros((n, m))
        mask = np.zeros((n, m), dtype=bool)
        for i, f in enumerate(flows):
            k = len(f.amounts)
            amounts[i, :k] = f.amounts
            times[i, :k] = f.times
            mask[i, :k] = True
        freq = np.array([f.freq for f in flows], dtype=np.int64)
        accrued = np.array([f.accrued for f in flows], dtype=np.float64)
        return cls(amounts, times, mask, freq, accrued)

    @classmethod
    def from_bonds(
        cls, bonds: Sequence[FixedRateBond], settlements: Sequence[dt.date]
    ) -> FlowMatrix:
        """Build the matrices for bond i settled on settlements[i]."""
        if len(bonds) != len(settlements):
            raise ValueError("bonds and settlements must have the same length")
        flows = [settled_flows(b, s) for b, s in zip(bonds, settlements, strict=True)]
        return cls.from_flows(flows)

    @cached_property
    def flat(self) -> _Flat:
        keep = self.mask & (self.amounts != 0.0)
        rows, _ = np.nonzero(keep)
        times = self.times[keep]
        ft = times * self.freq[rows]
        ft_max = np.zeros(self.size)
        ft_min = np.zeros(self.size)
        if rows.size:
            starts = np.flatnonzero(np.r_[True, rows[1:] != rows[:-1]])
            present = rows[starts]
            ft_max[present] = np.maximum.reduceat(ft, starts)
            ft_min[present] = np.minimum.reduceat(ft, starts)
        return _Flat(
            rows=rows.astype(np.int64),
            amounts=self.amounts[keep],
            times=times,
            ft=ft,
            ft_max=ft_max,
            ft_min=ft_min,
        )

    def row_sum(self, rows: IntArray, values: FloatArray) -> FloatArray:
        out: FloatArray = np.bincount(rows, weights=values, minlength=self.size)
        return out


@dataclass(frozen=True)
class BatchRisk:
    """Vectorized counterpart of :class:`ivengine.bondmath.pricing.RiskMeasures`."""

    dirty_price: FloatArray
    clean_price: FloatArray
    accrued: FloatArray
    macaulay_duration: FloatArray
    modified_duration: FloatArray
    convexity: FloatArray
    dv01: FloatArray


@dataclass(frozen=True)
class BatchYieldResult:
    """Solved yields (NaN where ``status != STATUS_OK``), per-bond status codes and the number of
    solver iterations the slowest bond needed."""

    yields: FloatArray
    status: NDArray[np.int8]
    iterations: int


def _check_yields(fm: FlowMatrix, yields: FloatArray) -> tuple[FloatArray, BoolArray]:
    y = np.asarray(yields, dtype=np.float64)
    if y.shape != (fm.size,):
        raise ValueError(f"yields must have shape ({fm.size},), got {y.shape}")
    with np.errstate(invalid="ignore"):
        valid: BoolArray = np.isfinite(y) & (y > -fm.freq)
    return y, valid


def _discounted(fm: FlowMatrix, y: FloatArray, valid: BoolArray) -> tuple[FloatArray, BoolArray]:
    """Per-flow c_k DF_k on the flat layout and a per-bond ok mask (valid yield, no overflow)."""
    flat = fm.flat
    with np.errstate(invalid="ignore", divide="ignore", over="ignore"):
        x = np.log1p(np.where(valid, y, 0.0) / fm.freq)
        args = -flat.ft * x[flat.rows]
        values = flat.amounts * np.exp(args)
    overflow = fm.row_sum(flat.rows, (args > MAX_EXPONENT).astype(np.float64)) > 0.0
    return values, valid & ~overflow


def batch_dirty_price(fm: FlowMatrix, yields: FloatArray) -> FloatArray:
    """Dirty prices per 100 of face; NaN for invalid yields or overflow."""
    y, valid = _check_yields(fm, yields)
    values, ok = _discounted(fm, y, valid)
    out: FloatArray = np.where(ok, fm.row_sum(fm.flat.rows, values), np.nan)
    return out


def batch_clean_price(fm: FlowMatrix, yields: FloatArray) -> FloatArray:
    """Clean prices per 100 of face: dirty - accrued."""
    out: FloatArray = batch_dirty_price(fm, yields) - fm.accrued
    return out


def batch_risk(fm: FlowMatrix, yields: FloatArray) -> BatchRisk:
    """Prices and analytic risk for every bond (same formulas as the scalar path)."""
    y, valid = _check_yields(fm, yields)
    values, ok = _discounted(fm, y, valid)
    flat = fm.flat
    p = np.where(ok, fm.row_sum(flat.rows, values), np.nan)
    s1 = fm.row_sum(flat.rows, flat.times * values)
    s2 = fm.row_sum(flat.rows, values * flat.times * (flat.ft + 1.0))
    with np.errstate(invalid="ignore", divide="ignore"):
        b = 1.0 + y / fm.freq
        macaulay = s1 / p
        modified = macaulay / b
        convexity = s2 / (fm.freq * b * b) / p
    return BatchRisk(
        dirty_price=p,
        clean_price=p - fm.accrued,
        accrued=fm.accrued.copy(),
        macaulay_duration=macaulay,
        modified_duration=modified,
        convexity=convexity,
        dv01=modified * p * BASIS_POINT,
    )


class _LogEvaluator:
    """ln P(x) and d ln P / dx per bond for a subset of bonds, P(x) = sum c exp(-a x), a = f T.

    Log-sum-exp shifted by each bond's largest exponent m = max(-a x), which is -x * max(a) for
    x < 0 and -x * min(a) otherwise, so nothing overflows (same as the scalar ``_log_pv_x``).
    """

    def __init__(self, fm: FlowMatrix) -> None:
        self.n = fm.size
        self.flat = fm.flat

    def __call__(self, active: IntArray, x: FloatArray) -> tuple[FloatArray, FloatArray]:
        """Values for bonds ``active`` at ``x[active]``; arrays aligned with ``active``."""
        n = self.n
        flat = self.flat
        if active.size == n:
            rows, ft, amounts = flat.rows, flat.ft, flat.amounts
        else:
            row_active = np.zeros(n, dtype=bool)
            row_active[active] = True
            sel = row_active[flat.rows]
            rows, ft, amounts = flat.rows[sel], flat.ft[sel], flat.amounts[sel]
        shift = np.where(x < 0.0, -x * flat.ft_max, -x * flat.ft_min)
        w = amounts * np.exp(-ft * x[rows] - shift[rows])
        s = np.bincount(rows, weights=w, minlength=n)[active]
        sa = np.bincount(rows, weights=ft * w, minlength=n)[active]
        log_p: FloatArray = shift[active] + np.log(s)
        slope: FloatArray = -sa / s
        return log_p, slope


def batch_yield(
    fm: FlowMatrix,
    prices: FloatArray,
    clean: bool = True,
    tol: float = YIELD_TOLERANCE,
    max_iter: int = MAX_ITERATIONS,
) -> BatchYieldResult:
    """Solve price(y) = ``prices`` for every bond (vectorized safeguarded Newton + bisection).

    ``clean`` selects whether ``prices`` are clean (default) or dirty, per 100 of face.
    Bonds whose price no valid yield can produce get status ``STATUS_OUT_OF_RANGE``; bonds that
    do not converge within ``max_iter`` iterations get ``STATUS_NOT_CONVERGED``.
    """
    n = fm.size
    price_in = np.asarray(prices, dtype=np.float64)
    if price_in.shape != (n,):
        raise ValueError(f"prices must have shape ({n},), got {price_in.shape}")
    target = price_in + fm.accrued if clean else price_in.copy()
    flat = fm.flat
    log_pv = _LogEvaluator(fm)
    f = fm.freq.astype(np.float64)

    status = np.full(n, STATUS_NOT_CONVERGED, dtype=np.int8)
    zero_time = flat.ft == 0.0
    sensitive = fm.row_sum(flat.rows, ((flat.amounts > 0.0) & ~zero_time).astype(np.float64)) > 0
    floor = fm.row_sum(flat.rows, np.where(zero_time, flat.amounts, 0.0))
    with np.errstate(invalid="ignore"):
        in_range = np.isfinite(target) & sensitive & (target > floor)
    status[~in_range] = STATUS_OUT_OF_RANGE

    # Same algorithm as the scalar solver: Newton on ln P(x) - ln target from a one-step guess,
    # with an open-ended bracket that expands by doubling steps until both ends are known.
    lo = np.full(n, -np.inf)
    hi = np.full(n, np.inf)
    step = np.full(n, INITIAL_STEP)
    result_x = np.full(n, np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        log_target = np.log(target)
        p0 = fm.row_sum(flat.rows, flat.amounts)
        slope0 = fm.row_sum(flat.rows, flat.amounts * flat.ft) / p0
        x = np.where(in_range, np.clip((np.log(p0) - log_target) / slope0, -1.0, 1.0), 0.0)

    active = np.flatnonzero(in_range)
    iterations = 0
    for it in range(max_iter):
        if active.size == 0:
            break
        iterations = it + 1
        xa = x[active]
        log_p, slope = log_pv(active, x)
        g = log_p - log_target[active]
        exact = g == 0.0
        above = g > 0.0
        lo_a = np.where(above, xa, lo[active])
        hi_a = np.where(above | exact, hi[active], xa)
        lo[active] = lo_a
        hi[active] = hi_a
        with np.errstate(divide="ignore", invalid="ignore"):
            newton = np.where(slope < 0.0, xa - g / slope, np.nan)
        inside = (lo_a <= newton) & (newton <= hi_a)
        lo_known = np.isfinite(lo_a)
        hi_known = np.isfinite(hi_a)
        step_a = step[active]
        with np.errstate(invalid="ignore"):  # inf - inf in branches np.where discards
            x_new = np.where(
                inside,
                newton,
                np.where(
                    lo_known & hi_known,
                    0.5 * (lo_a + hi_a),
                    np.where(lo_known, lo_a + step_a, hi_a - step_a),
                ),
            )
        step[active] = np.where(~inside & ~(lo_known & hi_known), 2.0 * step_a, step_a)
        fa = f[active]
        with np.errstate(over="ignore", invalid="ignore"):
            conv = np.abs(fa * np.expm1(x_new) - fa * np.expm1(xa)) <= tol
        result_x[active[exact]] = xa[exact]
        done_conv = conv & ~exact
        result_x[active[done_conv]] = x_new[done_conv]
        stop = exact | conv
        status[active[stop]] = STATUS_OK
        x[active] = x_new
        active = active[~stop]

    yields = np.where(status == STATUS_OK, f * np.expm1(result_x), np.nan)
    return BatchYieldResult(yields=yields, status=status, iterations=iterations)
