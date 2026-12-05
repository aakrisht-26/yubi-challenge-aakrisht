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
from ivengine.models.residual import ResidualDynamics
from ivengine.models.surface import OBSERVED
from ivengine.uncertainty.calibration import Calibrator
from ivengine.uncertainty.conformal import conformal_pvalue, staleness_group
from ivengine.uncertainty.intervals import interval_block, level_tag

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
) -> tuple[dict[str, FloatArray], FlowMatrix | None, FloatArray]:
    """Yields, prices and risk from spreads (or from given clean prices where finite).

    Also returns the flow matrix and coupon frequencies, reused for the interval prices.
    """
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
    freq = np.array([est.fixed[b].freq for b in bonds], dtype=np.float64)
    if n == 0:
        return out, None, freq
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
    return out, fm, freq


def _components(
    est: Estimator,
    fit: DayFit,
    bonds: IntArray,
    ords: IntArray,
    lt: FloatArray,
    d: int,
    last_rows: IntArray,
    dynamics: ResidualDynamics,
) -> dict[str, FloatArray]:
    """Surface, issuer and residual components, their variances and the scale sigma_hat.

    sigma_hat^2 = var_surface + var_issuer + var_residual(lag) + sigma2_eta: the predictive
    variance of the spread at which the bond would next trade (an observable target), so the
    trade-noise variance sigma2_eta is included.
    """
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
                "n_eff_last",
                "sigma_hat",
            )
        }
    rated = ords > 0
    o = np.where(rated, ords, 1)
    sec, sen = est.bond_sector[bonds], est.bond_seniority[bonds]
    k = est.bond_issuer[bonds]
    surf = np.where(rated, fit.surface.value(o, sec, sen, lt), np.nan)
    var_s = np.where(rated, fit.surface.variance(o, sec, sen, lt), np.nan)
    # Ablation switch: without the bond residual every bond is treated as never traded here.
    traded = (last_rows >= 0) & est.cfg.residual.enabled
    gap = np.where(traded, d - _gather(est.o_bd, last_rows), 0).astype(np.float64)
    e_last = np.where(traded, _gather(est.o_e_own, last_rows), 0.0)
    sc = est.cfg.surface
    n_eff = np.where(
        traded,
        np.clip(
            np.sqrt(_gather(est.o_notional, last_rows) / max(fit.median_notional, 1e-300)),
            sc.notional_weight_min,
            sc.notional_weight_max,
        ),
        1.0,
    )
    e = np.where(traded, dynamics.predict(e_last, gap, n_eff), 0.0)
    var_r = dynamics.variance(gap, n_eff, traded)
    var_i = fit.issuer.variance(k)
    var_noise = np.full(n, dynamics.sigma2_eta)
    return {
        "surface": surf,
        "issuer_effect": fit.issuer.u[k],
        "residual_effect": e,
        "var_surface": var_s,
        "var_issuer": var_i,
        "var_residual": var_r,
        "var_noise": var_noise,
        "n_eff_issuer": fit.issuer.weight[k],
        "bucket_weight": np.where(rated, fit.surface.rating_weight[o], 0.0),
        "n_eff_last": np.where(traded, n_eff, np.nan),
        "sigma_hat": np.sqrt(var_s + var_i + var_r + var_noise),
    }


def _dynamics(est: Estimator, fit: DayFit | None) -> ResidualDynamics:
    """Residual dynamics of a fit, or the configured defaults if there is none yet."""
    if fit is not None and fit.dynamics is not None:
        return fit.dynamics
    rc = est.cfg.residual
    return ResidualDynamics(rc.method, rc.rho_default, 0.0, 0.0, 0, True)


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


def _calibrator(est: Estimator, method: str) -> Calibrator:
    """The calibrator for ``method`` on this estimator (scores from memoized hold-outs)."""
    cal = est.calibrators.get(method)
    if cal is None:

        def obs_days() -> list[int]:
            est._build()
            return [int(k) for k in est.obs_days]

        def scores_fn(key: int) -> tuple[NDArray[np.object_], FloatArray]:
            h = _holdout_core(est, key, method)
            return h["calib_group"].to_numpy(dtype=object), h["score"].to_numpy(dtype=np.float64)

        cal = Calibrator(est.cfg.uncertainty, obs_days, scores_fn)
        est.calibrators[method] = cal
    return cal


