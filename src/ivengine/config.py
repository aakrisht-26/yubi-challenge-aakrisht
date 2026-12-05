"""Engine hyperparameters: one typed, frozen configuration with documented defaults.

These are methodological choices (windows, half-lives, robustness constants), never market
levels: every spread, curve value and effect is estimated from the input data. Units: spreads and
yields are decimals; ``*_bp`` fields are basis points; windows and half-lives are business days.
See docs/methodology.md for how each value is used.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class CurveConfig:
    lambda_min: float = 0.3
    lambda_max: float = 10.0
    lambda_grid_size: int = 40
    """Nelson-Siegel decay lambda is profiled over a log-spaced grid, then refined."""
    ridge: float = 1e-10
    """Tiny ridge on the betas (relative to the trace of the weighted normal matrix)."""
    huber_c: float = 1.345
    huber_rounds: int = 2
    min_scale_bp: float = 0.5
    """Floor on the robust residual scale used by the Huber weights."""
    reject_z: float = 6.0
    reject_floor_bp: float = 50.0
    """A quote gets weight 0 (a gross error) only if |residual| > max(reject_z * scale,
    reject_floor_bp); smaller misfits keep their Huber weight. reject_z = inf gives pure Huber."""
    svensson_min_quotes: int = 8
    max_staleness_days: int = 5
    """Use the latest quote date at most this many business days old (flag CURVE_STALE);
    beyond it there is no curve (flag NO_CURVE)."""


@dataclass(frozen=True)
class ObservationConfig:
    intraday_outlier_bp: float = 50.0
    """Stage (a): with 3 or more prints in a bond-day, drop prints further than this from the
    notional-weighted median of that bond-day."""
    outlier_z: float = 6.0
    outlier_abs_floor_bp: float = 75.0
    """Stage (b): drop a bond-day observation only if its robust z-score within the day's
    cross-section exceeds outlier_z AND its residual exceeds this floor."""
    outlier_min_scale_bp: float = 10.0
    """Floor on 1.4826 * MAD in stage (b), so small cross-sections are not over-flagged."""
    outlier_confirm: bool = True
    """Stage (b) corroboration. A candidate (an observation that passes both thresholds above)
    is accepted when another distinct observation of the same issuer deviates in the same
    direction by a comparable amount: (i) a different bond on the same day, or (ii) any bond of
    the issuer on an earlier day within ``outlier_confirm_days``; a later comparable deviation
    within that window confirms a pending candidate from the confirming day on. False rejects
    every candidate (the behaviour before Step 07c)."""
    outlier_confirm_days: int = 5
    """Corroboration window in business days."""
    outlier_confirm_ratio: float = 0.5
    """Two stage (b) residuals r1, r2 are comparable when they have the same sign and
    min(|r1|, |r2|) >= outlier_confirm_ratio * max(|r1|, |r2|)."""


@dataclass(frozen=True)
class SurfaceConfig:
    lookback_days: int = 60
    half_life_days: float = 20.0
    notional_weight_min: float = 0.25
    notional_weight_max: float = 4.0
    """Observation weight sqrt(notional / median notional), clipped to [min, max]."""
    group_ridge: float = 4.0
    """Ridge penalty (in units of observation weight) shrinking sector and seniority effects
    toward 0."""
    base_ridge: float = 1e-6
    """Tiny ridge on rating effects and tenor terms, for numerical stability only."""
    sparse_bucket_weight: float = 3.0
    """Flag SPARSE_BUCKET when the bond's rating has less effective weight than this."""


@dataclass(frozen=True)
class LevelIndexConfig:
    enabled: bool = True
    """Daily market level index: roll window observations to today's spread level before the
    surface fit (see methodology section 6.1)."""
    floor_bp: float = 10.0
    """Only observations whose previous fitted spread is at least this enter the index."""
    kappa: float = 5.0
    """Shrinkage of the daily index return toward 0: factor n_eff / (n_eff + kappa), where n_eff
    is the effective number of the day's observations."""
    band_edges: tuple[int, ...] = (4, 7)
    """Rating bands for the band indices, as upper rating ordinals: AAA to AA- (1-4), A+ to A-
    (5-7), BBB+ and below (8+). An empty tuple gives one index for every rating."""
    kappa_band: float | None = None
    """Shrinkage of a band's return toward the global return: n_band / (n_band + kappa_band).
    None means equal to ``kappa``."""
    min_obs: int = 5
    """A day with fewer usable observations carries the index forward (as the stress factor)."""
    min_return: float = -0.9
    """Guard only: a daily return below this is raised to it, so the index stays positive."""


