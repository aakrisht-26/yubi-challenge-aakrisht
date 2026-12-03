"""IVE bond math agrees with QuantLib 1.44 on seeded random bonds across all conventions.

QuantLib is the reference. Two documented QuantLib ACT/ACT-ICMA stub behaviours are excluded
from the random comparison (see ``harness.quantlib_quirk``) and pinned by dedicated tests below.
"""

from __future__ import annotations

import datetime as dt

import pytest

pytest.importorskip("QuantLib")

import harness
import qlref

from ivengine.bondmath import (
    DayCount,
    FixedRateBond,
    accrued_interest,
    clean_price,
)

pytestmark = pytest.mark.parity

SEED = 20261206
N_CASES = 2400
MIN_COMPARED = 2000

TOLERANCE = {
    "schedule": 0.0,
    "accrued": 1e-10,
    "clean_price": 1e-9,
    "yield": 1e-10,
    "modified_duration": 1e-8,
    "convexity": 1e-8,
}


@pytest.fixture(scope="module")
def report() -> harness.ParityReport:
    return harness.run(seed=SEED, n=N_CASES)


def test_parity_covers_at_least_2000_bonds_across_every_convention(
    report: harness.ParityReport,
) -> None:
    assert report.compared_bonds() >= MIN_COMPARED
    for dc in DayCount:
        assert report.count(dc.value, "clean_price") >= 300, dc


def test_parity_covers_every_frequency() -> None:
    cases = harness.random_cases(seed=SEED, n=N_CASES)
    assert {c.bond.freq for c in cases} == {1, 2, 4, 12}


@pytest.mark.parametrize("metric", list(TOLERANCE))
@pytest.mark.parametrize("convention", [dc.value for dc in DayCount])
def test_metric_matches_quantlib_within_tolerance(
    report: harness.ParityReport, convention: str, metric: str
) -> None:
    assert report.count(convention, metric) > 0
    assert report.max_error(convention, metric) <= TOLERANCE[metric]


def test_excluded_quirk_cases_are_a_small_fraction(report: harness.ParityReport) -> None:
    assert sum(report.excluded.values()) <= 0.02 * report.total


# --- documented QuantLib ACT/ACT-ICMA stub behaviours ------------------------------------------


def _ql_first_coupon_accrual(bond: FixedRateBond) -> float:
    import QuantLib as ql  # noqa: N813

    qb = qlref.build(bond)
    coupon = ql.as_fixed_rate_coupon(qb.bond.cashflows()[0])
    return float(coupon.accrualPeriod())


def test_single_period_icma_stub_uses_icma_reference_period_not_quantlib_notional_end() -> None:
    # Issue 2025-04-09, maturity 2026-03-30, annual. ICMA reference period: 2025-03-30 to
    # 2026-03-30 (365 days), so the stub accrues 355/365. QuantLib 1.44 moves the notional end to
    # issue + 1Y = 2026-04-09 (375-day period) and accrues 355/375.
    bond = FixedRateBond(0.04, 1, DayCount.ACT_ACT_ICMA, dt.date(2025, 4, 9), dt.date(2026, 3, 30))
    assert harness.quantlib_quirk(bond) == "single-period stub"
    period = bond.periods[0]
    assert (period.ref_start, period.ref_end) == (dt.date(2025, 3, 30), dt.date(2026, 3, 30))
    assert period.year_fraction == pytest.approx(355 / 365, abs=1e-15)
    assert _ql_first_coupon_accrual(bond) == pytest.approx(355 / 375, abs=1e-15)


def test_eom_icma_stub_keeps_maturity_eom_rule_not_quantlib_month_end_snap() -> None:
    # Maturity 2030-03-30 (not a month end), eom=True, semiannual, first coupon 2025-09-30
    # (a month end). Our quasi-coupon start is 2025-03-30; QuantLib snaps it to 2025-03-31.
    bond = FixedRateBond(
        0.05, 2, DayCount.ACT_ACT_ICMA, dt.date(2025, 4, 15), dt.date(2030, 3, 30), eom=True
    )
    assert harness.quantlib_quirk(bond) == "eom quasi-coupon"
    period = bond.periods[0]
    assert period.ref_start == dt.date(2025, 3, 30)
    assert period.year_fraction == pytest.approx(168 / (2 * 184), abs=1e-15)
    assert _ql_first_coupon_accrual(bond) == pytest.approx(168 / (2 * 183), abs=1e-15)


def test_eom_icma_stub_quirk_does_not_affect_regular_periods() -> None:
    bond = FixedRateBond(
        0.05, 2, DayCount.ACT_ACT_ICMA, dt.date(2025, 4, 15), dt.date(2030, 3, 30), eom=True
    )
    settlement = dt.date(2026, 6, 1)  # inside a regular period
    qb = qlref.build(bond)
    qlref.set_evaluation_date(settlement)
    assert accrued_interest(bond, settlement) == pytest.approx(
        qlref.accrued(qb, settlement), abs=1e-12
    )
    assert clean_price(bond, settlement, 0.07) == pytest.approx(
        qlref.clean_price(qb, settlement, 0.07), abs=1e-9
    )