def value(
    asof: DateLike, market: MarketData, config: EngineConfig | None = None, method: str = "hier"
) -> Valuations:
    """Value every bond alive at ``asof`` with ``method``, with conformal intervals."""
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
    comps = _components(est, fit, bonds, ords, lt, d, last_rows, _dynamics(est, fit))
    flag_sets = _base_flags(est, fit, bonds, ords, staleness, lookup.flags)
    pending, absorbed = est.outlier_status(key)
    for f_set, k in zip(flag_sets, est.bond_issuer[bonds].tolist(), strict=True):
        if k in pending:
            f_set.add(fl.OUTLIER_PENDING)
        if k in absorbed:
            f_set.add(fl.REPRICING_ABSORBED)
    spread, price = _method_spreads(est, fit, method, bonds, ords, tau, comps, last_rows, flag_sets)
    if lookup.curve is None:
        curve_eay = np.full(len(bonds), np.nan)
    else:
        curve_eay = lookup.curve.eay(tau) if len(bonds) else np.zeros(0)
    priced, fm, freq = _price_block(est, bonds, t, spread, curve_eay, price)
    interval_cols: dict[str, object] = {}
    calibration = None
    if cfg.uncertainty.enabled:
        calibration = _calibrator(est, method).calibration_at(key)
        interval_cols, interval_flags = interval_block(
            priced["spread"],
            comps["sigma_hat"],
            staleness,
            curve_eay,
            freq,
            fm,
            calibration,
            cfg.uncertainty,
        )
        for f_set, extra in zip(flag_sets, interval_flags, strict=True):
            f_set |= extra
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
            **interval_cols,
            "stress_factor": np.nan if calibration is None else calibration.scale,
            "flags": [fl.join_flags(f) for f in flag_sets],
        }
    )
    diagnostics = {
        "curve_quote_date": lookup.quote_date,
        "curve_rmse_bp": None if lookup.curve is None else lookup.curve.rmse_bp,
        "curve_model": None if lookup.curve is None else lookup.curve.model,
        "kappa": None if fit.issuer is None else fit.issuer.kappa,
        "sigma2_eps": None if fit.issuer is None else fit.issuer.sigma2_eps,
        "level_index": fit.level,
        "level_index_bands": list(fit.band_levels),
        "rho": fit.rho,
        "sigma2_e": fit.sigma2_e,
        "sigma2_eta": fit.sigma2_noise,
        "residual_method": est.cfg.residual.method,
        "rho_pairs": fit.n_pairs,
        "window_observations": fit.n_window,
        "outliers_stage_b": [
            o for o in est.outliers if o.date <= t and est.o_clean_from[o.row] > key
        ],
        "outliers_confirmed": [
            o for o in est.outliers if o.date <= t and est.o_clean_from[o.row] <= key
        ],
        "intraday_outliers": int(
            0
            if est.observations is None
            else (
                (est.observations.trades["status"] == "intraday_outlier")
                & (pd.Series([x <= t for x in est.observations.trades["date"]]))
            ).sum()
        ),
        "calibration_n_pooled": None if calibration is None else calibration.n_pooled,
        "stress_factor": None if calibration is None else calibration.scale,
        "fit_cache": {"hits": est.history.hits, "misses": est.history.misses},
    }
    return Valuations(t, method, frame, diagnostics)


HOLDOUT_COLUMNS = [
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
    "sigma_hat",
    "score",
    "calib_group",
]


