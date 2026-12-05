"""Stage (b) corroboration: isolated bad prints stay rejected, real issuer repricings enter the fit.

The mini-market tests build exact timelines (a pending print, its confirmation, fat fingers); the
last test is the independent review's reproduction: a +150 bp repricing of the most traded issuer
of a simulated calm market, with no rating action.
"""

from __future__ import annotations

import copy
import dataclasses
import datetime as dt
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from ivengine import engine, flags
from ivengine.bondmath import FlowMatrix, batch_clean_price, settled_flows
from ivengine.config import EngineConfig
from ivengine.data import MarketData, load_market_data
from ivengine.models.estimator import NEVER, business_day, day_key
from ivengine.sim import SimConfig, run_simulation
from minimarket import MiniMarket, Trade, standard_market

JUMP = 0.015
ISSUER = "ISS004"


def _issuer_isins(mm: MiniMarket, issuer: str) -> list[str]:
    return [s.isin for s in mm.specs if s.issuer == issuer]


def _repriced(mm: MiniMarket, start: int, plan: dict[int, list[int]]) -> MiniMarket:
    """``ISSUER`` reprices by JUMP on day ``start``: its later trades are replaced by ``plan``
    (day index -> indices of its bonds that trade that day, at the old level plus JUMP)."""
    out = copy.deepcopy(mm)
    isins = _issuer_isins(out, ISSUER)
    days = out.quote_days
    level = {
        i: float(np.mean([x.spread for x in out.trades if x.isin == i and x.spread is not None]))
        for i in isins
    }
    out.trades = [x for x in out.trades if not (x.isin in isins and x.date >= days[start])]
    for day, bonds in plan.items():
        for j in bonds:
            out.trades.append(Trade(f"R{day:03d}{j}", days[day], isins[j], level[isins[j]] + JUMP))
    return out


def _with_fat_finger(mm: MiniMarket, isin: str, day: dt.date, tid: str) -> None:
    """Replace the bond's prints on ``day`` by one print 300 bp off its usual level."""
    normal = next(x for x in mm.trades if x.isin == isin and x.spread is not None)
    mm.trades = [x for x in mm.trades if not (x.isin == isin and x.date == day)]
    mm.trades.append(Trade(tid, day, isin, (normal.spread or 0.0) + 0.03, 5e7))


def _flags_of(v: engine.Valuations, issuer: str) -> set[str]:
    rows = v.frame[v.frame["issuer_id"] == issuer]
    return {f for s in rows["flags"] for f in s.split("|") if f}


def _row_of(md: MarketData, isin: str, day: dt.date) -> int:
    est = engine.estimator_for(md, EngineConfig())
    est.advance(day_key(day))
    rows = [r for r in range(len(est.o_day)) if est.o_date[r] == day]
    return next(r for r in rows if est.isins[est.o_bond[r]] == isin)


@pytest.fixture(scope="module")
def base() -> MiniMarket:
    return standard_market(n_days=44)


def test_pending_print_is_confirmed_by_the_next_print_and_only_from_that_day(
    base: MiniMarket,
) -> None:
    # Day 30: only bond 0 trades, at +150 bp (a candidate). Day 31: no trade of the issuer.
    # Day 32: bond 1 trades at +150 bp and confirms day 30's print.
    mm = _repriced(base, 30, {30: [0], 32: [1], 34: [0, 1], 36: [0], 38: [1], 40: [0, 1]})
    md = mm.market()
    days = mm.quote_days
    est = engine.estimator_for(md, EngineConfig())
    p = _row_of(md, _issuer_isins(mm, ISSUER)[0], days[30])
    q = _row_of(md, _issuer_isins(mm, ISSUER)[1], days[32])

    v30 = engine.value(days[30], md)
    assert flags.OUTLIER_PENDING in _flags_of(v30, ISSUER)
    assert p in [o.row for o in v30.diagnostics["outliers_stage_b"]]
    v31 = engine.value(days[31], md)
    assert flags.OUTLIER_PENDING in _flags_of(v31, ISSUER)
    v32 = engine.value(days[32], md)
    assert flags.REPRICING_ABSORBED in _flags_of(v32, ISSUER)
    assert flags.OUTLIER_PENDING not in _flags_of(v32, ISSUER)
    assert est.o_clean_from[p] == day_key(days[32])
    assert est.o_clean_from[q] == day_key(days[32])
    assert p in [o.row for o in v32.diagnostics["outliers_confirmed"]]
    assert [o for o in v32.diagnostics["outliers_stage_b"] if o.row == p] == []
    # The repricing is in the value from the confirming day on, and in no earlier value.
    issuer = v32.frame["issuer_id"] == ISSUER
    before = engine.value(days[29], md).frame
    jump_bp = (v32.frame.loc[issuer, "spread"].mean() - before.loc[issuer, "spread"].mean()) * 1e4
    assert jump_bp > 0.8 * JUMP * 1e4
    assert (v31.frame.loc[issuer, "spread"] - before.loc[issuer, "spread"]).abs().max() * 1e4 < 20