@dataclass(frozen=True)
class IssuerConfig:
    lookback_days: int = 250
    half_life_days: float = 60.0
    kappa_min: float = 0.5
    kappa_max: float = 200.0
    kappa_default: float = 5.0
    """Used when the method-of-moments estimate is undefined (too few issuers)."""
    min_issuers_for_kappa: int = 5
    enabled: bool = True
    """Ablation switch: False sets every issuer effect and its variance to 0 (the bond residual
    then absorbs the issuer component)."""


@dataclass(frozen=True)
class ResidualConfig:
    method: str = "autocov"
    """"autocov": noise-aware autocovariance fit with signal-to-noise shrinkage (default);
    "naive": the Step 3 pairwise fit, kept for comparison."""
    eta_share_default: float = 0.5
    """Share of c(0) attributed to noise when too few pairs exist for the autocovariance fit."""
    noise_floor_bp: float = 0.1
    """Floor on the noise standard deviation (bp) when c(0) - sigma2_e is not positive."""
    rho_min: float = 0.5
    rho_max: float = 0.999
    rho_default: float = 0.97
    """Daily decay of the bond residual when fewer than ``min_pairs`` pairs are available."""
    min_pairs: int = 30
    pair_max_gap_days: int = 60
    """Largest lag (business days) used for residual pairs and autocovariance bins."""
    stale_days: int = 20
    """Flag STALE when the last observation is older than this."""
    enabled: bool = True
    """Ablation switch: False drops the bond residual from the point estimate and treats its
    variance as unconditional (sigma2_e), as for a never-traded bond."""


@dataclass(frozen=True)
class MatrixConfig:
    tenor_edges: tuple[float, ...] = (1.0, 3.0, 5.0, 10.0)
    """Tenor buckets: [0,1), [1,3), [3,5), [5,10), [10, inf)."""


@dataclass(frozen=True)
class UncertaintyConfig:
    enabled: bool = True
    levels: tuple[float, ...] = (0.50, 0.80, 0.90, 0.95, 0.99)
    calib_window_days: int = 60
    """Hold-out scores from the observation days in this many business days before t."""
    calib_min_group: int = 50
    """A staleness group uses its own standard-window quantile with at least this many scores
    (a variance heuristic, not needed for the guarantee); otherwise the fallback ladder applies
    (methodology 13.3)."""
    calib_window_max: int = 250
    """Extended calibration window (business days before t) for thin staleness groups."""
    illiquid_groups: tuple[str, ...] = (">60", "never")
    """Staleness groups merged into one illiquid group on the third rung of the ladder."""
    mondrian: bool = True
    """Separate calibration per staleness group (<=5, 6-20, 21-60, >60 bd, never traded)."""
    staleness_edges: tuple[int, ...] = (5, 20, 60)
    aci: bool = True
    """Adaptive conformal inference on the miscoverage level, per group and level."""
    aci_gamma: float = 0.005
    vol_filter: bool = True
    """Volatility-filtered conformal: scores are divided by a daily market stress factor m_d and
    intervals are rescaled by m_t (see uncertainty/volatility.py)."""
    vol_lambda: float = 0.94
    """EWMA decay of the stress factor (the RiskMetrics daily value, not tuned)."""
    vol_min_scores: int = 5
    """A day with fewer hold-out scores carries the stress factor forward."""
    alpha_min: float = 0.001
    alpha_max: float = 0.999
    grade_level: float = 0.90
    grade_thresholds_bp: tuple[float, ...] = (10.0, 25.0, 50.0)
    """Grade A/B/C when the half-width of the grade_level yield interval is at most these bp;
    D above the last threshold or without a finite interval."""
    check_alpha: float = 0.05
    """check_quote verdict: a quote with conformal p-value <= check_alpha is flagged."""


@dataclass(frozen=True)
class EngineConfig:
    curve: CurveConfig = field(default_factory=CurveConfig)
    observations: ObservationConfig = field(default_factory=ObservationConfig)
    surface: SurfaceConfig = field(default_factory=SurfaceConfig)
    level_index: LevelIndexConfig = field(default_factory=LevelIndexConfig)
    issuer: IssuerConfig = field(default_factory=IssuerConfig)
    residual: ResidualConfig = field(default_factory=ResidualConfig)
    matrix: MatrixConfig = field(default_factory=MatrixConfig)
    uncertainty: UncertaintyConfig = field(default_factory=UncertaintyConfig)
    holdout_folds: int = 5
