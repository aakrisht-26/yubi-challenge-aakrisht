"""Seeded synthetic Indian corporate bond market with ground truth.

Every random draw comes from ``numpy.random.Generator`` objects spawned from one seed, one
independent stream per component (curve, quotes, issuers, bonds, events, spreads, trading,
contamination). Switching a deterministic feature on or off (for example the rate shock) does
not change the draws of any stream, so runs can be compared day by day.

Model (all parameters in :class:`ivengine.sim.config.SimConfig`):

- Risk-free: Nelson-Siegel factors follow mean-reverting AR(1) processes; quotes add i.i.d. noise.
- True spread (effective-annual basis) = base(rating) * sector multiplier + tenor term + seniority
  add-on + common factor * beta(rating) + issuer AR(1) + bond liquidity AR(1), floored.
- True yield: eay = eay_rf(remaining tenor) + spread, converted to the bond's own compounding.
  True clean prices come from :mod:`ivengine.bondmath`.
- Rating actions: daily Bernoulli draws with annual intensities; each adds a jump to the issuer
  AR(1) component.
- Issuer repricings (optional): persistent issuer-specific spread shifts with no rating action.
- Trading: per-bond Poisson intensity from issue size, rating, age and a heavy-tailed multiplier.
  Observed yield = true yield + noise that grows as the trade size shrinks.
- Contamination: fat-finger prints (gross price errors of a few points, or subtle yield
  errors of 40 to 120 bp repriced with bondmath) and exact duplicate records.
"""

from __future__ import annotations

import datetime as dt
import math
from dataclasses import dataclass

import numpy as np
import pandas as pd

from ivengine.bondmath import (
    DayCount,
    FixedRateBond,
    FlowMatrix,
    batch_clean_price,
    clean_price,
    settled_flows,
)
from ivengine.bondmath.daycount import shift_years
from ivengine.data.schema import RATING_SCALE
from ivengine.sim.config import SECTORS, SimConfig

N_STREAMS = 9
(
    STREAM_CURVE,
    STREAM_QUOTES,
    STREAM_ISSUERS,
    STREAM_BONDS,
    STREAM_EVENTS,
    STREAM_SPREADS,
    STREAM_TRADING,
    STREAM_CONTAMINATION,
    STREAM_REPRICING,
) = range(N_STREAMS)
"""SeedSequence children are fixed by their index, so adding a stream at the end leaves the draws
of the others unchanged."""

DAYS_PER_YEAR_BUSINESS = 252.0


@dataclass(frozen=True)
class SimResult:
    """Everything the simulator produced. Contract tables use the input-file columns."""

    business_days: tuple[dt.date, ...]
    bonds: pd.DataFrame
    rating_actions: pd.DataFrame
    trades: pd.DataFrame
    riskfree_quotes: pd.DataFrame
    fair_values: pd.DataFrame
    curve_params: pd.DataFrame
    events: pd.DataFrame


# --- helpers ------------------------------------------------------------------------------------


def business_days(start: dt.date, count: int) -> tuple[dt.date, ...]:
    """``count`` Monday-to-Friday dates from the first business day on or after ``start``."""
    out: list[dt.date] = []
    d = start
    while len(out) < count:
        if d.weekday() < 5:
            out.append(d)
        d += dt.timedelta(days=1)
    return tuple(out)


def nelson_siegel(
    tau: np.ndarray, level: float, slope: float, curv: float, lam: float
) -> np.ndarray:
    """Nelson-Siegel yield at tenor ``tau`` years (the curve's quote compounding)."""
    x = np.asarray(tau, dtype=float) / lam
    load = (1.0 - np.exp(-x)) / x
    return np.asarray(level + slope * load + curv * (load - np.exp(-x)))


def _eay_from(y: np.ndarray | float, freq: int | np.ndarray) -> np.ndarray:
    return np.asarray(np.expm1(freq * np.log1p(np.asarray(y) / freq)))


def _yield_from_eay(eay: np.ndarray | float, freq: int | np.ndarray) -> np.ndarray:
    return np.asarray(freq * np.expm1(np.log1p(np.asarray(eay)) / freq))


