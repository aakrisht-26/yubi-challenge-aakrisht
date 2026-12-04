"""Public valuation API.

``value(asof, market, config, method)`` values every bond alive at ``asof``
(issue_date <= asof < maturity_date) and ``holdout(asof, market, config, method)`` predicts the
spreads of the bonds that traded on ``asof`` without their own same-day observations. Methods:

- ``hier``: systematic surface + shrunk issuer effect + decayed bond residual.
- ``matrix``: rating x tenor-bucket weighted medians.
- ``last_spread``: today's curve plus the bond's last observed spread.
- ``last_price``: the bond's last observed clean price carried forward.

The carry-forward baselines fall back to the matrix for bonds with no observation. Every output
row carries the point estimate (spread, yields, prices, risk), the three spread components, the
variance components for the uncertainty layer, staleness and flags. Where no defensible value
exists the numbers are NaN and the flags say why.

Estimators (with their FitHistory of daily fits) are cached per (market object, config), so
repeated calls on the same MarketData reuse every past fit.
"""

from __future__ import annotations

import datetime as dt
import weakref
from dataclasses import dataclass
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from ivengine import flags as fl
from ivengine.bondmath import FlowMatrix, batch_risk, batch_yield, settled_flows
from ivengine.bondmath.batch import STATUS_OK
from ivengine.config import EngineConfig
from ivengine.data import MarketData
from ivengine.data.market import DateLike, to_timestamp
from ivengine.data.schema import RATING_SCALE
from ivengine.models.estimator import DayFit, Estimator, business_day, day_key
from ivengine.models.matrix import tenor_bucket
from ivengine.models.surface import OBSERVED

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]

METHODS: tuple[str, ...] = ("hier", "matrix", "last_spread", "last_price")
D_ORDINAL = len(RATING_SCALE)

_CACHE: dict[tuple[int, EngineConfig], tuple[weakref.ref[MarketData], Estimator]] = {}


def estimator_for(market: MarketData, config: EngineConfig) -> Estimator:
    """The cached estimator for this MarketData object and config (created on first use)."""
    key = (id(market), config)
    hit = _CACHE.get(key)
    if hit is not None and hit[0]() is market:
        return hit[1]
    est = Estimator(market, config)
    _CACHE[key] = (weakref.ref(market), est)
    weakref.finalize(market, _CACHE.pop, key, None)
    return est


@dataclass(frozen=True)
class Valuations:
    asof: dt.date
    method: str
    frame: pd.DataFrame
    diagnostics: dict[str, Any]


def _gather(values: NDArray[np.generic], rows: IntArray) -> FloatArray:
    """values[rows] where rows >= 0, NaN elsewhere (safe for empty ``values``)."""
    out = np.full(len(rows), np.nan)
    has = rows >= 0
    out[has] = values[rows[has]]
    return out


def _check_method(method: str) -> None:
    if method not in METHODS:
        raise ValueError(f"unknown method {method!r}; choose one of: {', '.join(METHODS)}")


def _alive(est: Estimator, t: dt.date) -> IntArray:
    tt = np.datetime64(t)
    out: IntArray = np.flatnonzero((est.bond_issue <= tt) & (tt < est.bond_maturity)).astype(
        np.int64
    )
    return out


def _price_block(
    est: Estimator,
    bonds: IntArray,
    t: dt.date,
    spread: FloatArray,
    curve_eay: FloatArray,
    clean_override: FloatArray | None = None,
) -> dict[str, FloatArray]:
    """Yields, prices and risk from spreads (or from given clean prices where finite)."""
    n = len(bonds)
    out = {
        k: np.full(n, np.nan)
        for k in (
            "spread",
            "yield_eay",
            "yield",
            "clean_price",
            "dirty_price",
            "accrued",
            "modified_duration",
            "dv01",
        )
    }
    if n == 0:
        return out
    freq = np.array([est.fixed[b].freq for b in bonds], dtype=np.float64)
    fm = FlowMatrix.from_flows([settled_flows(est.fixed[b], t) for b in bonds])
    eay = curve_eay + spread
    if clean_override is not None:
        use_price = np.isfinite(clean_override)
        if use_price.any():
            res = batch_yield(fm, np.where(use_price, clean_override, 100.0), clean=True)
            y_p = np.where(use_price & (res.status == STATUS_OK), res.yields, np.nan)
            eay_p = np.expm1(freq * np.log1p(y_p / freq))
            eay = np.where(use_price, eay_p, eay)
    with np.errstate(invalid="ignore"):
        y = freq * np.expm1(np.log1p(eay) / freq)
    risk = batch_risk(fm, np.where(np.isfinite(y), y, 0.0))
    valid = np.isfinite(y)
    out["spread"] = eay - curve_eay
    out["yield_eay"] = eay
    out["yield"] = np.where(valid, y, np.nan)
    for k, v in (
        ("clean_price", risk.clean_price),
        ("dirty_price", risk.dirty_price),
        ("accrued", risk.accrued),
        ("modified_duration", risk.modified_duration),
        ("dv01", risk.dv01),
    ):
        out[k] = np.where(valid, v, np.nan)
    return out