def test_confirmation_never_reaches_back_before_the_confirming_day(base: MiniMarket) -> None:
    mm = _repriced(base, 30, {30: [0], 32: [1], 34: [0, 1], 36: [0], 38: [1], 40: [0, 1]})
    full = mm.market()
    days = mm.quote_days
    engine.value(days[-1], full)  # process every day first, so later confirmations exist
    for t in (days[30], days[31]):
        cut = full.as_of(t)
        pd.testing.assert_frame_equal(engine.value(t, full).frame, engine.value(t, cut).frame)
        pd.testing.assert_frame_equal(engine.holdout(t, full), engine.holdout(t, cut))


def test_holdout_fold_does_not_enter_its_own_fit_through_a_confirmation(
    base: MiniMarket,
) -> None:
    # On day 32 bond 1's print is the only evidence that confirms bond 0's day-30 print. Bond 1's
    # hold-out prediction must not depend on its own day-32 print in any way: nudged, or moved
    # back to the old level (no confirmation at all).
    plan = {30: [0], 32: [1], 34: [0, 1]}
    mm = _repriced(base, 30, plan)
    days = mm.quote_days
    isin1 = _issuer_isins(mm, ISSUER)[1]

    def predicted(m: MiniMarket) -> float:
        h = engine.holdout(days[32], m.market()).set_index("isin")
        return float(h.at[isin1, "predicted_spread"])

    ref = predicted(mm)
    for delta in (0.002, -0.002, -JUMP):
        other = copy.deepcopy(mm)
        for x in other.trades:
            if x.isin == isin1 and x.date == days[32] and x.spread is not None:
                x.spread += delta
        assert predicted(other) == pytest.approx(ref, abs=1e-15)


def test_isolated_fat_finger_stays_rejected_and_barely_moves_other_bonds(base: MiniMarket) -> None:
    days = base.quote_days
    isin = _issuer_isins(base, ISSUER)[0]
    clean = copy.deepcopy(base)
    clean.trades = [x for x in clean.trades if not (x.isin == isin and x.date == days[30])]
    bad = copy.deepcopy(clean)
    _with_fat_finger(bad, isin, days[30], "FAT")
    clean_md, bad_md = clean.market(), bad.market()
    v30 = engine.value(days[30], bad_md)
    assert flags.OUTLIER_PENDING in _flags_of(v30, ISSUER)
    for t in (days[30], days[-1]):
        a = engine.value(t, clean_md).frame
        b = engine.value(t, bad_md).frame
        others = a["isin"] != isin
        assert (a.loc[others, "spread"] - b.loc[others, "spread"]).abs().max() * 1e4 < 0.5
    est = engine.estimator_for(bad_md, EngineConfig())
    fat = next(
        r
        for r in range(len(est.o_day))
        if est.o_date[r] == days[30] and est.isins[est.o_bond[r]] == isin
    )
    assert est.o_clean_from[fat] == NEVER
    assert not est.repricings
    last = engine.value(days[-1], bad_md)
    assert flags.OUTLIER_PENDING not in _flags_of(last, ISSUER)
    assert fat in [o.row for o in last.diagnostics["outliers_stage_b"]]


