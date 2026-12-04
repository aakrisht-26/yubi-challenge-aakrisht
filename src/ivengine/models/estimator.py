"""Hierarchical spread estimator with memoized daily fits.

Observation days are processed in date order. For observation day d:

1. Outlier stage (b): residuals of day d's observations against the latest earlier fit
   (surface + issuer effect), r = s - S_prev(x) - u_prev(k). Within day d's cross-section,
   z = |r - median(r)| / max(1.4826 MAD, floor); an observation is dropped only if
   z > outlier_z AND |r| > outlier_abs_floor. A market-wide move shifts every r together, so
   the median moves with it and nothing is dropped.
2. The day's fit (see :meth:`Estimator._fit_core`): surface on the lookback window, issuer
   effects on the issuer window, bond residuals of day d, residual decay rho.

Every step for day d reads only observations dated on or before d, so a fit, once computed, is
reused by every later valuation and by the backtest (the FitHistory cache).

Valuation at t for a bond with features x (rating as of t):

    spread = S_t(x) + u_k(t) + e(t),   e(t) = e_last * rho^(business days since last observation)

with e_last = s_last - S_(t_last)(x_last) - u_k(t_last) from the bond's last clean observation.
"""

from __future__ import annotations

import bisect
import datetime as dt
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from ivengine.bondmath import DayCount, FixedRateBond
from ivengine.config import EngineConfig
from ivengine.curves import CurveBook
from ivengine.data import MarketData
from ivengine.data.schema import Seniority, rating_ordinal
from ivengine.models.level import DayReturns, day_returns, rating_band
from ivengine.models.matrix import MatrixFit, fit_matrix, tenor_bucket
from ivengine.models.observations import ObservationSet, build_observations
from ivengine.models.residual import ResidualDynamics, fit_autocov, fit_naive
from ivengine.models.shrinkage import IssuerEffects, issuer_effects, no_issuer_effects
from ivengine.models.surface import Surface, fit_surface

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]

EPOCH = np.datetime64("2000-01-03")  # a Monday
SENIORITY_INDEX = {s.value: i for i, s in enumerate(Seniority)}


def business_day(d: dt.date) -> int:
    """Business-day count (Mon-Fri) since 2000-01-03, used only for ages, decay and staleness.

    A weekend date gets the same count as the following Monday. Inclusion ("dated on or before
    t") always uses calendar day ordinals, never this count, so weekend records cannot leak
    across a valuation date.
    """
    return int(np.busday_count(EPOCH, np.datetime64(d)))


def day_key(d: dt.date) -> int:
    """Calendar day ordinal: the key for ordering, inclusion and the FitHistory."""
    return d.toordinal()


def window_start(d: dt.date, business_days: int) -> int:
    """Calendar ordinal of the first day of a window of ``business_days`` ending on d."""
    start = np.busday_offset(np.datetime64(d), -(business_days - 1), roll="backward")
    return day_key(pd.Timestamp(start).date())


@dataclass(frozen=True)
class DayFit:
    day: int
    """Calendar day ordinal of the valuation date."""
    surface: Surface | None
    issuer: IssuerEffects | None
    rho: float
    rho_default: bool
    n_pairs: int
    sigma2_e: float
    sigma2_noise: float
    n_window: int
    matrix: MatrixFit | None
    dynamics: ResidualDynamics | None = None
    median_notional: float = 1.0
    level: float = 1.0
    """Global market level index I_t at the fit (1.0 without the level index)."""
    band_levels: tuple[float, ...] = ()
    """Rating-band level indices I_b,t the window observations were rolled with."""


@dataclass
class FitHistory:
    """Memoized daily fits keyed by business-day ordinal."""

    fits: dict[int, DayFit] = field(default_factory=dict)
    hits: int = 0
    misses: int = 0

    def get(self, day: int) -> DayFit | None:
        fit = self.fits.get(day)
        if fit is None:
            self.misses += 1
        else:
            self.hits += 1
        return fit

    def put(self, fit: DayFit) -> None:
        self.fits[fit.day] = fit


@dataclass(frozen=True)
class OutlierRecord:
    date: dt.date
    isin: str
    stage: str
    residual_bp: float
    z: float