def _components(
    est: Estimator,
    fit: DayFit,
    bonds: IntArray,
    ords: IntArray,
    lt: FloatArray,
    d: int,
    last_rows: IntArray,
    rho: float,
) -> dict[str, FloatArray]:
    """Surface, issuer and residual components and their variances for the hier method."""
    n = len(bonds)
    nan = np.full(n, np.nan)
    if fit.surface is None or fit.issuer is None:
        return {
            k: nan.copy()
            for k in (
                "surface",
                "issuer_effect",
                "residual_effect",
                "var_surface",
                "var_issuer",
                "var_residual",
                "var_noise",
                "n_eff_issuer",
                "bucket_weight",
            )
        }
    rated = ords > 0
    o = np.where(rated, ords, 1)
    sec, sen = est.bond_sector[bonds], est.bond_seniority[bonds]
    k = est.bond_issuer[bonds]
    surf = np.where(rated, fit.surface.value(o, sec, sen, lt), np.nan)
    var_s = np.where(rated, fit.surface.variance(o, sec, sen, lt), np.nan)
    traded = last_rows >= 0
    gap = np.where(traded, d - _gather(est.o_bd, last_rows), 0).astype(np.float64)
    e_last = np.where(traded, _gather(est.o_e_own, last_rows), 0.0)
    e = e_last * rho**gap
    var_r = np.where(traded, fit.sigma2_e * (1.0 - rho ** (2.0 * gap)), fit.sigma2_e)
    return {
        "surface": surf,
        "issuer_effect": fit.issuer.u[k],
        "residual_effect": e,
        "var_surface": var_s,
        "var_issuer": fit.issuer.variance(k),
        "var_residual": var_r,
        "var_noise": np.full(n, fit.sigma2_noise),
        "n_eff_issuer": fit.issuer.weight[k],
        "bucket_weight": np.where(rated, fit.surface.rating_weight[o], 0.0),
    }


def _base_flags(
    est: Estimator,
    fit: DayFit,
    bonds: IntArray,
    ords: IntArray,
    staleness: FloatArray,
    curve_flags: frozenset[str],
) -> list[set[str]]:
    out: list[set[str]] = []
    cfg = est.cfg
    for i, b in enumerate(bonds.tolist()):
        f = set(curve_flags)
        o = int(ords[i])
        if o == 0:
            f.add(fl.NO_RATING)
        if o == D_ORDINAL:
            f.add(fl.DEFAULTED)
        if np.isnan(staleness[i]):
            f.add(fl.NEVER_TRADED)
        elif staleness[i] > cfg.residual.stale_days:
            f.add(fl.STALE)
        if fit.surface is None:
            f.add(fl.NO_MARKET_DATA)
        elif o > 0:
            if fit.surface.rating_status[o] != OBSERVED:
                f.add(fl.RATING_EXTRAPOLATED)
            if fit.surface.rating_weight[o] < cfg.surface.sparse_bucket_weight:
                f.add(fl.SPARSE_BUCKET)
            if not fit.surface.sector_seen[est.bond_sector[b]]:
                f.add(fl.UNSEEN_SECTOR)
        out.append(f)
    return out