def test_two_fat_fingers_on_unrelated_issuers_do_not_confirm_each_other(base: MiniMarket) -> None:
    days = base.quote_days
    bad = copy.deepcopy(base)
    picks = [_issuer_isins(base, "ISS004")[0], _issuer_isins(base, "ISS007")[0]]
    for n, isin in enumerate(picks):
        _with_fat_finger(bad, isin, days[30], f"FAT{n}")
    md = bad.market()
    v = engine.value(days[-1], md)
    est = engine.estimator_for(md, EngineConfig())
    rejected = {est.isins[est.o_bond[o.row]] for o in v.diagnostics["outliers_stage_b"]}
    assert set(picks) <= rejected
    assert not v.diagnostics["outliers_confirmed"]
    assert not est.repricings


def test_same_day_prints_of_two_bonds_confirm_a_repricing_on_its_first_day(
    base: MiniMarket,
) -> None:
    mm = _repriced(base, 30, {30: [0, 1], 33: [0], 36: [1]})
    md = mm.market()
    days = mm.quote_days
    v = engine.value(days[30], md)
    assert flags.REPRICING_ABSORBED in _flags_of(v, ISSUER)
    assert not v.diagnostics["outliers_stage_b"] or all(
        o.date != days[30] for o in v.diagnostics["outliers_stage_b"]
    )
    issuer = v.frame["issuer_id"] == ISSUER
    before = engine.value(days[29], md).frame
    moved_bp = (v.frame.loc[issuer, "spread"] - before.loc[issuer, "spread"]) * 1e4
    assert (moved_bp > 0.8 * JUMP * 1e4).all()
    assert (moved_bp < 1.2 * JUMP * 1e4).all()


def test_corroboration_switched_off_rejects_every_candidate(base: MiniMarket) -> None:
    mm = _repriced(base, 30, {30: [0, 1], 33: [0], 36: [1]})
    cfg = EngineConfig()
    off = dataclasses.replace(
        cfg, observations=dataclasses.replace(cfg.observations, outlier_confirm=False)
    )
    v = engine.value(mm.quote_days[-1], mm.market(), off)
    assert not v.diagnostics["outliers_confirmed"]
    assert len(v.diagnostics["outliers_stage_b"]) >= 4


# --- the independent review's reproduction --------------------------------------------------------

D0 = 150
WINDOW = EngineConfig().observations.outlier_confirm_days


def _shift_issuer(src: Path, dst_market: Path) -> tuple[MarketData, str, dt.date]:
    """Copy of a simulated market in which every trade of the issuer with the most trades from
    business day D0 on is moved by JUMP of effective annual yield (repriced with bondmath)."""
    md, _ = load_market_data(src)
    est = engine.estimator_for(md, EngineConfig())
    est.advance(10**9)
    assert est.observations is not None
    tr = est.observations.trades
    tr = tr[tr["status"] == "ok"]
    days = sorted(set(tr["date"]))
    d0 = days[D0]
    issuer_of = md.bonds.set_index("isin")["issuer_id"]
    post = tr[tr["date"] >= d0]
    issuer = str(issuer_of.loc[post["isin"]].value_counts().index[0])
    ra = md.rating_actions
    assert not ((ra["issuer_id"] == issuer) & (ra["effective_date"] >= pd.Timestamp(d0))).any()
    raw = pd.read_csv(src / "trades.csv", dtype=str)
    yld = tr.set_index("trade_id")["yield"]
    sel, flows, ys = [], [], []
    for i in range(len(raw)):
        tid, isin = raw.at[i, "trade_id"], raw.at[i, "isin"]
        d = dt.date.fromisoformat(raw.at[i, "trade_date"])
        if issuer_of[isin] != issuer or d < d0 or tid not in yld.index:
            continue
        bond = est.fixed[est.bond_index[isin]]
        f = bond.freq
        eay = (1 + float(yld.loc[tid]) / f) ** f - 1 + JUMP
        sel.append(i)
        ys.append(f * ((1 + eay) ** (1 / f) - 1))
        flows.append(settled_flows(bond, d))
    prices = batch_clean_price(FlowMatrix.from_flows(flows), np.array(ys))
    for i, p in zip(sel, prices, strict=True):
        raw.at[i, "clean_price"] = repr(float(p))
    dst_market.mkdir()
    for name in ("bonds.csv", "rating_actions.csv", "riskfree_quotes.csv"):
        (dst_market / name).write_bytes((src / name).read_bytes())
    raw.to_csv(dst_market / "trades.csv", index=False, lineterminator="\n")
    shifted, _ = load_market_data(dst_market)
    return shifted, issuer, d0