def isin_check_digit(body: str) -> str:
    """ISIN check digit (letters to numbers, then the Luhn algorithm) for an 11-character body."""
    digits = "".join(str(int(c, 36)) for c in body)
    total = 0
    for i, ch in enumerate(reversed(digits)):
        n = int(ch)
        if i % 2 == 0:
            n *= 2
            if n > 9:
                n -= 9
        total += n
    return str((10 - total % 10) % 10)


def _issuer_code(i: int) -> str:
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    a, rem = divmod(i, 26 * 100)
    b, num = divmod(rem, 100)
    return f"{alphabet[a % 26]}{alphabet[b]}{num:02d}"


def _ar1(
    rng: np.random.Generator, n_days: int, n_series: int, phi: float, vol: float
) -> np.ndarray:
    """Zero-mean AR(1) paths of shape (n_days, n_series), started from the stationary law."""
    out = np.empty((n_days, n_series))
    x = rng.standard_normal(n_series) * vol / math.sqrt(1.0 - phi * phi)
    for t in range(n_days):
        x = phi * x + vol * rng.standard_normal(n_series)
        out[t] = x
    return out


# --- main ---------------------------------------------------------------------------------------


def generate_market(config: SimConfig, seed: int) -> SimResult:
    streams = [np.random.default_rng(s) for s in np.random.SeedSequence(seed).spawn(N_STREAMS)]
    cal = config.calendar
    days = business_days(cal.start_date, cal.horizon_days)
    n_days = len(days)
    day_index = {d: i for i, d in enumerate(days)}

    # --- risk-free curve ------------------------------------------------------------------------
    cc = config.curve
    rng = streams[STREAM_CURVE]
    means = np.array([cc.level_mean, cc.slope_mean, cc.curvature_mean])
    vols = np.array([cc.level_vol, cc.slope_vol, cc.curvature_vol])
    shocks = np.zeros(n_days)
    ev = config.events
    if ev.rate_shock_enabled and 0 <= ev.rate_shock_day < n_days:
        shocks[ev.rate_shock_day] = ev.rate_shock_size
    factors = np.empty((n_days, 3))
    x = means.copy()
    for t in range(n_days):
        x = means + cc.phi * (x - means) + vols * rng.standard_normal(3)
        x[0] += shocks[t]
        factors[t] = x
    curve_params = pd.DataFrame(
        {
            "date": days,
            "level": factors[:, 0],
            "slope": factors[:, 1],
            "curvature": factors[:, 2],
            "decay_lambda": cc.decay_lambda,
            "rate_shock": shocks,
        }
    )
    tenors = np.array(cc.tenors)
    qrng = streams[STREAM_QUOTES]
    quote_rows = []
    for t, d in enumerate(days):
        ys = nelson_siegel(tenors, factors[t, 0], factors[t, 1], factors[t, 2], cc.decay_lambda)
        ys = ys + cc.quote_noise * qrng.standard_normal(len(tenors))
        quote_rows += [
            (d, float(tau), float(y), cc.quote_compounding)
            for tau, y in zip(tenors, ys, strict=True)
        ]
    riskfree = pd.DataFrame(
        quote_rows, columns=["quote_date", "tenor_years", "yield", "compounding_freq"]
    )

    # --- issuers --------------------------------------------------------------------------------
    ic = config.issuers
    rng = streams[STREAM_ISSUERS]
    n_iss = ic.count
    sector_idx = rng.choice(len(SECTORS), size=n_iss, p=_norm(ic.sector_weights))
    ordinal0 = rng.choice(len(RATING_SCALE), size=n_iss, p=_norm(ic.rating_weights)) + 1
    psu = sector_idx == SECTORS.index("PSU")
    ordinal0 = np.where(psu, np.minimum(ordinal0, ic.psu_max_ordinal), ordinal0)
    issuer_ids = [f"ISS{i + 1:03d}" for i in range(n_iss)]

    # --- rating actions and issuer jumps -------------------------------------------------------
    rng = streams[STREAM_EVENTS]
    ordinal = np.empty((n_days, n_iss), dtype=np.int64)
    jumps = np.zeros((n_days, n_iss))
    p_down = 1.0 - math.exp(-ev.downgrade_intensity / DAYS_PER_YEAR_BUSINESS)
    p_up = 1.0 - math.exp(-ev.upgrade_intensity / DAYS_PER_YEAR_BUSINESS)
    current = ordinal0.copy()
    rating_rows = [
        (iid, cal.start_date - dt.timedelta(days=ic.initial_rating_lead_days), RATING_SCALE[o - 1])
        for iid, o in zip(issuer_ids, ordinal0, strict=True)
    ]
    event_rows: list[tuple[dt.date, str, str, str, str, float]] = []
    for t, d in enumerate(days):
        u_down = rng.random(n_iss)
        u_up = rng.random(n_iss)
        two = rng.random(n_iss) < ev.two_notch_share
        for i in range(n_iss):
            notches = 0
            if u_down[i] < p_down and current[i] < len(RATING_SCALE):
                notches = 2 if two[i] else 1
            elif u_up[i] < p_up and current[i] > 1:
                notches = -1
            if notches:
                new = int(min(max(current[i] + notches, 1), len(RATING_SCALE)))
                kind = "rating_downgrade" if notches > 0 else "rating_upgrade"
                jumps[t, i] = ev.downgrade_jump if notches > 0 else ev.upgrade_jump
                rating_rows.append((issuer_ids[i], d, RATING_SCALE[new - 1]))
                event_rows.append((d, kind, issuer_ids[i], "", "", float(new - current[i])))
                current[i] = new
        ordinal[t] = current
    rating_actions = pd.DataFrame(rating_rows, columns=["issuer_id", "effective_date", "rating"])

    # --- spread components ----------------------------------------------------------------------
    sc = config.spreads
    rng = streams[STREAM_SPREADS]
    factor = np.empty(n_days)
    f_state = 0.0
    stress = np.zeros(n_days)
    if ev.credit_stress_enabled and 0 <= ev.credit_stress_day < n_days:
        stress[ev.credit_stress_day] = ev.credit_stress_size
    f_eps = rng.standard_normal(n_days)
    for t in range(n_days):
        f_state = sc.factor_phi * f_state + sc.factor_vol * f_eps[t] + stress[t]
        factor[t] = f_state
    issuer_eps = rng.standard_normal((n_days, n_iss))
    issuer_ar = np.empty((n_days, n_iss))
    state = rng.standard_normal(n_iss) * sc.issuer_vol / math.sqrt(1 - sc.issuer_phi**2)
    for t in range(n_days):
        state = sc.issuer_phi * state + sc.issuer_vol * issuer_eps[t] + jumps[t]
        issuer_ar[t] = state

    # --- bonds ----------------------------------------------------------------------------------
    bc = config.bonds
    rng = streams[STREAM_BONDS]
    counts = rng.integers(bc.per_issuer_min, bc.per_issuer_max + 1, size=n_iss)
    bond_rows: list[dict[str, object]] = []
    for i in range(n_iss):
        code = _issuer_code(i)
        for k in range(int(counts[i])):
            new_issue = rng.random() < bc.new_issue_share
            if sector_idx[i] == SECTORS.index("PSU") and rng.random() < bc.long_psu_share:
                tenor = bc.long_tenor_years
            else:
                tenor = int(rng.choice(bc.tenor_years_choices, p=_norm(bc.tenor_years_weights)))
            if new_issue:
                issue_day = int(rng.integers(0, n_days))
                issue = days[issue_day]
            else:
                while True:
                    age_days = int(rng.uniform(0.25, bc.seasoned_max_age_years) * 365.25)
                    issue = cal.start_date - dt.timedelta(days=age_days)
                    if shift_years(issue, tenor) > cal.start_date + dt.timedelta(days=30):
                        break
                    tenor = int(rng.choice(bc.tenor_years_choices, p=_norm(bc.tenor_years_weights)))
            maturity = shift_years(issue, tenor)
            body = f"INE{code}07{k + 1:02d}"
            bond_rows.append(
                {
                    "isin": body + isin_check_digit(body),
                    "issuer_index": i,
                    "issuer_id": issuer_ids[i],
                    "sector": SECTORS[int(sector_idx[i])],
                    "seniority": str(
                        rng.choice(bc.seniority_choices, p=_norm(bc.seniority_weights))
                    ),
                    "coupon_freq": int(rng.choice(bc.freq_choices, p=_norm(bc.freq_weights))),
                    "day_count": str(
                        rng.choice(bc.day_count_choices, p=_norm(bc.day_count_weights))
                    ),
                    "issue_date": issue,
                    "maturity_date": maturity,
                    "face_value": bc.face_value,
                    "issue_size": float(
                        np.round(
                            bc.issue_size_median
                            * math.exp(bc.issue_size_sigma * rng.standard_normal()),
                            2,
                        )
                    ),
                    "eom": bool(rng.random() < bc.eom_share),
                    "zero_coupon": bool(rng.random() < bc.zero_coupon_share),
                    "coupon_noise": float(bc.seasoned_coupon_noise * rng.standard_normal()),
                    "new_issue": new_issue,
                }
            )
    bonds = pd.DataFrame(bond_rows)
    n_bonds = len(bonds)
    liq_scale = (
        sc.liquidity_reference_size / bonds["issue_size"].to_numpy()
    ) ** sc.liquidity_size_power
    liquidity = _ar1(rng, n_days, n_bonds, sc.liquidity_phi, sc.liquidity_vol) * liq_scale

    # --- issuer repricings (no rating action) ---------------------------------------------------
    if ev.repricing_days:
        if len(ev.repricing_days) != len(ev.repricing_sizes):
            raise ValueError("repricing_days and repricing_sizes must have the same length")
        rrng = streams[STREAM_REPRICING]
        taken: set[int] = set()
        for t_rep, size in zip(ev.repricing_days, ev.repricing_sizes, strict=True):
            if not 0 <= t_rep < n_days:
                continue
            ok = [
                i
                for i in range(n_iss)
                if counts[i] >= 2 and i not in taken and (size >= 0 or ordinal0[i] >= 6)
            ]
            if not ok:
                continue
            i = int(ok[int(rrng.integers(0, len(ok)))])
            taken.add(i)
            issuer_ar[t_rep:, i] += size
            event_rows.append((days[t_rep], "issuer_repricing", issuer_ids[i], "", "", size))

    sector_mult = np.array(sc.sector_multipliers)[sector_idx[bonds["issuer_index"].to_numpy()]]
    seniority_add = np.array(
        [sc.seniority_addons[bc.seniority_choices.index(s)] for s in bonds["seniority"]]
    )
    issuer_of = bonds["issuer_index"].to_numpy()
    freq = bonds["coupon_freq"].to_numpy()
    issue_dates = bonds["issue_date"].tolist()
    maturities = bonds["maturity_date"].tolist()

    def true_spread_and_yield(
        t: int, idx: np.ndarray, d: dt.date
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        o = ordinal[t, issuer_of[idx]]
        tau = np.array([(maturities[j] - d).days / 365.25 for j in idx])
        base = sc.base_aaa * np.exp(sc.base_growth * (o - 1))
        beta = 1.0 + sc.beta_per_notch * (o - 1)
        spread = (
            base * sector_mult[idx]
            + sc.tenor_slope * np.log1p(tau)
            + seniority_add[idx]
            + factor[t] * beta
            + issuer_ar[t, issuer_of[idx]]
            + liquidity[t, idx]
        )
        spread = np.maximum(spread, sc.floor)
        rf = nelson_siegel(
            np.maximum(tau, 1e-6), factors[t, 0], factors[t, 1], factors[t, 2], cc.decay_lambda
        )
        eay = _eay_from(rf, cc.quote_compounding) + spread
        return spread, _yield_from_eay(eay, freq[idx]), eay

    # Coupons: new issues at the fair yield on the issue day; seasoned bonds at the fair yield on
    # day 0 plus noise standing in for the rate history before the simulation starts.
    coupons = np.zeros(n_bonds)
    new_issue_flags: list[bool] = [bool(v) for v in bonds["new_issue"].tolist()]
    coupon_noise: list[float] = [float(v) for v in bonds["coupon_noise"].tolist()]
    zero_coupon: list[bool] = [bool(v) for v in bonds["zero_coupon"].tolist()]
    day_counts: list[str] = [str(v) for v in bonds["day_count"].tolist()]
    eoms: list[bool] = [bool(v) for v in bonds["eom"].tolist()]
    faces: list[float] = [float(v) for v in bonds["face_value"].tolist()]
    for j in range(n_bonds):
        d = issue_dates[j]
        is_new = new_issue_flags[j]
        t = day_index[d] if is_new else 0
        _, y, _ = true_spread_and_yield(t, np.array([j]), d if is_new else days[0])
        c = float(y[0]) + (0.0 if is_new else coupon_noise[j])
        c = max(round(c / bc.coupon_rounding) * bc.coupon_rounding, bc.coupon_rounding)
        coupons[j] = 0.0 if zero_coupon[j] else round(c, 6)
    bonds["coupon_rate"] = coupons
    fixed = [
        FixedRateBond(
            coupon_rate=float(coupons[j]),
            freq=int(freq[j]),
            day_count=DayCount.parse(day_counts[j]),
            issue_date=issue_dates[j],
            maturity_date=maturities[j],
            face=faces[j],
            eom=eoms[j],
        )
        for j in range(n_bonds)
    ]

    # --- daily fair values and trades -----------------------------------------------------------
    tc = config.trading
    trng = streams[STREAM_TRADING]
    size_factor = (bonds["issue_size"].to_numpy() / bc.issue_size_median) ** tc.size_power
    tail = np.exp(tc.heavy_tail_sigma * trng.standard_normal(n_bonds) - tc.heavy_tail_sigma**2 / 2)
    never = trng.random(n_bonds) < tc.never_trade_share
    static_intensity = np.where(
        never, 0.0, tc.base_intensity * tc.intensity_multiplier * size_factor * tail
    )

    fv_rows: list[tuple[dt.date, str, float, float, float, float, str]] = []
    trade_rows: list[tuple[str, dt.date, str, float, float]] = []
    isins = bonds["isin"].tolist()
    trade_obs: list[tuple[int, float]] = []  # (bond index, observed yield) per trade
    for t, d in enumerate(days):
        alive = np.array(
            [j for j in range(n_bonds) if issue_dates[j] <= d < maturities[j]], dtype=np.int64
        )
        if alive.size == 0:
            continue
        spread, fair_y, _ = true_spread_and_yield(t, alive, d)
        flows = [settled_flows(fixed[j], d) for j in alive]
        fm = FlowMatrix.from_flows(flows)
        clean = batch_clean_price(fm, fair_y)
        for k, j in enumerate(alive):
            fv_rows.append(
                (
                    d,
                    isins[j],
                    float(fair_y[k]),
                    float(spread[k]),
                    float(clean[k]),
                    float(fm.accrued[k]),
                    RATING_SCALE[int(ordinal[t, issuer_of[j]]) - 1],
                )
            )
        o = ordinal[t, issuer_of[alive]]
        age = np.array([(d - issue_dates[j]).days / 365.25 for j in alive])
        lam = (
            static_intensity[alive]
            * np.exp(-tc.rating_decay * (o - 1))
            * (1.0 + tc.new_issue_boost * np.exp(-age / tc.new_issue_decay_years))
        )
        n_trades = trng.poisson(lam)
        rows_k = np.repeat(np.arange(alive.size), n_trades)
        if rows_k.size == 0:
            continue
        sizes = np.round(
            tc.trade_size_median * np.exp(tc.trade_size_sigma * trng.standard_normal(rows_k.size)),
            -5,
        )
        sizes = np.maximum(sizes, 1e5)
        sd = np.minimum(tc.yield_noise * np.sqrt(tc.trade_size_median / sizes), tc.yield_noise_cap)
        eps = trng.standard_normal(rows_k.size)
        obs_y = fair_y[rows_k] + (sd * eps if tc.noise_enabled else 0.0)
        sub = FlowMatrix(
            fm.amounts[rows_k],
            fm.times[rows_k],
            fm.mask[rows_k],
            fm.freq[rows_k],
            fm.accrued[rows_k],
        )
        prices = batch_clean_price(sub, obs_y)
        for m, row in enumerate(rows_k.tolist()):
            trade_obs.append((int(alive[row]), float(obs_y[m])))
            trade_rows.append(
                (
                    f"T{len(trade_rows) + 1:08d}",
                    d,
                    isins[alive[row]],
                    float(prices[m]),
                    float(sizes[m]),
                )
            )

    trades = pd.DataFrame(
        trade_rows, columns=["trade_id", "trade_date", "isin", "clean_price", "notional"]
    )

    # --- contamination --------------------------------------------------------------------------
    cont = config.contamination
    crng = streams[STREAM_CONTAMINATION]
    n_trades_total = len(trades)
    u_fat = crng.random(n_trades_total)
    u_dup = crng.random(n_trades_total)
    u_kind = crng.random(n_trades_total)
    u_size = crng.random(n_trades_total)
    sign = np.where(crng.random(n_trades_total) < 0.5, -1.0, 1.0)
    if cont.enabled:
        fat = u_fat < cont.fat_finger_rate
        gross = u_kind < cont.fat_finger_gross_share
        prices = trades["clean_price"].to_numpy().copy()
        for n in np.flatnonzero(fat):
            tid, d_trade, isin, _, _ = trade_rows[n]
            if gross[n]:
                g = cont.gross_points_min + u_size[n] * (
                    cont.gross_points_max - cont.gross_points_min
                )
                shift = float(sign[n] * g)
                prices[n] += shift
                kind = "fat_finger_price"
            else:
                g = cont.subtle_yield_min + u_size[n] * (
                    cont.subtle_yield_max - cont.subtle_yield_min
                )
                shift = float(sign[n] * g)
                j_bond, y_obs = trade_obs[n]
                prices[n] = clean_price(fixed[j_bond], d_trade, y_obs + shift)
                kind = "fat_finger_yield"
            event_rows.append((d_trade, kind, "", isin, tid, shift))
        trades["clean_price"] = prices
        dup = u_dup < cont.duplicate_rate
        dups = trades[dup]
        for tid, d, isin in dups[["trade_id", "trade_date", "isin"]].itertuples(index=False):
            event_rows.append((d, "duplicate_record", "", str(isin), str(tid), 0.0))
        trades = pd.concat([trades, dups], ignore_index=True)
        trades = trades.sort_values(["trade_date", "trade_id"], kind="stable").reset_index(
            drop=True
        )

    if shocks.any():
        t_shock = int(np.argmax(shocks != 0))
        event_rows.append((days[t_shock], "rate_shock", "", "", "", float(shocks[t_shock])))
    if stress.any():
        t_stress = int(np.argmax(stress != 0))
        event_rows.append((days[t_stress], "credit_stress", "", "", "", float(stress[t_stress])))
    events = pd.DataFrame(
        event_rows, columns=["date", "event_type", "issuer_id", "isin", "trade_id", "value"]
    ).sort_values(["date", "event_type", "issuer_id", "isin", "trade_id"], kind="stable")

    fair_values = pd.DataFrame(
        fv_rows,
        columns=[
            "date",
            "isin",
            "fair_yield",
            "fair_spread",
            "fair_clean_price",
            "fair_accrued",
            "rating",
        ],
    )
    contract_bonds = bonds[
        [
            "isin",
            "issuer_id",
            "sector",
            "seniority",
            "coupon_rate",
            "coupon_freq",
            "day_count",
            "issue_date",
            "maturity_date",
            "face_value",
            "issue_size",
            "eom",
        ]
    ].sort_values("isin", kind="stable")
    return SimResult(
        business_days=days,
        bonds=contract_bonds.reset_index(drop=True),
        rating_actions=rating_actions.sort_values(
            ["issuer_id", "effective_date"], kind="stable"
        ).reset_index(drop=True),
        trades=trades,
        riskfree_quotes=riskfree,
        fair_values=fair_values,
        curve_params=curve_params,
        events=events.reset_index(drop=True),
    )


def _norm(weights: tuple[float, ...]) -> np.ndarray:
    w = np.asarray(weights, dtype=float)
    return np.asarray(w / w.sum())