def _method_spreads(
    est: Estimator,
    fit: DayFit,
    method: str,
    bonds: IntArray,
    ords: IntArray,
    tau: FloatArray,
    comps: dict[str, FloatArray],
    prev_rows: IntArray,
    flag_sets: list[set[str]],
) -> tuple[FloatArray, FloatArray | None]:
    """Spread per bond for ``method`` (and clean prices for last_price)."""
    n = len(bonds)
    rated = ords > 0
    if fit.surface is None:
        return np.full(n, np.nan), None
    if method == "hier":
        spread = comps["surface"] + comps["issuer_effect"] + comps["residual_effect"]
        if fit.rho_default:
            for i in np.flatnonzero(prev_rows >= 0):
                flag_sets[i].add(fl.RHO_DEFAULT)
        return np.where(rated, spread, np.nan), None
    mat = np.full(n, np.nan)
    if fit.matrix is not None:
        o = np.where(rated, ords, 1)
        mat, borrowed = fit.matrix.lookup(o, tenor_bucket(tau, est.cfg.matrix.tenor_edges))
        mat = np.where(rated, mat, np.nan)
        if method == "matrix":
            for i in np.flatnonzero(borrowed & rated):
                flag_sets[i].add(fl.RATING_EXTRAPOLATED)
    if method == "matrix":
        return mat, None
    traded = prev_rows >= 0
    for i in np.flatnonzero(~traded):
        flag_sets[i].add(fl.FALLBACK_MATRIX)
    if method == "last_spread":
        return np.where(traded, _gather(est.o_spread, prev_rows), mat), None
    price = np.where(traded, _gather(est.o_price, prev_rows), np.nan)
    return mat, price  # last_price: price where traded, matrix spread otherwise


def value(
    asof: DateLike, market: MarketData, config: EngineConfig | None = None, method: str = "hier"
) -> Valuations:
    """Value every bond alive at ``asof`` with ``method``."""
    _check_method(method)
    cfg = config or EngineConfig()
    est = estimator_for(market, cfg)
    t = to_timestamp(asof).date()
    d = business_day(t)
    key = day_key(t)
    fit = est.fit_at(key)
    bonds = _alive(est, t)
    lookup = est.curves.lookup(t)
    tau = np.array([(est.fixed[b].maturity_date - t).days / 365.0 for b in bonds], dtype=np.float64)
    lt = np.log1p(tau)
    ords = est.rating_ord(est.bond_issuer[bonds], key)
    last_rows = np.array([est.last_clean_row(int(b), key) for b in bonds], dtype=np.int64)
    staleness = np.where(last_rows >= 0, d - _gather(est.o_bd, last_rows), np.nan).astype(
        np.float64
    )
    comps = _components(est, fit, bonds, ords, lt, d, last_rows, fit.rho)
    flag_sets = _base_flags(est, fit, bonds, ords, staleness, lookup.flags)
    spread, price = _method_spreads(est, fit, method, bonds, ords, tau, comps, last_rows, flag_sets)
    if lookup.curve is None:
        curve_eay = np.full(len(bonds), np.nan)
    else:
        curve_eay = lookup.curve.eay(tau) if len(bonds) else np.zeros(0)
    priced = _price_block(est, bonds, t, spread, curve_eay, price)
    frame = pd.DataFrame(
        {
            "asof": t,
            "method": method,
            "isin": [est.isins[b] for b in bonds],
            "issuer_id": [est.bond_issuer_id[b] for b in bonds],
            "rating": [RATING_SCALE[o - 1] if o > 0 else None for o in ords],
            "rating_ordinal": ords,
            "sector": [est.sector_names[est.bond_sector[b]] for b in bonds],
            "tenor_years": tau,
            "curve_eay": curve_eay,
            **priced,
            **comps,
            "staleness_bd": staleness,
            "last_obs_date": [est.o_date[r] if r >= 0 else None for r in last_rows],
            "flags": [fl.join_flags(f) for f in flag_sets],
        }
    )
    diagnostics = {
        "curve_quote_date": lookup.quote_date,
        "curve_rmse_bp": None if lookup.curve is None else lookup.curve.rmse_bp,
        "curve_model": None if lookup.curve is None else lookup.curve.model,
        "kappa": None if fit.issuer is None else fit.issuer.kappa,
        "sigma2_eps": None if fit.issuer is None else fit.issuer.sigma2_eps,
        "rho": fit.rho,
        "rho_pairs": fit.n_pairs,
        "window_observations": fit.n_window,
        "outliers_stage_b": [o for o in est.outliers if o.date <= t],
        "intraday_outliers": int(
            0
            if est.observations is None
            else (
                (est.observations.trades["status"] == "intraday_outlier")
                & (pd.Series([x <= t for x in est.observations.trades["date"]]))
            ).sum()
        ),
        "fit_cache": {"hits": est.history.hits, "misses": est.history.misses},
    }
    return Valuations(t, method, frame, diagnostics)


