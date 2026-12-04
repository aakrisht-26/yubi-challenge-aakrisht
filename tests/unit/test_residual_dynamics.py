"""Noise-aware bond residual dynamics vs the naive pairwise estimator."""

from __future__ import annotations

import numpy as np
import pytest

from ivengine.config import ResidualConfig
from ivengine.models.residual import ResidualDynamics, fit_autocov, fit_naive
from ivengine.models.shrinkage import estimate_rho

RHO, SIGMA_E, SIGMA_ETA = 0.95, 0.0012, 0.0008


def _pairs(seed: int, n_bonds: int = 400, days: int = 260) -> tuple[np.ndarray, ...]:
    """AR(1) signal per bond observed with noise at random business days; consecutive pairs."""
    rng = np.random.default_rng(seed)
    e1s, e2s, lags, obs = [], [], [], []
    innov = SIGMA_E * np.sqrt(1 - RHO**2)
    for _ in range(n_bonds):
        x = np.empty(days)
        x[0] = rng.normal(0, SIGMA_E)
        for t in range(1, days):
            x[t] = RHO * x[t - 1] + innov * rng.standard_normal()
        p = rng.uniform(0.03, 0.4)
        seen = np.flatnonzero(rng.random(days) < p)
        y = x[seen] + SIGMA_ETA * rng.standard_normal(seen.size)
        obs.append(y)
        e1s.append(y[:-1])
        e2s.append(y[1:])
        lags.append(np.diff(seen).astype(np.float64))
    return (
        np.concatenate(e1s),
        np.concatenate(e2s),
        np.concatenate(lags),
        np.concatenate(obs),
    )


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_naive_rho_is_attenuated_and_autocov_recovers_rho_and_both_variances(seed: int) -> None:
    e1, e2, lag, obs = _pairs(seed)
    cfg = ResidualConfig()
    keep = lag <= cfg.pair_max_gap_days
    naive_rho, _, _ = estimate_rho(e1[keep], e2[keep], lag[keep], cfg)
    assert naive_rho < RHO - 0.03  # biased low by noise
    dyn = fit_autocov(e1, e2, lag, float(np.mean(obs**2)), cfg)
    assert not dyn.default and dyn.method == "autocov"
    assert dyn.rho == pytest.approx(RHO, abs=0.012)
    assert np.sqrt(dyn.sigma2_e) == pytest.approx(SIGMA_E, rel=0.08)
    assert np.sqrt(dyn.sigma2_eta) == pytest.approx(SIGMA_ETA, rel=0.12)


def test_autocov_falls_back_to_defaults_with_few_pairs() -> None:
    cfg = ResidualConfig()
    dyn = fit_autocov(np.ones(5), np.ones(5), np.ones(5), 4e-6, cfg)
    assert dyn.default and dyn.rho == cfg.rho_default
    assert dyn.sigma2_e + dyn.sigma2_eta == pytest.approx(4e-6)


def test_noise_variance_is_floored_when_c0_is_below_the_signal_fit() -> None:
    e1, e2, lag, _ = _pairs(4, n_bonds=150)
    dyn = fit_autocov(e1, e2, lag, 1e-12, ResidualConfig())
    assert dyn.sigma2_eta == pytest.approx((ResidualConfig().noise_floor_bp * 1e-4) ** 2)


def test_prediction_shrinks_toward_zero_with_noise_and_decays_with_lag() -> None:
    dyn = ResidualDynamics("autocov", 0.9, 4e-6, 4e-6, 100, False)
    e_last = np.array([0.001, 0.001, 0.001])
    pred = dyn.predict(e_last, np.array([0.0, 1.0, 1.0]), np.array([1.0, 1.0, 4.0]))
    assert pred[0] == pytest.approx(0.0005)  # s = 4 / (4 + 4) at n_eff = 1
    assert pred[1] == pytest.approx(0.9 * 0.0005)
    assert pred[2] == pytest.approx(0.9 * 0.001 * 4 / 5)  # s = 4 / (4 + 1) at n_eff = 4


def test_residual_variance_grows_with_staleness_to_the_never_traded_ceiling() -> None:
    dyn = ResidualDynamics("autocov", 0.95, 4e-6, 1e-6, 100, False)
    lags = np.arange(0, 400, dtype=np.float64)
    v = dyn.variance(lags, np.ones_like(lags), np.ones_like(lags, dtype=bool))
    assert np.all(np.diff(v) >= 0)
    never = dyn.variance(np.zeros(1), np.ones(1), np.zeros(1, dtype=bool))[0]
    assert v[-1] <= never and never == pytest.approx(4e-6)
    assert v[0] == pytest.approx(4e-6 * (1 - 4 / 5))  # posterior variance at the observation


def test_naive_mode_reproduces_the_step3_estimator() -> None:
    e1, e2, lag, _ = _pairs(5, n_bonds=100)
    cfg = ResidualConfig(method="naive")
    keep = lag <= cfg.pair_max_gap_days
    dyn = fit_naive(e1[keep], e2[keep], lag[keep], 2e-6, 1e-7, cfg)
    rho, n, _ = estimate_rho(e1[keep], e2[keep], lag[keep], cfg)
    assert dyn.rho == rho and dyn.n_pairs == n
    assert np.all(dyn.shrink(np.array([0.25, 1.0, 4.0])) == 1.0)
