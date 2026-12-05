"""Surface monotonicity and rating fill-in; issuer shrinkage; kappa and rho recovery."""

from __future__ import annotations

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from ivengine.config import IssuerConfig, ResidualConfig, SurfaceConfig
from ivengine.models.shrinkage import estimate_kappa, estimate_rho, issuer_effects
from ivengine.models.surface import (
    EXTRAPOLATED,
    INTERPOLATED,
    OBSERVED,
    fit_surface,
    pav_non_decreasing,
    rating_combination,
)


def test_pav_pools_violators_with_weights() -> None:
    out = pav_non_decreasing(np.array([1.0, 3.0, 2.0, 4.0]), np.array([1.0, 1.0, 3.0, 1.0]))
    assert out.tolist() == pytest.approx([1.0, 2.25, 2.25, 4.0])
    assert pav_non_decreasing(np.array([5.0, 1.0]), np.array([1.0, 1.0])).tolist() == [3.0, 3.0]
    already = np.array([0.1, 0.2, 0.2, 0.9])
    assert np.array_equal(pav_non_decreasing(already, np.ones(4)), already)


def test_unseen_ratings_are_interpolated_and_extrapolated_monotonically() -> None:
    comb, status = rating_combination(np.array([2, 5, 9]))
    beta = np.array([0.010, 0.020, 0.040])
    eff = comb @ beta
    assert status[2] == status[5] == status[9] == OBSERVED
    assert status[3] == status[4] == status[7] == INTERPOLATED
    assert status[1] == status[12] == EXTRAPOLATED
    assert eff[3] == pytest.approx(0.010 + (0.020 - 0.010) / 3)
    assert eff[12] == pytest.approx(0.040 + 3 * (0.040 - 0.020) / 4)  # slope of last two
    assert eff[1] == pytest.approx(0.010 - (0.020 - 0.010) / 3)
    assert np.all(np.diff(eff[1:]) >= 0)


def test_single_observed_rating_extends_flat() -> None:
    comb, status = rating_combination(np.array([4]))
    eff = comb @ np.array([0.02])
    assert np.allclose(eff[1:], 0.02)
    assert (status[1:] == EXTRAPOLATED).sum() == 17


@settings(max_examples=60, deadline=None)
@given(
    n=st.integers(5, 80),
    seed=st.integers(0, 10_000),
    noise=st.floats(0.0, 0.05),
)
def test_fitted_spread_is_non_decreasing_in_rating_at_every_point(
    n: int, seed: int, noise: float
) -> None:
    # Arbitrary (even adversarial, non-monotone) data: the fitted surface must still be
    # non-decreasing in the rating with sector, seniority and tenor fixed.
    rng = np.random.default_rng(seed)
    ords = rng.integers(1, 19, n)
    sector = rng.integers(0, 4, n)
    seniority = rng.integers(0, 3, n)
    lt = np.log1p(rng.uniform(0.1, 30, n))
    spread = rng.normal(0.02, 0.01, n) + noise * rng.standard_normal(n) - 0.001 * ords * lt
    w = rng.uniform(0.1, 4, n)
    s = fit_surface(ords, sector, seniority, lt, spread, w, 4, SurfaceConfig())
    assert s is not None
    for sec in range(4):
        for sen in range(3):
            for tenor in (0.05, 1.0, 5.0, 30.0):
                o = np.arange(1, 19)
                v = s.value(o, np.full(18, sec), np.full(18, sen), np.full(18, np.log1p(tenor)))
                assert np.all(np.diff(v) >= -1e-12)
    assert s.d1 >= 0.0


def test_surface_variance_is_positive_and_larger_where_data_is_thin() -> None:
    rng = np.random.default_rng(1)
    n = 400
    ords = np.where(rng.random(n) < 0.97, 1, 10)
    sector = np.zeros(n, dtype=np.int64)
    sen = np.zeros(n, dtype=np.int64)
    lt = np.log1p(rng.uniform(1, 10, n))
    spread = 0.01 + 0.002 * (ords - 1) + rng.normal(0, 0.001, n)
    s = fit_surface(ords, sector, sen, lt, spread, np.ones(n), 2, SurfaceConfig())
    assert s is not None
    x = np.log1p(np.array([5.0]))
    v_dense = s.variance(np.array([1]), np.array([0]), np.array([0]), x)[0]
    v_thin = s.variance(np.array([10]), np.array([0]), np.array([0]), x)[0]
    assert 0 < v_dense < v_thin
    assert not s.sector_seen[1]
    assert s.sector_effect[1] == 0.0


def test_issuer_effect_vanishes_with_no_weight_and_tends_to_the_mean_with_much_weight() -> None:
    r = np.array([0.004, 0.006, 0.005])
    cfg = IssuerConfig()
    tiny = issuer_effects(np.zeros(3, dtype=np.int64), r, np.full(3, 1e-9), 1, cfg, kappa=5.0)
    assert abs(tiny.u[0]) < 1e-9
    huge = issuer_effects(np.zeros(3, dtype=np.int64), r, np.full(3, 1e9), 1, cfg, kappa=5.0)
    assert huge.u[0] == pytest.approx(0.005, rel=1e-6)
    mid = issuer_effects(np.zeros(3, dtype=np.int64), r, np.ones(3), 1, cfg, kappa=3.0)
    assert mid.u[0] == pytest.approx(0.015 / 6.0)
    assert mid.variance(np.array([0]))[0] == pytest.approx(mid.sigma2_eps / 6.0)