def _holdout_core(est: Estimator, key: int, method: str) -> pd.DataFrame:
    """Hold-out predictions for observation day ``key`` (memoized, no intervals)."""
    cached = est.holdout_cache.get((method, key))
    if cached is not None:
        return cached
    cfg = est.cfg
    t = dt.date.fromordinal(key)
    d = business_day(t)
    est.fit_at(key)
    rows = est.clean_rows_on(key)
    if rows.size == 0:
        out = pd.DataFrame(columns=HOLDOUT_COLUMNS)
        est.holdout_cache[(method, key)] = out
        return out
    lookup = est.curves.lookup(t)
    dynamics = _dynamics(est, est.latest_fit_before(key))
    order = np.argsort([est.isins[est.o_bond[r]] for r in rows], kind="stable")
    folds = np.empty(rows.size, dtype=np.int64)
    folds[order] = np.arange(rows.size) % cfg.holdout_folds
    parts: list[dict[str, Any]] = []
    for f in range(cfg.holdout_folds):
        sel = rows[folds == f]
        if sel.size == 0:
            continue
        # The fold's fit depends only on the day and the excluded rows, not on the method, so it
        # is shared by every method's hold-out on this day.
        fit = est.fold_fit(key, f, sel)
        bonds = est.o_bond[sel]
        ords = est.o_ord[sel]
        tau = est.o_tenor[sel]
        # The bond's previous observation valid before this day: a confirmation made on this day
        # may rest on the held-out observation itself.
        prev_rows = np.array(
            [est.last_clean_row(int(b), key, strictly_before=True) for b in bonds], dtype=np.int64
        )
        staleness = np.where(prev_rows >= 0, d - _gather(est.o_bd, prev_rows), np.nan).astype(
            np.float64
        )
        comps = _components(est, fit, bonds, ords, est.o_lt[sel], d, prev_rows, dynamics)
        flag_sets = _base_flags(est, fit, bonds, ords, staleness, lookup.flags)
        spread, price = _method_spreads(
            est, fit, method, bonds, ords, tau, comps, prev_rows, flag_sets
        )
        if method == "last_price" and price is not None and lookup.curve is not None:
            priced, _, _ = _price_block(est, bonds, t, spread, lookup.curve.eay(tau), price)
            spread = priced["spread"]
        error = spread - est.o_spread[sel]
        parts.append(
            {
                "isin": [est.isins[b] for b in bonds],
                "issuer_id": [est.bond_issuer_id[b] for b in bonds],
                "fold": np.full(sel.size, f, dtype=np.int64),
                "observed_spread": est.o_spread[sel],
                "predicted_spread": spread,
                "error": error,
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
                        "sigma_hat",
                    )
                },
                "score": np.abs(error) / comps["sigma_hat"],
                "calib_group": staleness_group(staleness, cfg.uncertainty.staleness_edges),
            }
        )
    # One frame per day (folds concatenated in fold order, then sorted by isin): building a
    # frame per fold costs more than the arithmetic.
    cols: dict[str, Any] = {}
    for name in parts[0]:
        pieces = [p[name] for p in parts]
        if isinstance(pieces[0], list):
            cols[name] = [x for piece in pieces for x in piece]
        else:
            cols[name] = np.concatenate(pieces)
    n = len(cols["isin"])
    out = (
        pd.DataFrame({"asof": [t] * n, "method": [method] * n, **cols})[HOLDOUT_COLUMNS]
        .sort_values("isin", kind="stable")
        .reset_index(drop=True)
    )
    est.holdout_cache[(method, key)] = out
    return out


def holdout(
    asof: DateLike, market: MarketData, config: EngineConfig | None = None, method: str = "hier"
) -> pd.DataFrame:
    """Predict the spreads of bonds observed on ``asof`` without their own ``asof`` observations.

    The bonds observed on ``asof`` are split into ``holdout_folds`` folds (sorted isin order);
    for each fold the day's surface, issuer effects and matrix are refitted without that fold's
    ``asof`` observations. Earlier days come from the FitHistory cache. The bond residual is the
    one from its previous observation, predicted with the residual dynamics estimated before
    ``asof``. Each row carries sigma_hat, its normalized score |error| / sigma_hat and, when the
    uncertainty layer is enabled, spread intervals calibrated on days strictly before ``asof``.
    """
    _check_method(method)
    cfg = config or EngineConfig()
    est = estimator_for(market, cfg)
    t = to_timestamp(asof).date()
    key = day_key(t)
    out = _holdout_core(est, key, method).copy()
    if out.empty or not cfg.uncertainty.enabled:
        return out
    cal = _calibrator(est, method).calibration_at(key)
    group_cals = [cal.groups[str(g)] for g in out["calib_group"]]
    q = np.array([gc.quantiles for gc in group_cals])
    alphas = np.array([gc.alphas for gc in group_cals], dtype=np.float64)
    pred = out["predicted_spread"].to_numpy(dtype=np.float64)
    sig = out["sigma_hat"].to_numpy(dtype=np.float64)
    # All interval columns are built first and joined once: inserting them one by one costs
    # more than the arithmetic in a walk-forward with 20 levels.
    cols: dict[str, Any] = {}
    for j, level in enumerate(cal.levels):
        tag = level_tag(level)
        width = q[:, j] * sig * cal.scale
        ok = np.isfinite(width) & np.isfinite(pred)
        cols[f"spread_lo_{tag}"] = np.where(ok, pred - width, np.nan)
        cols[f"spread_hi_{tag}"] = np.where(ok, pred + width, np.nan)
        cols[f"alpha_eff_{tag}"] = alphas[:, j]
    cols["calib_source"] = [gc.ref_source for gc in group_cals]
    cols["calib_n"] = [gc.n for gc in group_cals]
    cols["stress_factor"] = cal.scale
    return pd.concat([out, pd.DataFrame(cols, index=out.index)], axis=1)


