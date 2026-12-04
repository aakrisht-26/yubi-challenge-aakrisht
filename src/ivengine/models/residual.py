"""Bond residual dynamics: AR(1) signal observed with noise.

An observed bond-day residual is e_obs = e + eta, where the signal e follows a stationary AR(1)
in business days with Var(e) = sigma2_e and autocovariance sigma2_e rho^lag, and eta is trade
noise with variance sigma2_eta (for an observation of unit notional weight), independent over
time. Then

    c(0)   = E[e_obs^2]          = sigma2_e + sigma2_eta
    c(lag) = E[e_obs(t) e_obs(t + lag)] = sigma2_e rho^lag      for lag >= 1

so regressing e_obs(t + lag) on e_obs(t) (the naive pairwise fit) estimates
rho^lag sigma2_e / (sigma2_e + sigma2_eta): attenuated toward 0.

Autocovariance fit (method "autocov"): consecutive same-bond pairs in the rolling window are
binned by lag (1 .. max_lag_days); c_l is the mean of e1 e2 in bin l and n_l its count. For each rho
the best sigma2_e is closed-form, sigma2_e(rho) = sum n_l c_l rho^l / sum n_l rho^(2l), and rho
minimizes sum n_l (c_l - sigma2_e rho^l)^2 over [rho_min, rho_max]. Lag 0 is not used in the fit;
c(0) = mean(e_obs^2) gives sigma2_eta = max(c(0) - sigma2_e, floor).

Prediction from the last observation (lag business days ago, notional weight n_eff):

    s      = sigma2_e / (sigma2_e + sigma2_eta / n_eff)        (signal-to-noise shrinkage)
    e_pred = rho^lag s e_last
    Var(e(t) | data) = sigma2_e (1 - s rho^(2 lag))            (sigma2_e if never observed)

With fewer than ``min_pairs`` pairs, rho_default is used and c(0) is split by
``eta_share_default`` (flag RHO_DEFAULT). Method "naive" keeps the Step 3 estimator (pairwise
least squares for rho, no shrinkage) for comparison.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize_scalar  # type: ignore[import-untyped]

from ivengine.config import ResidualConfig
from ivengine.models.shrinkage import estimate_rho

FloatArray = NDArray[np.float64]


@dataclass(frozen=True)
class ResidualDynamics:
    method: str
    rho: float
    sigma2_e: float
    sigma2_eta: float
    n_pairs: int
    default: bool

    def shrink(self, n_eff: FloatArray) -> FloatArray:
        """Signal-to-noise factor s for observations of notional weight n_eff (1 for naive)."""
        if self.method == "naive":
            return np.ones_like(np.asarray(n_eff, dtype=np.float64))
        noise = self.sigma2_eta / np.maximum(np.asarray(n_eff, dtype=np.float64), 1e-12)
        out: FloatArray = self.sigma2_e / np.maximum(self.sigma2_e + noise, 1e-300)
        return out

    def predict(self, e_last: FloatArray, lag: FloatArray, n_eff: FloatArray) -> FloatArray:
        out: FloatArray = self.rho**lag * self.shrink(n_eff) * e_last
        return out

    def variance(self, lag: FloatArray, n_eff: FloatArray, traded: NDArray[np.bool_]) -> FloatArray:
        """Posterior variance of the bond residual: grows with lag, sigma2_e if never traded."""
        decayed = self.shrink(n_eff) * self.rho ** (2.0 * lag)
        out: FloatArray = np.where(traded, self.sigma2_e * (1.0 - decayed), self.sigma2_e)
        return out


def autocovariance_bins(
    e1: FloatArray, e2: FloatArray, lag: FloatArray, max_lag: int
) -> tuple[FloatArray, FloatArray, FloatArray]:
    """(lags, c_l, n_l) for lags 1 .. max_lag that have at least one pair."""
    lag_i = lag.astype(np.int64)
    keep = (lag_i >= 1) & (lag_i <= max_lag)
    lag_i, prod = lag_i[keep], (e1 * e2)[keep]
    n = np.bincount(lag_i, minlength=max_lag + 1).astype(np.float64)
    s = np.bincount(lag_i, weights=prod, minlength=max_lag + 1)
    present = np.flatnonzero(n > 0)
    return present.astype(np.float64), s[present] / n[present], n[present]


def fit_autocov(
    e1: FloatArray, e2: FloatArray, lag: FloatArray, c0: float, cfg: ResidualConfig
) -> ResidualDynamics:
    floor = (cfg.noise_floor_bp * 1e-4) ** 2
    n_pairs = int(np.sum((lag >= 1) & (lag <= cfg.pair_max_gap_days)))
    if n_pairs < cfg.min_pairs or c0 <= 0.0:
        share = cfg.eta_share_default
        return ResidualDynamics(
            "autocov", cfg.rho_default, c0 * (1 - share), max(c0 * share, floor), n_pairs, True
        )
    lags, c, n = autocovariance_bins(e1, e2, lag, cfg.pair_max_gap_days)

    def sigma2(rho: float) -> float:
        p = rho**lags
        return float(np.sum(n * c * p) / np.sum(n * p * p))

    def loss(rho: float) -> float:
        return float(np.sum(n * (c - sigma2(rho) * rho**lags) ** 2))

    res = minimize_scalar(
        loss, bounds=(cfg.rho_min, cfg.rho_max), method="bounded", options={"xatol": 1e-6}
    )
    rho = float(res.x)
    s2e = max(sigma2(rho), floor)
    return ResidualDynamics("autocov", rho, s2e, max(c0 - s2e, floor), n_pairs, False)


def fit_naive(
    e1: FloatArray,
    e2: FloatArray,
    lag: FloatArray,
    sigma2_e: float,
    sigma2_noise: float,
    cfg: ResidualConfig,
) -> ResidualDynamics:
    """The Step 3 estimator: pairwise least squares for rho, no noise model."""
    rho, n, default = estimate_rho(e1, e2, lag, cfg)
    return ResidualDynamics("naive", rho, sigma2_e, sigma2_noise, n, default)
