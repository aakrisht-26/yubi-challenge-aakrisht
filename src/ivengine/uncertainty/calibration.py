"""Conformal calibration at a valuation date: split, Mondrian groups and adaptive alpha.

Calibration set for valuation date t: the hold-out scores of the observation days in the
``calib_window_days`` business days strictly before t (no score dated t or later is used).

Mondrian: one calibration set per staleness group (<=5, 6-20, 21-60, >60 business days since the
previous observation, never traded before). Per group and level the quantile comes from the first
rung of this ladder that gives a finite quantile:

1. the group's own scores in the standard window, if it has at least ``calib_min_group``;
2. the group's own scores in the extended window (``calib_window_max`` business days);
3. for the illiquid groups (>60 and never), their merged scores: standard window with at least
   ``calib_min_group`` scores, else the extended window;
4. the pooled scores of the standard window, flagged GROUP_POOLED;
5. none: the bounds are NaN and the bond is flagged INSUFFICIENT_CALIBRATION.

``source`` records the rung per level ("<group>", "<group>:extended", "illiquid",
"illiquid:extended", "pooled", "none"). Every window ends strictly before t.

Adaptive conformal inference (ACI, batch form) runs per group and level over observation days in
date order. With alpha_t the level used on day t and miss_t the share of day t's hold-out scores in
the group above the quantile actually applied,

    alpha_(t+1) = clip(alpha_t + gamma (alpha - miss_t), alpha_min, alpha_max)

Days whose applied quantile is infinite do not update alpha. The state used at t is the one after
the last observation day before t. Finally the quantiles are made non-decreasing across levels
(cumulative maximum), because separate adaptive alphas can break the nesting.

Volatility filter (``vol_filter``, see volatility.py): every score of day d is divided by the
stress factor m_d computed from the days strictly before d, and the calibration at t carries
``scale`` = m_t. Quantiles, Mondrian groups, ACI, nesting and p-values all work on the
devolatilised scores; an interval is s_hat +/- q~ sigma_hat m_t.
"""

from __future__ import annotations

import bisect
import datetime as dt
import math
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np
import pandas as pd
from numpy.typing import NDArray

from ivengine import flags as fl
from ivengine.config import UncertaintyConfig
from ivengine.uncertainty.conformal import GROUPS, POOLED, conformal_quantile, nest
from ivengine.uncertainty.volatility import StressFactor

FloatArray = NDArray[np.float64]
ScoresFn = Callable[[int], tuple[NDArray[np.object_], FloatArray]]


def calibration_start(key: int, business_days: int) -> int:
    """Calendar key of the first day of the ``business_days`` business days before ``key``."""
    d = dt.date.fromordinal(key)
    start = np.busday_offset(np.datetime64(d), -business_days, roll="forward")
    return pd.Timestamp(start).date().toordinal()


@dataclass(frozen=True)
class GroupCalibration:
    group: str
    source: tuple[str, ...]
    """Per level, the rung used: "<group>", "<group>:extended", "illiquid",
    "illiquid:extended", "pooled" or "none"."""
    n: int
    """Scores in the set used at the 90% level (or the first level)."""
    quantiles: FloatArray
    alphas: FloatArray
    scores: FloatArray
    """Sorted scores of the set used for p-values (group if usable, else pooled)."""
    flags: frozenset[str]
    ref_source: str = ""
    """The rung used at the reference (90%) level."""


@dataclass(frozen=True)
class Calibration:
    key: int
    levels: tuple[float, ...]
    groups: dict[str, GroupCalibration]
    n_pooled: int
    scale: float = 1.0
    """Stress factor m_t multiplying every interval half-width (1.0 without the filter)."""


