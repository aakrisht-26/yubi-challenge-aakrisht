"""Issuer effects with empirical-Bayes shrinkage, and the bond-residual decay rho.

Issuer effect from residuals r_i = spread_i - S_(day i)(x_i) with weights w_i:

    u_k = sum_k(w r) / (sum_k(w) + kappa)

This is the posterior mean of u_k ~ N(0, sigma2_u) given observations
r_i ~ N(u_k, sigma2_eps / w_i), with kappa = sigma2_eps / sigma2_u. Method of moments across
issuers:

    W_k = sum w, rbar_k = sum w r / W_k, n_k = number of observations of issuer k
    sigma2_eps = sum_k sum_i w_i (r_i - rbar_k)^2 / sum_k (n_k - 1)
    sigma2_u   = mean_k (rbar_k^2 - sigma2_eps / W_k)

Weights are precisions (Var r_i = sigma2_eps / w_i), so E[sum w (r - rbar)^2] = (n_k - 1)
sigma2_eps and Var(rbar_k) = sigma2_u + sigma2_eps / W_k.

kappa is clipped to [kappa_min, kappa_max]; with fewer than ``min_issuers_for_kappa`` issuers or a
non-positive sigma2_u it takes ``kappa_default`` or ``kappa_max`` respectively. The posterior
variance of u_k is sigma2_eps / (W_k + kappa).

Bond residual decay: e(t) = e(t_last) rho^(business days since t_last). rho minimizes
sum (e2 - rho^gap e1)^2 over consecutive same-bond observation pairs, bounded to [rho_min,
rho_max]; with fewer than ``min_pairs`` pairs the default is used and flagged.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray
from scipy.optimize import minimize_scalar  # type: ignore[import-untyped]

from ivengine.config import IssuerConfig, ResidualConfig

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]


@dataclass(frozen=True)
class IssuerEffects:
    u: FloatArray
    weight: FloatArray
    kappa: float
    sigma2_eps: float
    sigma2_u: float
    n_issuers: int

    def variance(self, k: IntArray) -> FloatArray:
        out: FloatArray = self.sigma2_eps / (self.weight[k] + self.kappa)
        return out


def estimate_kappa(
    issuer: IntArray, r: FloatArray, w: FloatArray, n_issuers: int, cfg: IssuerConfig
) -> tuple[float, float, float, int]:
    """Method-of-moments (kappa, sigma2_eps, sigma2_u, issuers used)."""
    wk = np.bincount(issuer, weights=w, minlength=n_issuers)
    nk = np.bincount(issuer, minlength=n_issuers)
    present = wk > 0
    k_used = int(present.sum())
    if k_used == 0:
        return cfg.kappa_default, 0.0, 0.0, 0
    rbar = np.zeros(n_issuers)
    rbar[present] = np.bincount(issuer, weights=w * r, minlength=n_issuers)[present] / wk[present]
    within = float(np.sum(w * (r - rbar[issuer]) ** 2))
    dof = float(np.sum(nk[present] - 1))
    sigma2_eps = within / dof if dof > 0 else float(np.average(r * r, weights=w))
    sigma2_u = float(np.mean(rbar[present] ** 2 - sigma2_eps / wk[present]))
    if k_used < cfg.min_issuers_for_kappa:
        return cfg.kappa_default, sigma2_eps, max(sigma2_u, 0.0), k_used
    if sigma2_u <= 0.0:
        return cfg.kappa_max, sigma2_eps, 0.0, k_used
    kappa = float(np.clip(sigma2_eps / sigma2_u, cfg.kappa_min, cfg.kappa_max))
    return kappa, sigma2_eps, sigma2_u, k_used


def issuer_effects(
    issuer: IntArray,
    r: FloatArray,
    w: FloatArray,
    n_issuers: int,
    cfg: IssuerConfig,
    kappa: float | None = None,
) -> IssuerEffects:
    """Shrunk issuer effects; ``kappa`` estimated by moments unless given."""
    k_est, s2e, s2u, k_used = estimate_kappa(issuer, r, w, n_issuers, cfg)
    kap = k_est if kappa is None else kappa
    wk = np.bincount(issuer, weights=w, minlength=n_issuers)
    u = np.bincount(issuer, weights=w * r, minlength=n_issuers) / (wk + kap)
    return IssuerEffects(u, wk, kap, s2e, s2u, k_used)


def no_issuer_effects(fitted: IssuerEffects) -> IssuerEffects:
    """Ablation: every u_k = 0 with zero variance (kappa = inf), keeping the moment estimates."""
    n = len(fitted.u)
    return IssuerEffects(
        np.zeros(n), np.zeros(n), math.inf, fitted.sigma2_eps, fitted.sigma2_u, fitted.n_issuers
    )


def estimate_rho(
    e1: FloatArray, e2: FloatArray, gap: FloatArray, cfg: ResidualConfig
) -> tuple[float, int, bool]:
    """(rho, number of pairs, default used)."""
    n = len(e1)
    if n < cfg.min_pairs:
        return cfg.rho_default, n, True

    def loss(rho: float) -> float:
        return float(np.sum((e2 - rho**gap * e1) ** 2))

    res = minimize_scalar(
        loss, bounds=(cfg.rho_min, cfg.rho_max), method="bounded", options={"xatol": 1e-6}
    )
    return float(res.x), n, False