@dataclass(frozen=True)
class QuoteCheck:
    """Conformal plausibility of a quoted clean price against the engine's valuation."""

    isin: str
    asof: dt.date
    clean_price: float
    quote_spread: float
    model_spread: float
    sigma_hat: float
    score: float
    p_value: float
    calib_group: str
    calib_n: int
    verdict: str
    """"consistent" when p_value > check_alpha, "suspicious" otherwise, "unavailable" when the
    calibration set is too small for any quote to reach p <= check_alpha (1 / (n + 1) >
    check_alpha, that is n < 19 at the default 0.05), or when the
    quote or the model cannot be evaluated."""


def check_quote(
    isin: str,
    clean_price: float,
    asof: DateLike,
    market: MarketData,
    config: EngineConfig | None = None,
    method: str = "hier",
) -> QuoteCheck:
    """Pre-trade sanity check: conformal p-value of a quoted clean price.

    p = (1 + #{calibration scores >= score of the quote}) / (n + 1) in the bond's calibration set
    (its staleness group, or the pooled set when the group is too small). With the volatility
    filter both the quote's score and the calibration scores are devolatilised. Under
    exchangeability of the quote's score with the calibration scores, P(p <= a) <= a for every a.
    """
    cfg = config or EngineConfig()
    v = value(asof, market, cfg, method)
    rows = v.frame[v.frame["isin"] == isin]
    if rows.empty:
        raise KeyError(f"{isin!r} is not alive or not known as of {v.asof}")
    row = rows.iloc[0]
    est = estimator_for(market, cfg)
    t = v.asof
    b = est.bond_index[isin]
    fm = FlowMatrix.from_flows([settled_flows(est.fixed[b], t)])
    res = batch_yield(fm, np.array([float(clean_price)]), clean=True)
    f = est.fixed[b].freq
    quote_spread = float("nan")
    if res.status[0] == STATUS_OK:
        eay = float(np.expm1(f * np.log1p(res.yields[0] / f)))
        quote_spread = eay - float(row["curve_eay"])
    s_hat, sig = float(row["spread"]), float(row["sigma_hat"])
    if not cfg.uncertainty.enabled:
        # No calibration exists without the uncertainty layer: no p-value can be given.
        nan = float("nan")
        return QuoteCheck(
            isin, t, float(clean_price), quote_spread, s_hat, sig, nan, nan, "", 0, "unavailable"
        )
    cal = _calibrator(est, method).calibration_at(day_key(t))
    gc = cal.groups[str(row["calib_group"])]
    # Devolatilised score, comparable with the (devolatilised) calibration scores.
    score = (
        abs(quote_spread - s_hat) / (sig * cal.scale)
        if np.isfinite(sig) and sig > 0
        else float("nan")
    )
    if not np.isfinite(score) or len(gc.scores) == 0:
        p, verdict = float("nan"), "unavailable"
    else:
        p = conformal_pvalue(gc.scores, score)
        if 1.0 / (len(gc.scores) + 1) > cfg.uncertainty.check_alpha:
            # Too few calibration scores: no quote could reach p <= check_alpha, so a
            # "consistent" verdict would carry no information.
            verdict = "unavailable"
        else:
            verdict = "consistent" if p > cfg.uncertainty.check_alpha else "suspicious"
    return QuoteCheck(
        isin,
        t,
        float(clean_price),
        quote_spread,
        s_hat,
        sig,
        score,
        p,
        gc.group,
        len(gc.scores),
        verdict,
    )
