"""Simulator configuration: every parameter of the synthetic market, with documented defaults.

These values describe the synthetic world only. They must never be imported or copied into the
valuation engine (bondmath, curves, data, models, uncertainty, engine); an architecture test
enforces that those packages do not import ``ivengine.sim``.

Units: rates, yields and spreads are decimals per annum; volatilities are per business day;
intensities are per year unless stated; issue sizes are INR crore; notionals are face amounts in
INR.
"""

from __future__ import annotations

import dataclasses
import datetime as dt
from dataclasses import dataclass, field
from typing import Any

SECTORS: tuple[str, ...] = (
    "PSU",
    "Bank",
    "NBFC",
    "HFC",
    "Infrastructure",
    "Power",
    "Manufacturing",
    "Telecom",
)


@dataclass(frozen=True)
class CalendarConfig:
    start_date: dt.date = dt.date(2025, 1, 1)
    """First calendar date; the first business day on or after it is day 0."""
    horizon_days: int = 260
    """Number of Mon-Fri business days simulated."""


@dataclass(frozen=True)
class CurveConfig:
    """Nelson-Siegel risk-free curve: y(tau) = b0 + b1 L(tau) + b2 C(tau), semiannual compounding,
    with L(tau) = (1 - e^(-tau/lam)) / (tau/lam) and C(tau) = L(tau) - e^(-tau/lam).
    Each factor follows x_t = mu + phi (x_(t-1) - mu) + sigma eps_t."""

    level_mean: float = 0.0725
    slope_mean: float = -0.0075
    curvature_mean: float = 0.0040
    decay_lambda: float = 2.0
    phi: float = 0.995
    level_vol: float = 0.00030
    slope_vol: float = 0.00025
    curvature_vol: float = 0.00035
    tenors: tuple[float, ...] = (0.25, 0.5, 1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 15.0, 30.0)
    quote_compounding: int = 2
    quote_noise: float = 0.0001
    """Standard deviation of the independent noise on each published quote (1 bp)."""


@dataclass(frozen=True)
class IssuerConfig:
    count: int = 120
    sector_weights: tuple[float, ...] = (0.16, 0.14, 0.20, 0.08, 0.12, 0.10, 0.14, 0.06)
    """Probabilities aligned with ``SECTORS``."""
    rating_weights: tuple[float, ...] = (
        0.30,  # AAA
        0.13,  # AA+
        0.13,  # AA
        0.10,  # AA-
        0.08,  # A+
        0.07,  # A
        0.05,  # A-
        0.04,  # BBB+
        0.03,  # BBB
        0.03,  # BBB-
        0.015,  # BB+
        0.01,  # BB
        0.005,  # BB-
        0.005,  # B+
        0.0,  # B
        0.0,  # B-
        0.0,  # C
        0.0,  # D
    )
    """Initial rating distribution over the 18-notch scale, skewed to AAA/AA as in India."""
    psu_max_ordinal: int = 3
    """PSU issuers are rated no worse than this ordinal (AA)."""
    initial_rating_lead_days: int = 730
    """Initial ratings take effect this many days before the start date."""


@dataclass(frozen=True)
class BondConfig:
    per_issuer_min: int = 1
    per_issuer_max: int = 6
    new_issue_share: float = 0.2
    """Share of bonds issued during the horizon; the rest are seasoned."""
    seasoned_max_age_years: float = 8.0
    tenor_years_choices: tuple[int, ...] = (1, 2, 3, 4, 5, 7, 10, 12, 15)
    tenor_years_weights: tuple[float, ...] = (0.06, 0.12, 0.18, 0.12, 0.20, 0.12, 0.12, 0.04, 0.04)
    long_psu_share: float = 0.25
    """Share of PSU bonds issued as 30-year bonds."""
    long_tenor_years: int = 30
    coupon_rounding: float = 0.0005
    seasoned_coupon_noise: float = 0.0050
    """Coupon of a seasoned bond = fair yield at the start plus this noise (rate history)."""
    zero_coupon_share: float = 0.02
    freq_choices: tuple[int, ...] = (1, 2, 4, 12)
    freq_weights: tuple[float, ...] = (0.60, 0.30, 0.07, 0.03)
    day_count_choices: tuple[str, ...] = (
        "ACT/365F",
        "ACT/ACT-ICMA",
        "30/360",
        "ACT/360",
        "30E/360",
    )
    day_count_weights: tuple[float, ...] = (0.50, 0.30, 0.10, 0.05, 0.05)
    eom_share: float = 0.9
    seniority_choices: tuple[str, ...] = ("senior_secured", "senior_unsecured", "subordinated")
    seniority_weights: tuple[float, ...] = (0.45, 0.45, 0.10)
    issue_size_median: float = 500.0
    """INR crore."""
    issue_size_sigma: float = 1.0
    face_value: float = 100000.0


