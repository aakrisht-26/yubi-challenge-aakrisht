"""Run IVE and QuantLib side by side on seeded random bonds and collect absolute errors."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field

import qlref

from bondgen import Case, random_cases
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
from ivengine.bondmath.schedule import is_month_end, shift_months

METRICS = ("schedule", "accrued", "clean_price", "yield", "modified_duration", "convexity")


def quantlib_quirk(bond: FixedRateBond) -> str | None:
    """Name the QuantLib 1.44 ACT/ACT-ICMA behaviour that departs from our convention, if any.

    Both concern the quasi-coupon reference period of a short first stub:

    - single-period stub: QuantLib also treats the only period as an irregular last period and
      moves the notional end to issue + 12/f months, giving a reference period that is not
      12/f months long.
    - eom quasi-coupon: with eom set, QuantLib snaps the quasi-coupon start to a month end
      whenever the first coupon is a month end, even when the maturity is not, so the
      reference period no longer matches the schedule's own EOM rule.
    """
    if bond.day_count is not DayCount.ACT_ACT_ICMA:
        return None
    first = bond.periods[0]
    if first.ref_start == first.accrual_start:
        return None
    if len(bond.periods) == 1:
        return "single-period stub"
    step = 12 // bond.freq
    end = first.accrual_end
    ql_ref = shift_months(end, -step, bond.eom and is_month_end(end))
    if ql_ref != first.ref_start:
        return "eom quasi-coupon"
    return None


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


def run(seed: int, n: int) -> ParityReport:
    report = ParityReport()
    for case in random_cases(seed=seed, n=n):
        compare_case(case, report)
    return report