class Estimator:
    """Holds the observation table and the FitHistory for one MarketData and config."""

    def __init__(self, market: MarketData, config: EngineConfig) -> None:
        self.market = market
        self.cfg = config
        self.curves = CurveBook(market.riskfree_quotes, config.curve)
        b = market.bonds
        self.isins: list[str] = b["isin"].tolist()
        self.bond_index = {isin: i for i, isin in enumerate(self.isins)}
        self.fixed: list[FixedRateBond] = [
            FixedRateBond(
                coupon_rate=float(c),
                freq=int(f),
                day_count=DayCount.parse(str(dc)),
                issue_date=pd.Timestamp(i).date(),
                maturity_date=pd.Timestamp(m).date(),
                face=float(fv),
                eom=bool(e),
            )
            for c, f, dc, i, m, fv, e in zip(
                b["coupon_rate"].tolist(),
                b["coupon_freq"].tolist(),
                b["day_count"].tolist(),
                b["issue_date"].tolist(),
                b["maturity_date"].tolist(),
                b["face_value"].tolist(),
                b["eom"].tolist(),
                strict=True,
            )
        ]
        issuer_codes, self.issuer_names = pd.factorize(b["issuer_id"])
        self.bond_issuer = issuer_codes.astype(np.int64)
        self.n_issuers = len(self.issuer_names)
        sector_codes, self.sector_names = pd.factorize(b["sector"])
        self.bond_sector = sector_codes.astype(np.int64)
        self.n_sectors = len(self.sector_names)
        self.bond_seniority = np.array([SENIORITY_INDEX[s] for s in b["seniority"]], dtype=np.int64)
        self.bond_issue = np.array([f.issue_date for f in self.fixed], dtype="datetime64[D]")
        self.bond_maturity = np.array([f.maturity_date for f in self.fixed], dtype="datetime64[D]")
        self.bond_issuer_id: list[str] = b["issuer_id"].tolist()
        ra = market.rating_actions
        self._ratings: dict[int, tuple[list[int], list[int]]] = {}
        issuer_pos = {name: i for i, name in enumerate(self.issuer_names)}
        for issuer_id, g in ra.groupby("issuer_id", sort=False):
            k = issuer_pos.get(str(issuer_id))
            if k is None:
                continue
            days = [day_key(d.date()) for d in g["effective_date"]]
            ords = [rating_ordinal(r) for r in g["rating"]]
            self._ratings[k] = (days, ords)
        self.history = FitHistory()
        self.holdout_cache: dict[tuple[str, int], pd.DataFrame] = {}
        self._fold_fits: dict[tuple[int, int], DayFit] = {}
        self.calibrators: dict[str, Any] = {}
        self._built = False
        self._lvl_days: list[int] = []
        self._n_bands = len(config.level_index.band_edges) + 1
        self._lvl_values: list[FloatArray] = []
        """Per processed day: [global index, band 0 index, band 1 index, ...]."""
        self._lvl_prev: dict[int, DayFit | None] = {}
        self.level_returns: dict[int, DayReturns] = {}
        """Per observation day: the global and band index returns."""
        self.outliers: list[OutlierRecord] = []
        self.observations: ObservationSet | None = None

    # --- ratings --------------------------------------------------------------------------------

    def rating_ord(self, issuer: IntArray, day: int | IntArray) -> IntArray:
        """Point-in-time rating ordinal (0 = no rating) for issuers at business day(s)."""
        days = np.broadcast_to(np.asarray(day, dtype=np.int64), issuer.shape)
        out = np.zeros(issuer.shape, dtype=np.int64)
        for i, (k, d) in enumerate(zip(issuer.tolist(), days.tolist(), strict=True)):
            hist = self._ratings.get(k)
            if hist is None:
                continue
            j = bisect.bisect_right(hist[0], d)
            if j:
                out[i] = hist[1][j - 1]
        return out

    # --- observation table ----------------------------------------------------------------------

    def _build(self) -> None:
        if self._built:
            return
        bonds = {isin: self.fixed[i] for i, isin in enumerate(self.isins)}
        obsset = build_observations(self.market, self.curves, bonds, self.cfg.observations)
        self.observations = obsset
        o = obsset.obs
        self.o_date: list[dt.date] = o["date"].tolist()
        self.o_day = np.array([day_key(d) for d in self.o_date], dtype=np.int64)
        order = np.argsort(self.o_day, kind="stable")
        o = o.iloc[order].reset_index(drop=True)
        self.o_date = [self.o_date[i] for i in order]
        self.o_day = self.o_day[order]
        self.o_bd = np.array([business_day(d) for d in self.o_date], dtype=np.int64)
        self.o_bond = np.array([self.bond_index[i] for i in o["isin"]], dtype=np.int64)
        self.o_issuer = self.bond_issuer[self.o_bond]
        self.o_sector = self.bond_sector[self.o_bond]
        self.o_seniority = self.bond_seniority[self.o_bond]
        self.o_ord = self.rating_ord(self.o_issuer, self.o_day)
        self.o_tenor = o["tenor"].to_numpy(dtype=np.float64)
        self.o_lt = np.log1p(self.o_tenor)
        self.o_spread = o["spread"].to_numpy(dtype=np.float64)
        self.o_notional = o["notional"].to_numpy(dtype=np.float64)
        self.o_price = o["clean_price"].to_numpy(dtype=np.float64)
        self.o_ntrades = o["n_trades"].to_numpy(dtype=np.int64)
        self.o_disp = o["spread_dispersion"].to_numpy(dtype=np.float64)
        n = len(o)
        self.o_clean = np.zeros(n, dtype=bool)
        self.o_s_own = np.full(n, np.nan)
        self.o_u_own = np.full(n, np.nan)
        self.o_e_own = np.full(n, np.nan)
        self.o_prev = np.full(n, -1, dtype=np.int64)  # previous clean obs of the same bond
        self.o_level = np.full(n, np.nan)  # band level index of the observation's own day
        self.o_band = rating_band(self.o_ord, self.cfg.level_index.band_edges)
        self._last_clean = np.full(len(self.isins), -1, dtype=np.int64)
        self._bond_clean_rows: list[list[int]] = [[] for _ in self.isins]
        self._bond_clean_days: list[list[int]] = [[] for _ in self.isins]
        self.obs_days = np.unique(self.o_day)
        self._next = 0
        self._last_fit: DayFit | None = None
        self._built = True

    # --- daily processing -----------------------------------------------------------------------

    def advance(self, upto_day: int) -> None:
        """Process every observation day <= upto_day not yet processed."""
        self._build()
        while self._next < len(self.obs_days) and self.obs_days[self._next] <= upto_day:
            self._process(int(self.obs_days[self._next]))
            self._next += 1

    def _rows_on(self, day: int) -> IntArray:
        lo = int(np.searchsorted(self.o_day, day, "left"))
        hi = int(np.searchsorted(self.o_day, day, "right"))
        return np.arange(lo, hi, dtype=np.int64)

    def _process(self, d: int) -> None:
        cfg = self.cfg.observations
        rows = self._rows_on(d)
        level_prev = self._level_at(d)
        # Provisional, until day d's return is known.
        self.o_level[rows] = level_prev[1 + self.o_band[rows]]
        final_prev = self._last_fit
        cand = rows[(self.o_ord[rows] > 0) & np.isfinite(self.o_spread[rows])]
        if cand.size:
            prev = self._last_fit
            if prev is None or prev.surface is None or prev.issuer is None:
                self.o_clean[cand] = True
                prev = self._fit_core(d)
                self.o_clean[cand] = False
            if prev.surface is not None and prev.issuer is not None:
                s = prev.surface.value(
                    self.o_ord[cand], self.o_sector[cand], self.o_seniority[cand], self.o_lt[cand]
                )
                r = self.o_spread[cand] - s - prev.issuer.u[self.o_issuer[cand]]
                med = float(np.median(r))
                mad = float(np.median(np.abs(r - med)))
                scale = max(1.4826 * mad, cfg.outlier_min_scale_bp * 1e-4)
                z = np.abs(r - med) / scale
                drop = (z > cfg.outlier_z) & (np.abs(r) > cfg.outlier_abs_floor_bp * 1e-4)
            else:
                z = np.zeros(cand.size)
                r = np.zeros(cand.size)
                drop = np.zeros(cand.size, dtype=bool)
            for i in np.flatnonzero(drop):
                row = int(cand[i])
                self.outliers.append(
                    OutlierRecord(
                        self.o_date[row],
                        self.isins[self.o_bond[row]],
                        "b",
                        float(r[i] * 1e4),
                        float(z[i]),
                    )
                )
            keep = cand[~drop]
            self.o_clean[keep] = True
            for row in keep.tolist():
                bnd = int(self.o_bond[row])
                self.o_prev[row] = self._last_clean[bnd]
                self._last_clean[bnd] = row
                self._bond_clean_rows[bnd].append(row)
                self._bond_clean_days[bnd].append(d)
        ret = self._day_return(d, rows[self.o_clean[rows]], final_prev)
        level = level_prev * (1.0 + ret.vector())
        self.o_level[rows] = level[1 + self.o_band[rows]]
        self._lvl_days.append(d)
        self._lvl_values.append(level)
        self._lvl_prev[d] = final_prev
        self.level_returns[d] = ret
        fit = self._fit_core(d, store=True)
        self.history.put(fit)
        self._last_fit = fit

    # --- market level index ---------------------------------------------------------------------

    def _no_return(self) -> DayReturns:
        return DayReturns(0.0, 0.0, np.zeros(self._n_bands), np.zeros(self._n_bands))

    def _day_return(self, d: int, rows: IntArray, prev: DayFit | None) -> DayReturns:
        """Global and band index returns of day d from ``rows`` against the previous final fit
        (models/level.py)."""
        lc = self.cfg.level_index
        if not lc.enabled or prev is None or prev.surface is None or prev.issuer is None:
            return self._no_return()
        if rows.size == 0:
            return self._no_return()
        fitted = (
            prev.surface.value(
                self.o_ord[rows], self.o_sector[rows], self.o_seniority[rows], self.o_lt[rows]
            )
            + prev.issuer.u[self.o_issuer[rows]]
        )
        w = self._weights(rows, d, self.cfg.surface.half_life_days)
        return day_returns(self.o_spread[rows], fitted, w, self.o_band[rows], lc)

    def _level_at(self, d: int, exclude: IntArray | None = None) -> FloatArray:
        """[I_t, I_band0,t, ...]: the indices after the last processed observation day <= d.

        With ``exclude`` and d an observation day, day d's returns are recomputed without the
        excluded rows (hold-out folds never inform their own level).
        """
        ones = np.ones(1 + self._n_bands)
        j = bisect.bisect_right(self._lvl_days, d)
        if j == 0:
            return ones
        if exclude is not None and exclude.size and self._lvl_days[j - 1] == d:
            base = self._lvl_values[j - 2] if j >= 2 else ones
            today = self._rows_on(d)
            today = today[self.o_clean[today] & ~np.isin(today, exclude)]
            ret = self._day_return(d, today, self._lvl_prev.get(d))
            out: FloatArray = base * (1.0 + ret.vector())
            return out
        return self._lvl_values[j - 1]

    def level_at(self, d: int) -> float:
        """Global market level index at calendar day d (1.0 when the index is switched off)."""
        self.advance(d)
        return float(self._level_at(d)[0]) if self.cfg.level_index.enabled else 1.0

    def band_levels_at(self, d: int) -> FloatArray:
        """Rating-band level indices at calendar day d (ones when the index is switched off)."""
        self.advance(d)
        if not self.cfg.level_index.enabled:
            return np.ones(self._n_bands)
        out: FloatArray = self._level_at(d)[1:].copy()
        return out

    def fold_fit(self, day: int, fold: int, exclude: IntArray) -> DayFit:
        """The day's fit without the rows of one hold-out fold, memoized per (day, fold).

        Folds are a deterministic function of the day's clean observations (sorted isin order),
        so the same (day, fold) always excludes the same rows, whatever the method.
        """
        key = (day, fold)
        fit = self._fold_fits.get(key)
        if fit is None:
            fit = self._fit_core(day, exclude=exclude)
            self._fold_fits[key] = fit
        return fit

    def fit_at(self, day: int) -> DayFit:
        """The fit as of a business day (observation day or not), memoized."""
        self.advance(day)
        fit = self.history.get(day)
        if fit is None:
            fit = self._fit_core(day)
            self.history.put(fit)
        return fit

    def latest_fit_before(self, day: int) -> DayFit | None:
        days = [k for k in self.history.fits if k < day]
        return self.history.fits[max(days)] if days else None

    # --- the daily fit --------------------------------------------------------------------------

    def _weights(self, rows: IntArray, d: int, half_life: float) -> FloatArray:
        """Notional weight times 0.5^(age / half_life), age in business days."""
        sc = self.cfg.surface
        med = float(np.median(self.o_notional[rows])) if rows.size else 1.0
        nw = np.clip(
            np.sqrt(self.o_notional[rows] / med), sc.notional_weight_min, sc.notional_weight_max
        )
        age = business_day(dt.date.fromordinal(d)) - self.o_bd[rows]
        out: FloatArray = nw * 0.5 ** (age / half_life)
        return out

    def _window(self, d: int, lookback: int, exclude: IntArray | None) -> IntArray:
        start = window_start(dt.date.fromordinal(d), lookback)
        lo = int(np.searchsorted(self.o_day, start, "left"))
        hi = int(np.searchsorted(self.o_day, d, "right"))
        rows = np.arange(lo, hi, dtype=np.int64)
        rows = rows[self.o_clean[rows]]
        if exclude is not None and exclude.size:
            rows = rows[~np.isin(rows, exclude)]
        return rows

    def _fit_core(self, d: int, exclude: IntArray | None = None, store: bool = False) -> DayFit:
        sc, ic, rc = self.cfg.surface, self.cfg.issuer, self.cfg.residual
        rows = self._window(d, sc.lookback_days, exclude)
        w = self._weights(rows, d, sc.half_life_days)
        level = 1.0
        bands: tuple[float, ...] = ()
        y = self.o_spread[rows]
        if self.cfg.level_index.enabled:
            # Roll every earlier observation to day d's level of its own rating band; day-d
            # observations stay as they are.
            lv = self._level_at(d, exclude)
            level, bands = float(lv[0]), tuple(float(x) for x in lv[1:])
            factor = lv[1 + self.o_band[rows]] / self.o_level[rows]
            y = y * np.where(self.o_day[rows] == d, 1.0, factor)
        surface = fit_surface(
            self.o_ord[rows],
            self.o_sector[rows],
            self.o_seniority[rows],
            self.o_lt[rows],
            y,
            w,
            self.n_sectors,
            sc,
        )
        if surface is None:
            return DayFit(
                d,
                None,
                None,
                rc.rho_default,
                True,
                0,
                0.0,
                0.0,
                0,
                None,
                level=level,
                band_levels=bands,
            )
        today = rows[self.o_day[rows] == d]
        s_loc = self.o_s_own.copy()
        s_loc[today] = surface.value(
            self.o_ord[today], self.o_sector[today], self.o_seniority[today], self.o_lt[today]
        )
        rows_i = self._window(d, ic.lookback_days, exclude)
        rows_i = rows_i[np.isfinite(s_loc[rows_i])]
        w_i = self._weights(rows_i, d, ic.half_life_days)
        r = self.o_spread[rows_i] - s_loc[rows_i]
        issuer = issuer_effects(self.o_issuer[rows_i], r, w_i, self.n_issuers, ic)
        if not ic.enabled:
            issuer = no_issuer_effects(issuer)
        e_loc = self.o_e_own.copy()
        e_loc[today] = self.o_spread[today] - s_loc[today] - issuer.u[self.o_issuer[today]]

        prev = self.o_prev[rows_i]
        in_window = np.zeros(len(self.o_day), dtype=bool)
        in_window[rows_i] = True
        has_prev = prev >= 0
        ok_pair = has_prev.copy()
        ok_pair[has_prev] = in_window[prev[has_prev]]
        gap = np.where(ok_pair, self.o_bd[rows_i] - self.o_bd[np.maximum(prev, 0)], 0)
        ok_pair &= (gap > 0) & (gap <= rc.pair_max_gap_days)
        e2 = e_loc[rows_i[ok_pair]]
        e1 = e_loc[prev[ok_pair]]
        fin = np.isfinite(e1) & np.isfinite(e2)
        lags = gap[ok_pair][fin].astype(np.float64)

        e_win = e_loc[rows]
        fin_w = np.isfinite(e_win)
        sigma2_e = float(np.average(e_win[fin_w] ** 2, weights=w[fin_w])) if fin_w.any() else 0.0
        disp = self.o_disp[rows]
        sigma2_noise = float(np.median(disp[np.isfinite(disp)])) if np.isfinite(disp).any() else 0.0
        if rc.method == "naive":
            dynamics = fit_naive(e1[fin], e2[fin], lags, sigma2_e, sigma2_noise, rc)
        else:
            e_i = e_loc[rows_i]
            c0 = float(np.mean(e_i[np.isfinite(e_i)] ** 2)) if np.isfinite(e_i).any() else 0.0
            dynamics = fit_autocov(e1[fin], e2[fin], lags, c0, rc)
        median_notional = float(np.median(self.o_notional[rows]))
        matrix = fit_matrix(
            self.o_ord[rows],
            tenor_bucket(self.o_tenor[rows], self.cfg.matrix.tenor_edges),
            self.o_spread[rows],
            w,
            len(self.cfg.matrix.tenor_edges) + 1,
        )
        if store:
            self.o_s_own[today] = s_loc[today]
            self.o_u_own[today] = issuer.u[self.o_issuer[today]]
            self.o_e_own[today] = e_loc[today]
        return DayFit(
            d,
            surface,
            issuer,
            dynamics.rho,
            dynamics.default,
            dynamics.n_pairs,
            dynamics.sigma2_e,
            dynamics.sigma2_eta,
            len(rows),
            matrix,
            dynamics,
            median_notional,
            level,
            bands,
        )

    # --- per-bond history -----------------------------------------------------------------------

    def last_clean_row(self, bond: int, day: int, strictly_before: bool = False) -> int:
        """Last clean observation row of ``bond`` dated <= day (< day if strictly_before)."""
        days = self._bond_clean_days[bond]
        j = bisect.bisect_left(days, day) if strictly_before else bisect.bisect_right(days, day)
        return self._bond_clean_rows[bond][j - 1] if j else -1