class Calibrator:
    """Calibration state for one estimator and method."""

    def __init__(
        self, cfg: UncertaintyConfig, obs_days: Callable[[], list[int]], scores_fn: ScoresFn
    ) -> None:
        self.cfg = cfg
        self._obs_days = obs_days
        self._scores_fn = scores_fn
        self._raw: dict[int, tuple[NDArray[np.object_], FloatArray]] = {}
        self._scores: dict[int, tuple[NDArray[np.object_], FloatArray]] = {}
        self.stress: StressFactor | None = (
            StressFactor(
                cfg.vol_lambda,
                cfg.vol_min_scores,
                cfg.calib_window_days,
                obs_days,
                lambda k: self.raw_scores(k)[1],
            )
            if cfg.vol_filter
            else None
        )
        self.levels = tuple(sorted(cfg.levels))
        self._alpha_nominal = np.array([1.0 - lv for lv in self.levels])
        state_groups = GROUPS if cfg.mondrian else (POOLED,)
        self._alpha = {g: self._alpha_nominal.copy() for g in state_groups}
        self._clipped = {g: np.zeros(len(self.levels), dtype=bool) for g in state_groups}
        self._aci_keys: list[int] = []
        self._aci_states: list[dict[str, tuple[FloatArray, NDArray[np.bool_]]]] = []
        self._memo: dict[int, Calibration] = {}

    def raw_scores(self, key: int) -> tuple[NDArray[np.object_], FloatArray]:
        """Finite hold-out scores of observation day ``key`` and their groups."""
        if key not in self._raw:
            groups, scores = self._scores_fn(key)
            ok = np.isfinite(scores)
            self._raw[key] = (groups[ok], scores[ok])
        return self._raw[key]

    def scale_at(self, key: int) -> float:
        """Stress factor m_t for valuation date ``key`` (1.0 without the filter)."""
        return 1.0 if self.stress is None else self.stress.at(key)

    def scores(self, key: int) -> tuple[NDArray[np.object_], FloatArray]:
        """Calibration scores of day ``key``: raw, or divided by m_key with the filter."""
        if key not in self._scores:
            groups, raw = self.raw_scores(key)
            self._scores[key] = (groups, raw / self.scale_at(key))
        return self._scores[key]

    def _window_scores(
        self, key: int, window: int | None = None
    ) -> tuple[NDArray[np.object_], FloatArray]:
        start = calibration_start(key, self.cfg.calib_window_days if window is None else window)
        days = [d for d in self._obs_days() if start <= d < key]
        if not days:
            return np.zeros(0, dtype=object), np.zeros(0)
        parts = [self.scores(d) for d in days]
        return np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts])

    def _calibrate(
        self, key: int, alpha: dict[str, FloatArray], clipped: dict[str, NDArray[np.bool_]]
    ) -> Calibration:
        cfg = self.cfg
        groups, scores = self._window_scores(key)
        pooled = np.sort(scores)
        if cfg.mondrian:
            ext_groups, ext_scores = self._window_scores(
                key, max(cfg.calib_window_max, cfg.calib_window_days)
            )
            illiquid = np.isin(groups, cfg.illiquid_groups)
            ext_illiquid = np.isin(ext_groups, cfg.illiquid_groups)
            merged_std = np.sort(scores[illiquid])
            merged_ext = np.sort(ext_scores[ext_illiquid])
        out: dict[str, GroupCalibration] = {}
        level_ref = self.levels.index(0.9) if 0.9 in self.levels else 0
        for g in GROUPS:
            state = g if cfg.mondrian else POOLED
            a = alpha[state]
            # The ladder of candidate sets: (source label, sorted scores, needs min count).
            rungs: list[tuple[str, FloatArray, bool]] = []
            if cfg.mondrian:
                rungs.append((g, np.sort(scores[groups == g]), True))
                rungs.append((f"{g}:extended", np.sort(ext_scores[ext_groups == g]), False))
                if g in cfg.illiquid_groups:
                    rungs.append(("illiquid", merged_std, True))
                    rungs.append(("illiquid:extended", merged_ext, False))
            rungs.append((POOLED, pooled, False))
            q = np.empty(len(a))
            src: list[str] = []
            used: list[FloatArray] = []
            flags: set[str] = set()
            for i, ai in enumerate(a):
                chosen = ("none", pooled, math.inf)
                for label, arr, needs_min in rungs:
                    if needs_min and len(arr) < cfg.calib_min_group:
                        continue
                    qi = conformal_quantile(arr, ai)
                    if np.isfinite(qi):
                        chosen = (label, arr, qi)
                        break
                label, arr, qi = chosen
                q[i] = qi
                src.append(label)
                used.append(arr)
                if label == POOLED and cfg.mondrian:
                    flags.add(fl.GROUP_POOLED)
                if label == "none":
                    flags.add(fl.INSUFFICIENT_CALIBRATION)
            if clipped[state].any():
                flags.add(fl.ALPHA_CLIPPED)
            ref_scores = used[level_ref] if used else pooled
            out[g] = GroupCalibration(
                g,
                tuple(src),
                len(ref_scores),
                nest(q),
                a.copy(),
                ref_scores,
                frozenset(flags),
                src[level_ref] if src else "none",
            )
        return Calibration(key, self.levels, out, len(pooled), self.scale_at(key))

    def _advance_aci(self, key: int) -> tuple[dict[str, FloatArray], dict[str, NDArray[np.bool_]]]:
        """ACI state after every observation day before ``key``."""
        if not self.cfg.aci:
            fixed = {g: self._alpha_nominal.copy() for g in self._alpha}
            return fixed, {g: np.zeros(len(self.levels), dtype=bool) for g in self._alpha}
        days = [d for d in self._obs_days() if d < key]
        for d in days:
            if self._aci_keys and d <= self._aci_keys[-1]:
                continue
            cal = self._calibrate(d, self._alpha, self._clipped)
            groups, scores = self.scores(d)
            for state in self._alpha:
                members = GROUPS if state == POOLED else (state,)
                mask = np.isin(groups, members)
                if not mask.any():
                    continue
                for i in range(len(self.levels)):
                    # The quantile applied to these scores (per group when Mondrian).
                    applied = (
                        np.array([cal.groups[g].quantiles[i] for g in groups[mask]])
                        if state == POOLED
                        else np.full(int(mask.sum()), cal.groups[state].quantiles[i])
                    )
                    finite = np.isfinite(applied)
                    if not finite.any():
                        continue
                    miss = float(np.mean(scores[mask][finite] > applied[finite]))
                    new = self._alpha[state][i] + self.cfg.aci_gamma * (
                        self._alpha_nominal[i] - miss
                    )
                    clipped = new < self.cfg.alpha_min or new > self.cfg.alpha_max
                    self._alpha[state][i] = min(max(new, self.cfg.alpha_min), self.cfg.alpha_max)
                    self._clipped[state][i] = clipped
            self._aci_keys.append(d)
            self._aci_states.append(
                {g: (self._alpha[g].copy(), self._clipped[g].copy()) for g in self._alpha}
            )
        j = bisect.bisect_left(self._aci_keys, key)
        if j == 0:
            return (
                {g: self._alpha_nominal.copy() for g in self._alpha},
                {g: np.zeros(len(self.levels), dtype=bool) for g in self._alpha},
            )
        snap = self._aci_states[j - 1]
        return {g: v[0] for g, v in snap.items()}, {g: v[1] for g, v in snap.items()}

    def calibration_at(self, key: int) -> Calibration:
        if key not in self._memo:
            alpha, clipped = self._advance_aci(key)
            self._memo[key] = self._calibrate(key, alpha, clipped)
        return self._memo[key]
