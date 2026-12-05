"""Full decomposition of one bond's valuation (``ivengine explain``).

For the hier method on date t the spread is

    s = S_t(rating, sector, seniority, tenor) + u_issuer + e_bond

    S_t = beta[rating] + gamma[sector] + eta[seniority] + (d0 + d1 * ordinal) * log(1 + tenor)
    u_issuer = (sum of the issuer's weighted residuals) / (W_issuer + kappa)
    e_bond   = rho^lag * s_factor * e_last

and the interval half-width at level 1 - alpha is q_(group, level) * sigma_hat * m_t with

    sigma_hat^2 = var_surface + var_issuer + var_residual(lag) + sigma2_eta.

Every number is read from the same estimator, fit and calibration that ``engine.value`` used,
and the decomposition is checked to add up to the reported spread.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

from ivengine import engine
from ivengine import flags as fl
from ivengine.config import EngineConfig
from ivengine.data import MarketData
from ivengine.data.market import DateLike, to_timestamp
from ivengine.data.schema import RATING_SCALE
from ivengine.models.estimator import business_day, day_key
from ivengine.models.level import rating_band
from ivengine.models.surface import EXTRAPOLATED, INTERPOLATED, OBSERVED
from ivengine.uncertainty.intervals import level_tag

_STATUS = {OBSERVED: "observed", INTERPOLATED: "interpolated", EXTRAPOLATED: "extrapolated"}
SENIORITIES = ("senior_secured", "senior_unsecured", "subordinated")


def _f(x: Any) -> float | None:
    """Plain float, or None for missing and non-finite values."""
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _band_label(band: int, edges: tuple[int, ...]) -> str:
    lo = 1 if band == 0 else edges[band - 1] + 1
    hi = edges[band] if band < len(edges) else len(RATING_SCALE)
    return f"{RATING_SCALE[lo - 1]} to {RATING_SCALE[hi - 1]}"


def explain(
    isin: str, asof: DateLike, market: MarketData, config: EngineConfig | None = None
) -> dict[str, Any]:
    """Every component of the hier valuation of ``isin`` as of ``asof``.

    Raises KeyError if the bond is unknown or not alive on ``asof``.
    """
    cfg = config or EngineConfig()
    t = to_timestamp(asof).date()
    view = market.as_of(t)
    v = engine.value(t, view, cfg, "hier")
    rows = v.frame[v.frame["isin"] == isin]
    if rows.empty:
        raise KeyError(f"{isin!r} is not alive or not known as of {t}")
    row = rows.iloc[0]
    est = engine.estimator_for(view, cfg)
    key, d = day_key(t), business_day(t)
    fit = est.fit_at(key)
    b = est.bond_index[isin]
    bond = est.fixed[b]
    o = int(row["rating_ordinal"])
    tau = float(row["tenor_years"])
    lt = math.log1p(tau)
    sec, sen = int(est.bond_sector[b]), int(est.bond_seniority[b])
    doc: dict[str, Any] = {
        "isin": isin,
        "asof": str(t),
        "method": "hier",
        "bond": {
            "issuer_id": est.bond_issuer_id[b],
            "sector": str(est.sector_names[sec]),
            "seniority": SENIORITIES[sen],
            "rating": RATING_SCALE[o - 1] if o > 0 else None,
            "rating_ordinal": o,
            "coupon_rate": bond.coupon_rate,
            "coupon_freq": bond.freq,
            "day_count": str(bond.day_count.value),
            "maturity_date": str(bond.maturity_date),
            "tenor_years": tau,
        },
    }

    lookup = est.curves.lookup(t)
    doc["curve"] = {
        "quote_date": str(lookup.quote_date) if lookup.quote_date else None,
        "model": None if lookup.curve is None else lookup.curve.model,
        "fit_rmse_bp": None if lookup.curve is None else _f(lookup.curve.rmse_bp),
        "rate_at_tenor_eay": _f(row["curve_eay"]),
    }

    surf = fit.surface
    if surf is not None and o > 0:
        rating_eff = float(surf.rating_effect[o])
        sector_eff = float(surf.sector_effect[sec])
        senior_eff = float(surf.seniority_effect[sen])
        tenor_term = float((surf.d0 + surf.d1 * o) * lt)
        doc["surface"] = {
            "rating_effect": rating_eff,
            "rating_status": _STATUS[int(surf.rating_status[o])],
            "rating_window_weight": float(surf.rating_weight[o]),
            "sector_effect": sector_eff,
            "sector_seen": bool(surf.sector_seen[sec]),
            "seniority_effect": senior_eff,
            "tenor_term": tenor_term,
            "d0": float(surf.d0),
            "d1": float(surf.d1),
            "total": rating_eff + sector_eff + senior_eff + tenor_term,
            "observations": int(surf.n_obs),
        }
    else:
        doc["surface"] = None

    edges = cfg.level_index.band_edges
    band = int(rating_band(np.array([max(o, 1)]), edges)[0])
    doc["level_index"] = {
        "enabled": cfg.level_index.enabled,
        "global": _f(fit.level),
        "band": _band_label(band, edges),
        "band_value": _f(fit.band_levels[band]) if band < len(fit.band_levels) else None,
        "note": "window observations were rolled to this level before the surface fit",
    }

    iss = fit.issuer
    if iss is not None:
        k = int(est.bond_issuer[b])
        w = float(iss.weight[k])
        doc["issuer"] = {
            "effect": float(iss.u[k]),
            "window_weight": w,
            "kappa": float(iss.kappa),
            "shrinkage_weight": w / (w + float(iss.kappa)),
            "posterior_variance": float(iss.variance(np.array([k]))[0]),
        }
    else:
        doc["issuer"] = None

    dyn = engine._dynamics(est, fit)
    last = est.last_clean_row(b, key)
    traded = last >= 0 and cfg.residual.enabled
    residual: dict[str, Any] = {
        "method": dyn.method,
        "rho": float(dyn.rho),
        "rho_is_default": bool(dyn.default),
        "sigma2_e": float(dyn.sigma2_e),
        "sigma2_eta": float(dyn.sigma2_eta),
        "traded": bool(last >= 0),
        "effect": _f(row["residual_effect"]),
    }
    if traded:
        lag = float(d - est.o_bd[last])
        sc = cfg.surface
        n_eff = float(
            np.clip(
                math.sqrt(float(est.o_notional[last]) / max(fit.median_notional, 1e-300)),
                sc.notional_weight_min,
                sc.notional_weight_max,
            )
        )
        s_factor = float(dyn.shrink(np.array([n_eff]))[0])
        e_last = float(est.o_e_own[last])
        residual.update(
            {
                "last_trade_date": str(est.o_date[last]),
                "lag_business_days": lag,
                "last_residual": e_last,
                "notional_weight": n_eff,
                "signal_to_noise_factor": s_factor,
                "decay": float(dyn.rho**lag),
                "predicted": float(dyn.rho**lag * s_factor * e_last),
            }
        )
    doc["residual"] = residual

    doc["point"] = {
        "spread": _f(row["spread"]),
        "yield": _f(row["yield"]),
        "yield_eay": _f(row["yield_eay"]),
        "clean_price": _f(row["clean_price"]),
        "dirty_price": _f(row["dirty_price"]),
        "accrued": _f(row["accrued"]),
        "modified_duration": _f(row["modified_duration"]),
        "dv01": _f(row["dv01"]),
    }
    parts = [doc["surface"]["total"] if doc["surface"] else None]
    parts += [_f(row["issuer_effect"]), residual["effect"]]
    doc["point"]["components_sum"] = (
        sum(p for p in parts if p is not None) if None not in parts else None
    )

    var = {k: _f(row[k]) for k in ("var_surface", "var_issuer", "var_residual", "var_noise")}
    doc["variance"] = {**var, "sigma_hat": _f(row["sigma_hat"])}

    unc: dict[str, Any] = {"enabled": cfg.uncertainty.enabled}
    if cfg.uncertainty.enabled and "calib_group" in row.index:
        cal = engine._calibrator(est, "hier").calibration_at(key)
        gc = cal.groups[str(row["calib_group"])]
        unc.update(
            {
                "stress_factor": float(cal.scale),
                "staleness_group": gc.group,
                "calib_source": gc.ref_source,
                "calib_n": int(gc.n),
                "levels": [],
            }
        )
        for j, level in enumerate(cal.levels):
            tag = level_tag(level)
            unc["levels"].append(
                {
                    "level": level,
                    "source": gc.source[j],
                    "alpha_eff": _f(gc.alphas[j]),
                    "quantile": _f(gc.quantiles[j]),
                    "half_width_spread": _f(gc.quantiles[j] * row["sigma_hat"] * cal.scale),
                    "spread": [_f(row.get(f"spread_lo_{tag}")), _f(row.get(f"spread_hi_{tag}"))],
                    "yield": [_f(row.get(f"yield_lo_{tag}")), _f(row.get(f"yield_hi_{tag}"))],
                    "clean_price": [
                        _f(row.get(f"price_lo_{tag}")),
                        _f(row.get(f"price_hi_{tag}")),
                    ],
                }
            )
        unc["grade"] = row.get("grade")
    doc["uncertainty"] = unc
    names = [f for f in str(row["flags"]).split("|") if f and row["flags"] == row["flags"]]
    doc["flags"] = [{"flag": f, "meaning": fl.MEANINGS.get(f, "")} for f in names]
    return doc


def _bp(x: float | None, digits: int = 1) -> str:
    return "n/a" if x is None else f"{x * 1e4:.{digits}f} bp"


def _num(x: float | None, digits: int = 4) -> str:
    return "n/a" if x is None else f"{x:.{digits}f}"


def render(doc: dict[str, Any]) -> list[str]:
    """Plain-text lines of :func:`explain`'s result."""
    bd = doc["bond"]
    out = [
        f"{doc['isin']} as of {doc['asof']} (method {doc['method']})",
        f"  issuer {bd['issuer_id']}, {bd['sector']}, {bd['seniority']}, rating "
        f"{bd['rating'] or 'none'}, coupon {bd['coupon_rate']:.4%} ({bd['coupon_freq']}/yr, "
        f"{bd['day_count']}), maturity {bd['maturity_date']} ({bd['tenor_years']:.2f}y)",
        "",
        "Risk-free curve",
        f"  quote date {doc['curve']['quote_date']}, model {doc['curve']['model']}, fit RMSE "
        f"{_num(doc['curve']['fit_rmse_bp'], 2)} bp",
        f"  rate at the bond's tenor (effective annual): {_num(doc['curve']['rate_at_tenor_eay'])}",
        "",
        "Spread = surface + issuer effect + bond residual",
    ]
    s = doc["surface"]
    if s is None:
        out.append("  surface: none (no fit or no rating)")
    else:
        out += [
            f"  surface {_bp(s['total'])} from {s['observations']} window observations:",
            f"    rating effect     {_bp(s['rating_effect'])} ({s['rating_status']}, window "
            f"weight {s['rating_window_weight']:.1f})",
            f"    sector effect     {_bp(s['sector_effect'])}"
            + ("" if s["sector_seen"] else " (sector not seen in the window)"),
            f"    seniority effect  {_bp(s['seniority_effect'])}",
            f"    tenor term        {_bp(s['tenor_term'])} = (d0 {_bp(s['d0'], 2)} + d1 "
            f"{_bp(s['d1'], 2)} x ordinal) x log(1 + tenor)",
        ]
    lv = doc["level_index"]
    out.append(
        f"  level index: band {lv['band']} at {_num(lv['band_value'])}, global "
        f"{_num(lv['global'])} ({lv['note']})"
        if lv["enabled"]
        else "  level index: switched off"
    )
    i = doc["issuer"]
    if i is not None:
        out.append(
            f"  issuer effect {_bp(i['effect'])}: shrinkage weight W / (W + kappa) = "
            f"{i['window_weight']:.2f} / ({i['window_weight']:.2f} + {i['kappa']:.2f}) = "
            f"{i['shrinkage_weight']:.3f}"
        )
    r = doc["residual"]
    if r.get("lag_business_days") is not None:
        out.append(
            f"  bond residual {_bp(r['effect'])} = rho^lag x s x e_last = {r['rho']:.4f}^"
            f"{r['lag_business_days']:.0f} x {r['signal_to_noise_factor']:.3f} x "
            f"{_bp(r['last_residual'])} (last trade {r['last_trade_date']}"
            + (", rho is the configured default)" if r["rho_is_default"] else ")")
        )
    else:
        out.append(f"  bond residual {_bp(r['effect'])} (no trade to carry forward)")
    p = doc["point"]
    out += [
        f"  spread {_bp(p['spread'], 2)} (components add to {_bp(p['components_sum'], 2)})",
        f"  yield {_num(p['yield'])} (effective annual {_num(p['yield_eay'])}), clean price "
        f"{_num(p['clean_price'])}, dirty {_num(p['dirty_price'])}, accrued "
        f"{_num(p['accrued'])}",
        f"  modified duration {_num(p['modified_duration'], 3)}, DV01 {_num(p['dv01'], 5)}",
        "",
        "Scale sigma_hat^2 = var_surface + var_issuer + var_residual + sigma2_eta",
    ]
    va = doc["variance"]
    sd = [
        f"{k} {_bp(None if va[k] is None else math.sqrt(va[k]))} sd"
        for k in ("var_surface", "var_issuer", "var_residual", "var_noise")
    ]
    out.append("  " + ", ".join(sd))
    out.append(f"  sigma_hat {_bp(va['sigma_hat'])}")
    u = doc["uncertainty"]
    out += ["", "Intervals"]
    if not u["enabled"] or "levels" not in u:
        out.append("  uncertainty layer switched off: no intervals")
    else:
        out.append(
            f"  stress factor m {u['stress_factor']:.3f}; staleness group {u['staleness_group']}, "
            f"calibration set {u['calib_source']} with n {u['calib_n']}"
        )
        for x in u["levels"]:
            lo, hi = x["clean_price"]
            out.append(
                f"  {x['level']:.0%}: q {_num(x['quantile'], 3)} (alpha {_num(x['alpha_eff'], 4)}, "
                f"{x['source']}), half-width {_bp(x['half_width_spread'])}, clean price "
                f"{_num(lo)} to {_num(hi)}"
            )
        out.append(f"  grade {u.get('grade')}")
    out += ["", "Flags"]
    if not doc["flags"]:
        out.append("  none")
    for f in doc["flags"]:
        out.append(f"  {f['flag']}: {f['meaning']}")
    return out
