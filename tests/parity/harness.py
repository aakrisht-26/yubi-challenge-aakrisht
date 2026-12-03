"""Run IVE and QuantLib side by side on seeded random bonds and collect absolute errors."""

from __future__ import annotations

import calendar
import datetime as dt
from collections import Counter, defaultdict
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


def quantlib_quirk(bond: FixedRateBond) -> str | None:
    """Name the QuantLib 1.44 ACT/ACT-ICMA behaviour that departs from our convention, if any.

    Only one remains: for a bond whose single coupon period is irregular, QuantLib also treats
    that period as an irregular last period and moves the notional end to issue + 12/f months,
    giving a reference period that is not 12/f months long. IVE keeps the ICMA reference period
    (c_1 - 12/f months, c_1) there.
    """
    if bond.day_count is not DayCount.ACT_ACT_ICMA or len(bond.periods) != 1:
        return None
    step = 12 // bond.freq
    generated = shift_months(bond.maturity_date, -step, uses_eom(bond.maturity_date, bond.eom))
    if bond.issue_date == generated:
        return None
    return "single-period stub"


@dataclass
class ParityReport:
    errors: dict[tuple[str, str], list[float]] = field(default_factory=lambda: defaultdict(list))
    excluded: Counter[str] = field(default_factory=Counter)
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
    quirk = quantlib_quirk(bond)
    if quirk is not None:
        report.excluded[quirk] += 1
        return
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
