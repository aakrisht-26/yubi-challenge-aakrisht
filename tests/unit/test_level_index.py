"""Daily market level index: jump absorption, robustness, stability, point-in-time, folds."""

from __future__ import annotations

import copy
import dataclasses

import numpy as np
import pytest

from ivengine import engine
from ivengine.config import EngineConfig, LevelIndexConfig
from ivengine.models.estimator import day_key
from ivengine.models.level import level_return
from minimarket import BASE_SPREAD, MiniMarket, Trade, standard_market

JUMP_DAY = 45
JUMP = 0.30
ON = EngineConfig()
OFF = dataclasses.replace(ON, level_index=dataclasses.replace(ON.level_index, enabled=False))


def _jump_market(jump: float = JUMP) -> MiniMarket:
    """Every trade from JUMP_DAY on has its spread scaled by (1 + jump)."""
    mm = standard_market(n_issuers=30, n_days=60, seed=7, trade_prob=0.5)
    t0 = mm.quote_days[JUMP_DAY]
    for t in mm.trades:
        if t.date >= t0 and t.spread is not None:
            t.spread *= 1 + jump
    return mm


def _jump_absorbed(mm: MiniMarket, cfg: EngineConfig) -> float:
    """Mean share of the jump absorbed on the jump day by bonds that did not trade that day."""
    md = mm.market()
    t0, t_prev = mm.quote_days[JUMP_DAY], mm.quote_days[JUMP_DAY - 1]
    traded = {t.isin for t in mm.trades if t.date == t0}
    before = engine.value(t_prev, md, cfg).frame.set_index("isin")["spread"]
    after = engine.value(t0, md, cfg).frame.set_index("isin")["spread"]
    quiet = [i for i in after.index if i not in traded]
    assert len(quiet) >= 10
    move = (after[quiet] - before[quiet]) / (before[quiet] * JUMP)
    return float(move.mean())


def test_level_return_by_hand() -> None:
    cfg = LevelIndexConfig(kappa=1.0, min_obs=1)
    spread = np.array([0.0110, 0.0220, 0.0330, 0.0500])
    fitted = np.array([0.0100, 0.0200, 0.0300, 0.0100])  # +10%, +10%, +10%, +400%
    w = np.ones(4)
    g, n_eff = level_return(spread, fitted, w, cfg)
    # lower weighted median of (0.1, 0.1, 0.1, 4.0) is 0.1; n_eff = 4; shrink 4 / (4 + 1)
    assert n_eff == pytest.approx(4.0)
    assert g == pytest.approx(0.1 * 4 / 5)
    # Fitted spreads below the 10 bp floor (or negative) are left out.
    g2, n2 = level_return(np.array([0.0110, 0.0300]), np.array([0.0100, -0.0050]), np.ones(2), cfg)
    assert n2 == pytest.approx(1.0) and g2 == pytest.approx(0.1 / 2)
    assert level_return(np.array([np.nan]), np.array([0.01]), np.ones(1), cfg) == (0.0, 0.0)
    # Fewer than min_obs usable observations: carried forward.
    few = level_return(spread, fitted, w, LevelIndexConfig(min_obs=5))
    assert few[0] == 0.0 and few[1] == pytest.approx(4.0)


def test_valuations_of_non_traded_bonds_absorb_a_common_jump_on_the_same_day() -> None:
    mm = _jump_market()
    on = _jump_absorbed(mm, ON)
    off = _jump_absorbed(mm, OFF)
    # The index return is shrunk by n_eff / (n_eff + kappa), about 0.8 with ~30 prints a day.
    assert 0.7 <= on <= 1.05, on
    assert off < 0.15, off
    est = engine.estimator_for(mm.market(), ON)
    k0, k1 = day_key(mm.quote_days[JUMP_DAY - 1]), day_key(mm.quote_days[JUMP_DAY])
    assert est.level_at(k1) / est.level_at(k0) - 1 == pytest.approx(JUMP, abs=0.1)