def test_kappa_is_recovered_on_synthetic_two_level_data() -> None:
    rng = np.random.default_rng(7)
    k_issuers, per = 600, 6
    sigma_u, sigma_e = 0.002, 0.004  # true kappa = (0.004 / 0.002)^2 = 4
    issuer = np.repeat(np.arange(k_issuers), per)
    u = rng.normal(0, sigma_u, k_issuers)
    w = rng.uniform(0.5, 2.0, issuer.size)
    r = u[issuer] + rng.normal(0, 1, issuer.size) * sigma_e / np.sqrt(w)
    kappa, s2e, s2u, used = estimate_kappa(issuer, r, w, k_issuers, IssuerConfig())
    assert used == k_issuers
    assert s2e == pytest.approx(sigma_e**2, rel=0.08)
    assert s2u == pytest.approx(sigma_u**2, rel=0.25)
    assert kappa == pytest.approx(4.0, rel=0.3)


def test_kappa_moment_formulas_hold_exactly_on_noise_free_two_level_data() -> None:
    # Two equally weighted residuals u_k +- a per issuer: rbar_k = u_k, within sum of squares
    # 2 a^2 per issuer on 1 degree of freedom, so sigma2_eps = 2 a^2 and
    # sigma2_u = mean(u_k^2) - sigma2_eps / 2 exactly.
    u = np.linspace(-0.004, 0.004, 41)
    a = 0.002  # kappa = 8e-6 / (5.6e-6 - 4e-6), about 5: inside [kappa_min, kappa_max]
    issuer = np.repeat(np.arange(u.size), 2)
    r = u[issuer] + np.tile([a, -a], u.size)
    kappa, s2e, s2u, used = estimate_kappa(issuer, r, np.ones(r.size), u.size, IssuerConfig())
    assert used == u.size
    assert s2e == pytest.approx(2 * a * a, rel=1e-12)
    assert s2u == pytest.approx(float(np.mean(u * u)) - a * a, rel=1e-12)
    assert IssuerConfig().kappa_min < s2e / s2u < IssuerConfig().kappa_max
    assert kappa == pytest.approx(s2e / s2u, rel=1e-12)


def test_kappa_estimates_are_centred_on_the_truth_over_seeds() -> None:
    # Mean over 20 seeds within 3 standard errors (of that mean) of the true values.
    sigma_u, sigma_e, k_issuers, per = 0.002, 0.004, 600, 6
    est = []
    for seed in range(20):
        rng = np.random.default_rng(seed)
        issuer = np.repeat(np.arange(k_issuers), per)
        u = rng.normal(0, sigma_u, k_issuers)
        w = rng.uniform(0.5, 2.0, issuer.size)
        r = u[issuer] + rng.normal(0, 1, issuer.size) * sigma_e / np.sqrt(w)
        kappa, s2e, s2u, _ = estimate_kappa(issuer, r, w, k_issuers, IssuerConfig())
        est.append((kappa, s2e / sigma_e**2, s2u / sigma_u**2))
    x = np.array(est)
    mean = x.mean(axis=0)
    se = x.std(axis=0, ddof=1) / np.sqrt(len(x))
    for m, s, truth in zip(mean, se, (4.0, 1.0, 1.0), strict=True):
        assert abs(m - truth) < 3 * s, (m, s, truth)
    assert se[0] < 0.15 and se[2] < 0.03  # the bands are tight, not wide


def test_kappa_falls_back_with_too_few_issuers() -> None:
    issuer = np.array([0, 0, 1, 1])
    k, *_ = estimate_kappa(
        issuer, np.array([0.001, 0.002, -0.001, 0.0]), np.ones(4), 2, IssuerConfig()
    )
    assert k == IssuerConfig().kappa_default


def test_rho_is_recovered_on_synthetic_ar1_pairs() -> None:
    rng = np.random.default_rng(11)
    rho, sigma = 0.93, 0.001
    gap = rng.integers(1, 30, 3000).astype(np.float64)
    e1 = rng.normal(0, sigma / np.sqrt(1 - rho**2), gap.size)
    innov_sd = sigma * np.sqrt((1 - rho ** (2 * gap)) / (1 - rho**2))
    e2 = rho**gap * e1 + innov_sd * rng.standard_normal(gap.size)
    est, n, default = estimate_rho(e1, e2, gap, ResidualConfig())
    assert not default and n == 3000
    assert est == pytest.approx(rho, abs=0.01)


def test_rho_falls_back_to_default_with_few_pairs() -> None:
    est, n, default = estimate_rho(np.ones(5), np.ones(5), np.ones(5), ResidualConfig())
    assert default and n == 5 and est == ResidualConfig().rho_default
