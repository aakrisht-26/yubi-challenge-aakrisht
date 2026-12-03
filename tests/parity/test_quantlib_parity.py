"""IVE bond math agrees with QuantLib 1.44 on seeded random bonds across all conventions.

QuantLib is the reference and no bond is excluded. Two targeted samples cover the irregular
first periods the random sample rarely hits: EOM bonds whose first coupon is a month end
(including long first periods) and bonds whose only coupon period is irregular.
"""

from __future__ import annotations

import datetime as dt
from collections import Counter

import pytest

pytest.importorskip("QuantLib")

import harness
import qlref

from ivengine.bondmath import (
    DayCount,
    FixedRateBond,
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


def test_every_generated_bond_is_compared(report: harness.ParityReport) -> None:
    assert report.compared_bonds() == report.total


# --- single irregular period: QuantLib notional end ---------------------------------------------


def _ql_first_coupon_accrual(bond: FixedRateBond) -> float:
    import QuantLib as ql  # noqa: N813

    qb = qlref.build(bond)
    coupon = ql.as_fixed_rate_coupon(qb.bond.cashflows()[0])
    return float(coupon.accrualPeriod())


def test_single_period_icma_stub_accrues_like_quantlib() -> None:
    # Issue 2025-04-09, maturity 2026-03-30, annual: reference period from the quasi-coupon date
    # 2025-03-30 to the notional end issue + 1Y = 2026-04-09 (375 days), accrual 355/375.
    bond = FixedRateBond(0.04, 1, DayCount.ACT_ACT_ICMA, dt.date(2025, 4, 9), dt.date(2026, 3, 30))
    assert bond.periods[0].year_fraction == pytest.approx(355 / 375, abs=1e-15)
    assert bond.periods[0].year_fraction == pytest.approx(_ql_first_coupon_accrual(bond), abs=1e-15)


@pytest.fixture(scope="module")
def single_period_report() -> harness.ParityReport:
    return harness.run_cases(harness.single_period_stub_cases(seed=SEED + 2, n=400))


@pytest.mark.parametrize("metric", list(TOLERANCE))
def test_single_irregular_period_bonds_match_quantlib(
    single_period_report: harness.ParityReport, metric: str
) -> None:
    for dc in DayCount:
        assert single_period_report.count(dc.value, metric) > 0, dc
        assert single_period_report.max_error(dc.value, metric) <= TOLERANCE[metric], dc


# --- EOM quasi-coupon dates (formerly a documented difference, now matched) -------------------


@pytest.fixture(scope="module")
def eom_report() -> harness.ParityReport:
    return harness.run_cases(harness.eom_snap_cases(seed=SEED + 1, n=600))


def test_eom_snap_sample_contains_short_and_long_first_periods() -> None:
    cases = harness.eom_snap_cases(seed=SEED + 1, n=600)
    kinds = Counter(harness.first_period_kind(c.bond) for c in cases)
    # "regular" here means the issue date falls exactly on the snapped quasi-coupon date.
    assert kinds["short stub"] >= 100
    assert kinds["long first period"] >= 40
    assert all(c.settlement < c.bond.periods[0].accrual_end for c in cases)


@pytest.mark.parametrize("metric", list(TOLERANCE))
def test_eom_bonds_whose_first_coupon_is_a_month_end_match_quantlib(
    eom_report: harness.ParityReport, metric: str
) -> None:
    for dc in DayCount:
        assert eom_report.count(dc.value, metric) > 0, dc
        assert eom_report.max_error(dc.value, metric) <= TOLERANCE[metric], dc
    assert eom_report.compared_bonds() == eom_report.total