@dataclass(frozen=True)
class SpreadConfig:
    """True spread (effective-annual basis) =
    base(rating) * sector multiplier + tenor term + seniority add-on
    + factor * beta(rating) + issuer AR(1) + bond liquidity AR(1), floored at ``floor``."""

    base_aaa: float = 0.0055
    base_growth: float = 0.20
    """base(o) = base_aaa * exp(base_growth * (o - 1)): smooth and increasing in the ordinal o."""
    sector_multipliers: tuple[float, ...] = (0.80, 0.90, 1.20, 1.15, 1.10, 1.00, 1.00, 1.25)
    tenor_slope: float = 0.0009
    """Tenor term = tenor_slope * ln(1 + remaining years)."""
    seniority_addons: tuple[float, ...] = (0.0, 0.0015, 0.0060)
    factor_phi: float = 0.99
    factor_vol: float = 0.00012
    beta_per_notch: float = 0.25
    """beta(o) = 1 + beta_per_notch * (o - 1)."""
    issuer_phi: float = 0.98
    issuer_vol: float = 0.00020
    liquidity_phi: float = 0.97
    liquidity_vol: float = 0.00008
    liquidity_reference_size: float = 500.0
    liquidity_size_power: float = 0.5
    """Liquidity volatility scales with (reference size / issue size) ** power."""
    floor: float = 0.0005


@dataclass(frozen=True)
class EventConfig:
    downgrade_intensity: float = 0.08
    upgrade_intensity: float = 0.04
    """Rating actions per issuer per year; downgrades are more likely than upgrades."""
    two_notch_share: float = 0.2
    downgrade_jump: float = 0.0030
    upgrade_jump: float = -0.0010
    """Added to the issuer AR(1) component on the action day, then decays."""
    rate_shock_enabled: bool = True
    rate_shock_day: int = 130
    rate_shock_size: float = 0.0050
    """Added to the curve level on that business day."""
    credit_stress_enabled: bool = True
    credit_stress_day: int = 190
    credit_stress_size: float = 0.0060
    """Added to the common credit factor on that day; decays with ``factor_phi``."""
    repricing_days: tuple[int, ...] = ()
    repricing_sizes: tuple[float, ...] = ()
    """Issuer repricings with no rating action: on business day ``repricing_days[i]`` one issuer's
    spread moves by ``repricing_sizes[i]`` and stays there (a persistent shift of every later
    day). Issuers are drawn from their own random stream among issuers with at least two bonds,
    distinct per event; a downward move goes to an issuer rated A or worse at the start, so the
    spread stays above the floor. Empty: no repricings."""


@dataclass(frozen=True)
class TradingConfig:
    base_intensity: float = 0.08
    """Expected trades per business day for a median-size AAA seasoned bond before the
    heavy-tailed multiplier."""
    size_power: float = 0.6
    rating_decay: float = 0.08
    """Intensity factor exp(-rating_decay * (o - 1))."""
    new_issue_boost: float = 2.0
    new_issue_decay_years: float = 0.5
    """Age factor 1 + new_issue_boost * exp(-age / new_issue_decay_years)."""
    heavy_tail_sigma: float = 1.3
    never_trade_share: float = 0.15
    intensity_multiplier: float = 1.0
    trade_size_median: float = 5.0e7
    trade_size_sigma: float = 1.0
    yield_noise: float = 0.0004
    """Observed yield noise sd for a median-size trade; scales with (median / size) ** 0.5."""
    yield_noise_cap: float = 0.0050
    noise_enabled: bool = True