def test_a_single_fat_finger_print_cannot_move_the_index() -> None:
    mm = standard_market(n_issuers=30, n_days=60, seed=3, trade_prob=0.5)
    day = mm.quote_days[40]
    dirty = copy.deepcopy(mm)
    victim = next(t for t in dirty.trades if t.date == day)
    dirty.trades.append(Trade("FAT0001", day, victim.isin, 0.0800, 2e8))  # +500 bp or more
    k = day_key(day)
    clean_i = engine.estimator_for(mm.market(), ON).level_at(k)
    dirty_i = engine.estimator_for(dirty.market(), ON).level_at(k)
    assert abs(dirty_i / clean_i - 1) < 0.005


def test_a_market_without_jumps_is_unchanged_within_noise() -> None:
    """No common move: the index stays near 1 and accuracy against truth is unchanged within the
    trade noise (3 bp per print in this market)."""
    seed = 5
    mm = standard_market(n_issuers=30, n_days=60, seed=seed, trade_prob=0.5)
    md = mm.market()
    est = engine.estimator_for(md, ON)
    levels = [est.level_at(day_key(d)) for d in mm.quote_days]
    assert max(abs(x - 1) for x in levels) < 0.03
    # standard_market draws the issuer effects first from the same seed.
    rng = np.random.default_rng(seed)
    effect = {f"ISS{k:03d}": rng.normal(0, 0.002) for k in range(30)}
    rating = {i: r for i, _, r in mm.ratings}
    issuer = {s.isin: s.issuer for s in mm.specs}
    err: dict[str, list[np.ndarray]] = {"on": [], "off": []}
    for t in mm.quote_days[30::3]:
        for name, cfg in (("on", ON), ("off", OFF)):
            f = engine.value(t, md, cfg).frame
            truth = np.array(
                [BASE_SPREAD[rating[issuer[i]]] + effect[issuer[i]] for i in f["isin"]]
            )
            err[name].append(np.abs(f["spread"].to_numpy() - truth))
    mae_on = float(np.nanmean(np.concatenate(err["on"]))) * 1e4
    mae_off = float(np.nanmean(np.concatenate(err["off"]))) * 1e4
    assert mae_on - mae_off < 0.5, (mae_on, mae_off)


def test_index_at_t_ignores_data_after_t() -> None:
    mm = _jump_market()
    t = mm.quote_days[JUMP_DAY - 2]
    later = copy.deepcopy(mm)
    for tr in later.trades:
        if tr.date > t and tr.spread is not None:
            tr.spread *= 3.0
    a = engine.estimator_for(mm.market(), ON)
    b = engine.estimator_for(later.market(), ON)
    for d in mm.quote_days[: JUMP_DAY - 1]:
        assert a.level_at(day_key(d)) == b.level_at(day_key(d))


def test_holdout_folds_recompute_the_day_index_without_their_own_bonds() -> None:
    mm = _jump_market()
    t = mm.quote_days[JUMP_DAY]
    base = engine.holdout(t, mm.market(), ON)
    target = base.iloc[0]
    moved = copy.deepcopy(mm)
    for tr in moved.trades:
        if tr.date == t and tr.isin == target["isin"] and tr.spread is not None:
            tr.spread += 0.0010  # +10 bp: inside the outlier thresholds
    other = engine.holdout(t, moved.market(), ON)
    same_fold = base["fold"] == target["fold"]
    np.testing.assert_array_equal(
        base.loc[same_fold, "predicted_spread"].to_numpy(),
        other.loc[same_fold, "predicted_spread"].to_numpy(),
    )
    # The other folds see the moved print through the index and the surface.
    assert not np.array_equal(
        base.loc[~same_fold, "predicted_spread"].to_numpy(),
        other.loc[~same_fold, "predicted_spread"].to_numpy(),
    )