@pytest.fixture(scope="module")
def review_market(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, str, dt.date]:
    root = tmp_path_factory.mktemp("review")
    cfg = SimConfig()
    cfg = dataclasses.replace(cfg, calendar=dataclasses.replace(cfg.calendar, horizon_days=200))
    run_simulation(root / "calm", 11, "calm", cfg)
    _, issuer, d0 = _shift_issuer(root / "calm", root / "shifted")
    return root / "shifted", issuer, d0


def _scores(path: Path, issuer: str, d0: dt.date, cfg: EngineConfig) -> dict[str, float]:
    """Every observation of ``issuer`` from d0 + WINDOW + 2 business days on, against the 90%
    interval of the same day's valuation and of the previous business day's valuation."""
    md, _ = load_market_data(path)
    est = engine.estimator_for(md, cfg)
    est.advance(10**9)
    assert est.observations is not None
    obs = est.observations.obs
    issuer_of = md.bonds.set_index("isin")["issuer_id"]
    obs = obs[obs["isin"].map(issuer_of) == issuer]
    quote_days = sorted(set(md.riskfree_quotes["quote_date"].dt.date))
    same, prev, err = [], [], []
    for t in sorted(set(obs["date"])):
        if business_day(t) - business_day(d0) < WINDOW + 2:
            continue
        today = obs[obs["date"] == t]
        v_t = engine.value(t, md, cfg).frame.set_index("isin")
        v_p = engine.value(quote_days[quote_days.index(t) - 1], md, cfg).frame.set_index("isin")
        for isin, s in zip(today["isin"], today["spread"], strict=True):
            same.append(v_t.at[isin, "spread_lo_90"] <= s <= v_t.at[isin, "spread_hi_90"])
            if isin in v_p.index:
                prev.append(v_p.at[isin, "spread_lo_90"] <= s <= v_p.at[isin, "spread_hi_90"])
                err.append(abs(v_p.at[isin, "spread"] - s) * 1e4)
    return {
        "n": float(len(same)),
        "same_day_in_90": float(np.mean(same)),
        "next_day_in_90": float(np.mean(prev)),
        "next_day_mae_bp": float(np.mean(err)),
    }


def test_review_repricing_converges_within_the_confirmation_window(
    review_market: tuple[Path, str, dt.date],
) -> None:
    path, issuer, d0 = review_market
    s = _scores(path, issuer, d0, EngineConfig())
    assert s["n"] >= 30
    # From d0 + window + 2 business days on, the issuer's prints lie inside the 90% intervals of
    # the same day's and the previous day's valuations about as often as the level says (before
    # the fix: never), and the previous day's valuation misses them by about as much as an
    # ordinary bond's (the 150 bp move is gone from the errors).
    assert s["same_day_in_90"] >= 0.8
    assert s["next_day_in_90"] >= 0.75
    assert s["next_day_mae_bp"] < 20.0


def test_review_repricing_stays_unpriced_without_corroboration(
    review_market: tuple[Path, str, dt.date],
) -> None:
    # The behaviour the review found: with corroboration off, every print after the jump is
    # rejected and the issuer stays at its old level.
    path, issuer, d0 = review_market
    cfg = EngineConfig()
    off = dataclasses.replace(
        cfg, observations=dataclasses.replace(cfg.observations, outlier_confirm=False)
    )
    s = _scores(path, issuer, d0, off)
    assert s["next_day_in_90"] < 0.1
    assert s["next_day_mae_bp"] > 100.0