@dataclass(frozen=True)
class ContaminationConfig:
    fat_finger_rate: float = 0.003
    """Share of trades with a wrong price."""
    fat_finger_gross_share: float = 0.5
    """Of those, the share of gross errors; the rest are subtle errors."""
    gross_points_min: float = 2.0
    gross_points_max: float = 5.0
    """Gross error: clean price shifted by U(min, max) price points, random sign."""
    subtle_yield_min: float = 0.0040
    subtle_yield_max: float = 0.0120
    """Subtle error: the trade's yield shifted by U(min, max) (40 to 120 bp), random sign,
    then repriced with bondmath."""
    duplicate_rate: float = 0.005
    enabled: bool = True


@dataclass(frozen=True)
class SimConfig:
    calendar: CalendarConfig = field(default_factory=CalendarConfig)
    curve: CurveConfig = field(default_factory=CurveConfig)
    issuers: IssuerConfig = field(default_factory=IssuerConfig)
    bonds: BondConfig = field(default_factory=BondConfig)
    spreads: SpreadConfig = field(default_factory=SpreadConfig)
    events: EventConfig = field(default_factory=EventConfig)
    trading: TradingConfig = field(default_factory=TradingConfig)
    contamination: ContaminationConfig = field(default_factory=ContaminationConfig)

    def to_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = dataclasses.asdict(self)
        out["calendar"]["start_date"] = self.calendar.start_date.isoformat()
        return out


SCENARIOS: tuple[str, ...] = (
    "baseline",
    "calm",
    "rate_shock",
    "credit_stress",
    "liquidity_drought",
    "dirty_data",
    "downgrade_wave",
    "issuer_repricing",
)


RATE_SHOCK_SIZE = 0.0150
"""rate_shock preset: one +150 bp move of the curve level."""
CREDIT_STRESS_MULTIPLE = 3.0
"""credit_stress preset: a credit factor jump this many times the baseline one."""
REPRICING_DAYS: tuple[int, ...] = (60, 90, 120, 150, 180, 210)
REPRICING_SIZES: tuple[float, ...] = (0.0150, -0.0100, 0.0250, 0.0080, -0.0060, 0.0120)
"""issuer_repricing preset: six issuer-specific spread moves, up and down, from 60 to 250 bp."""


def scenario_config(name: str, base: SimConfig | None = None) -> SimConfig:
    """Preset for a named scenario, derived from ``base`` (default: the defaults).

    baseline keeps the default events (rate shock, credit stress, rating actions). Every other
    preset starts from calm (all of them off) and adds exactly one effect, so each scenario
    isolates one stress. The random streams are drawn the same way in every preset.
    """
    cfg = base or SimConfig()
    r = dataclasses.replace
    if name == "baseline":
        return cfg
    calm = r(
        cfg,
        events=r(
            cfg.events,
            rate_shock_enabled=False,
            credit_stress_enabled=False,
            downgrade_intensity=0.0,
            upgrade_intensity=0.0,
        ),
    )
    e = calm.events
    if name == "calm":
        return calm
    if name == "rate_shock":
        return r(calm, events=r(e, rate_shock_enabled=True, rate_shock_size=RATE_SHOCK_SIZE))
    if name == "credit_stress":
        return r(
            calm,
            events=r(
                e,
                credit_stress_enabled=True,
                credit_stress_size=CREDIT_STRESS_MULTIPLE * cfg.events.credit_stress_size,
            ),
        )
    if name == "liquidity_drought":
        return r(calm, trading=r(calm.trading, intensity_multiplier=0.2))
    if name == "dirty_data":
        c = calm.contamination
        return r(
            calm,
            contamination=r(
                c, fat_finger_rate=10 * c.fat_finger_rate, duplicate_rate=10 * c.duplicate_rate
            ),
        )
    if name == "downgrade_wave":
        return r(calm, events=r(e, downgrade_intensity=5 * cfg.events.downgrade_intensity))
    if name == "issuer_repricing":
        return r(calm, events=r(e, repricing_days=REPRICING_DAYS, repricing_sizes=REPRICING_SIZES))
    raise ValueError(f"unknown scenario {name!r}; choose one of: {', '.join(SCENARIOS)}")
