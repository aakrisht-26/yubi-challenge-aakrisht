"""Run IVE and QuantLib side by side on seeded random bonds and collect absolute errors."""

from __future__ import annotations

import calendar
import datetime as dt
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np
import qlref

from bondgen import DAY_COUNTS, Case, random_cases
from ivengine.bondmath import (
    DayCount,
    FixedRateBond,
    accrued_interest,
    clean_price,
    risk_measures,
    yield_from_clean_price,
)
from ivengine.bondmath.cashflows import settled_flows
from ivengine.bondmath.pricing import price_floor
from ivengine.bondmath.schedule import is_month_end, shift_months, uses_eom

METRICS = ("schedule", "accrued", "clean_price", "yield", "modified_duration", "convexity")


@dataclass
class ParityReport:
    errors: dict[tuple[str, str], list[float]] = field(default_factory=lambda: defaultdict(list))
    insensitive: int = 0
    total: int = 0

    def max_error(self, convention: str, metric: str) -> float:
        values = self.errors.get((convention, metric), [])
        return max(values, default=0.0)

    def count(self, convention: str, metric: str) -> int:
        return len(self.errors.get((convention, metric), []))

    def compared_bonds(self) -> int:
        return sum(self.count(dc.value, "clean_price") for dc in DayCount)


def compare_case(case: Case, report: ParityReport) -> None:
    bond, settlement, y = case.bond, case.settlement, case.yield_
    report.total += 1
    qb = qlref.build(bond)
    key = bond.day_count.value
    report.errors[(key, "schedule")].append(
        0.0 if qlref.schedule_dates(qb) == bond.schedule else 1.0
    )
    qlref.set_evaluation_date(settlement)
    ours_clean = clean_price(bond, settlement, y)
    report.errors[(key, "accrued")].append(
        abs(accrued_interest(bond, settlement) - qlref.accrued(qb, settlement))
    )
    report.errors[(key, "clean_price")].append(
        abs(ours_clean - qlref.clean_price(qb, settlement, y))
    )
    risk = risk_measures(bond, settlement, y)
    report.errors[(key, "modified_duration")].append(
        abs(risk.modified_duration - qlref.modified_duration(qb, settlement, y))
    )
    report.errors[(key, "convexity")].append(
        abs(risk.convexity - qlref.convexity(qb, settlement, y))
    )
    flows = settled_flows(bond, settlement)
    if all(t == 0.0 for t in flows.times) or risk.dirty_price <= price_floor(flows):
        # Every remaining flow has zero time (30/360 day before a 31st maturity): price does
        # not depend on yield, so neither library can invert it.
        report.insensitive += 1
        return
    ours_y = yield_from_clean_price(bond, settlement, ours_clean)
    report.errors[(key, "yield")].append(abs(ours_y - qlref.bond_yield(qb, settlement, ours_clean)))


def run_cases(cases: list[Case]) -> ParityReport:
    report = ParityReport()
    for case in cases:
        compare_case(case, report)
    return report


def run(seed: int, n: int) -> ParityReport:
    return run_cases(random_cases(seed=seed, n=n))


def first_period_kind(bond: FixedRateBond) -> str:
    first = bond.periods[0]
    if first.ref_prior is not None:
        return "long first period"
    if first.ref_start < first.accrual_start:
        return "short stub"
    return "regular"


def single_period_stub_cases(seed: int, n: int) -> list[Case]:
    """Bonds whose only coupon period is irregular (issue after maturity - 12/f months)."""
    rng = np.random.default_rng(seed)
    cases: list[Case] = []
    while len(cases) < n:
        freq = int(rng.choice([1, 2, 4, 12]))
        maturity = dt.date(
            int(rng.integers(2005, 2058)), int(rng.integers(1, 13)), int(rng.integers(1, 29))
        )
        maturity = maturity.replace(
            day=min(int(rng.choice([maturity.day, 28, 29, 30, 31])), _month_len(maturity))
        )
        eom = bool(rng.random() < 0.5)
        generated = shift_months(maturity, -(12 // freq), uses_eom(maturity, eom))
        span = (maturity - generated).days
        if span < 3:
            continue
        issue = generated + dt.timedelta(days=int(rng.integers(1, span - 1)))
        bond = FixedRateBond(
            coupon_rate=float(np.round(rng.uniform(0.0, 0.15), 6)),
            freq=freq,
            day_count=DAY_COUNTS[int(rng.integers(len(DAY_COUNTS)))],
            issue_date=issue,
            maturity_date=maturity,
            eom=eom,
        )
        if len(bond.periods) != 1:
            continue
        settlement = issue + dt.timedelta(days=int(rng.integers(0, (maturity - issue).days)))
        cases.append(Case(bond, settlement, float(rng.uniform(-0.02, 0.40))))
    return cases


def _month_len(d: dt.date) -> int:
    return calendar.monthrange(d.year, d.month)[1]


def eom_snap_cases(seed: int, n: int) -> list[Case]:
    """Bonds where QuantLib's EOM quasi-coupon rule and a maturity-tied EOM rule disagree.

    eom=True, maturity day 28 to 30 and not a month end, first coupon a month end (clipped),
    irregular first period with at least two coupons, settlement inside the first period. A
    third of the issue dates fall between the generated date and the month end, which makes the
    first period long under the QuantLib rule.
    """
    rng = np.random.default_rng(seed)
    cases: list[Case] = []
    while len(cases) < n:
        freq = int(rng.choice([2, 4, 12]))
        step = 12 // freq
        year = int(rng.integers(2005, 2045))
        month = int(rng.integers(1, 13))
        day = int(rng.integers(28, 31))
        if day >= calendar.monthrange(year, month)[1]:
            continue
        maturity = dt.date(year, month, day)
        n_coupons = int(rng.integers(2, 40))
        first_coupon = shift_months(maturity, -(n_coupons - 1) * step, False)
        if not is_month_end(first_coupon):
            continue
        generated = shift_months(maturity, -n_coupons * step, False)
        month_end = shift_months(generated, 0, True)
        if rng.random() < 1 / 3 and month_end > generated + dt.timedelta(days=1):
            issue = generated + dt.timedelta(days=1)
        else:
            span = (first_coupon - generated).days
            issue = generated + dt.timedelta(days=int(rng.integers(1, span)))
        bond = FixedRateBond(
            coupon_rate=float(np.round(rng.uniform(0.0, 0.15), 6)),
            freq=freq,
            day_count=DAY_COUNTS[int(rng.integers(len(DAY_COUNTS)))],
            issue_date=issue,
            maturity_date=maturity,
            eom=True,
        )
        if bond.schedule[1] != first_coupon:
            continue
        settle_span = (first_coupon - issue).days
        settlement = issue + dt.timedelta(days=int(rng.integers(0, settle_span)))
        cases.append(Case(bond, settlement, float(rng.uniform(-0.02, 0.40))))
    return cases