def holdout(
    asof: DateLike, market: MarketData, config: EngineConfig | None = None, method: str = "hier"
) -> pd.DataFrame:
    """Predict the spreads of bonds observed on ``asof`` without their own ``asof`` observations.

    The bonds observed on ``asof`` are split into ``holdout_folds`` folds (sorted isin order);
    for each fold the day's surface, issuer effects and matrix are refitted without that fold's
    ``asof`` observations. Earlier days come from the FitHistory cache. The bond residual is the
    one from its previous observation, decayed with rho estimated before ``asof``.
    """
    _check_method(method)
    cfg = config or EngineConfig()
    est = estimator_for(market, cfg)
    t = to_timestamp(asof).date()
    d = business_day(t)
    key = day_key(t)
    est.fit_at(key)
    rows = est._rows_on(key)
    rows = rows[est.o_clean[rows]]
    columns = [
        "asof",
        "method",
        "isin",
        "issuer_id",
        "fold",
        "observed_spread",
        "predicted_spread",
        "error",
        "staleness_bd",
        "notional",
        "n_trades",
        "rating",
        "flags",
        "surface",
        "issuer_effect",
        "residual_effect",
        "var_surface",
        "var_issuer",
        "var_residual",
        "var_noise",
    ]
    if rows.size == 0:
        return pd.DataFrame(columns=columns)
    lookup = est.curves.lookup(t)
    prev_fit = est.latest_fit_before(key)
    rho = prev_fit.rho if prev_fit is not None else cfg.residual.rho_default
    order = np.argsort([est.isins[est.o_bond[r]] for r in rows], kind="stable")
    folds = np.empty(rows.size, dtype=np.int64)
    folds[order] = np.arange(rows.size) % cfg.holdout_folds
    frames = []
    for f in range(cfg.holdout_folds):
        sel = rows[folds == f]
        if sel.size == 0:
            continue
        fit = est._fit_core(key, exclude=sel)
        bonds = est.o_bond[sel]
        ords = est.o_ord[sel]
        tau = est.o_tenor[sel]
        prev_rows = est.o_prev[sel]
        staleness = np.where(prev_rows >= 0, d - _gather(est.o_bd, prev_rows), np.nan).astype(
            np.float64
        )
        comps = _components(est, fit, bonds, ords, est.o_lt[sel], d, prev_rows, rho)
        flag_sets = _base_flags(est, fit, bonds, ords, staleness, lookup.flags)
        spread, price = _method_spreads(
            est, fit, method, bonds, ords, tau, comps, prev_rows, flag_sets
        )
        if method == "last_price" and price is not None and lookup.curve is not None:
            priced = _price_block(est, bonds, t, spread, lookup.curve.eay(tau), price)
            spread = priced["spread"]
        frames.append(
            pd.DataFrame(
                {
                    "asof": t,
                    "method": method,
                    "isin": [est.isins[b] for b in bonds],
                    "issuer_id": [est.bond_issuer_id[b] for b in bonds],
                    "fold": f,
                    "observed_spread": est.o_spread[sel],
                    "predicted_spread": spread,
                    "error": spread - est.o_spread[sel],
                    "staleness_bd": staleness,
                    "notional": est.o_notional[sel],
                    "n_trades": est.o_ntrades[sel],
                    "rating": [RATING_SCALE[o - 1] if o > 0 else None for o in ords],
                    "flags": [fl.join_flags(s) for s in flag_sets],
                    **{
                        k: comps[k]
                        for k in (
                            "surface",
                            "issuer_effect",
                            "residual_effect",
                            "var_surface",
                            "var_issuer",
                            "var_residual",
                            "var_noise",
                        )
                    },
                }
            )
        )
    return (
        pd.concat(frames, ignore_index=True)[columns]
        .sort_values("isin", kind="stable")
        .reset_index(drop=True)
    )
