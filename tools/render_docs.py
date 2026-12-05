"""Render the numbers in README.md, SUBMISSION.md, docs/validation.md and docs/generalization.md
from one set of output files.

    uv run python tools/render_docs.py            # rewrite the four docs
    uv run python tools/render_docs.py --check    # exit 1 if any doc is out of date

Inputs (defaults): out/backtest (``ivengine backtest --jobs 6``), out/bench/bench.json
(``ivengine bench``), out/generalization (``ivengine generalize --jobs 6``) and tools/ci_runs.json
(docker-e2e times copied from CI logs). The before-and-after table and the previous-bench columns
of docs/validation.md read out/backtest-previous and out/bench-previous (``--before``,
``--before-bench``): keep the outputs of the previous release there.

README.md and SUBMISSION.md are rendered from tools/templates/*.tmpl: every ``{{key}}`` is a
registry value (tools/doc_registry.py); a missing key stops the run. Section 8 of SUBMISSION.md
is edited by hand and copied through unchanged. In docs/validation.md and
docs/generalization.md only the blocks between ``<!-- BEGIN GENERATED: name -->`` and
``<!-- END GENERATED: name -->`` are rewritten; the prose around them is edited by hand.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from doc_registry import SEED, Registry, build, fx, iv, repricing_summary

REPO = Path(__file__).resolve().parents[1]
TEMPLATES = REPO / "tools" / "templates"
BLOCK = re.compile(
    r"(<!-- BEGIN GENERATED: (?P<name>[a-z_]+) -->\n)(?P<body>.*?)"
    r"(<!-- END GENERATED: (?P=name) -->)",
    re.DOTALL,
)
SECTION8 = "## 8. AI Assistance Audit Log (Mandatory)"
LEVELS = (0.5, 0.8, 0.9, 0.95, 0.99)
OFFSETS = (-5, -1, 0, 1, 2, 3, 4, 5, 7, 10, 15, 20, 30, 40)


def table(header: Sequence[str], rows: Sequence[Sequence[Any]]) -> str:
    out = ["| " + " | ".join(header) + " |", "| " + " | ".join("---" for _ in header) + " |"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


def pv(x: float) -> str:
    """A p-value: three decimals, or two significant digits below 0.001."""
    return f"{x:.3f}" if x >= 1e-3 else f"{x:.1e}"


def sci(x: float) -> str:
    """Two significant digits in e-notation (8.9e-17)."""
    return f"{x:.1e}"


def render_template(text: str, values: dict[str, str]) -> str:
    keys = re.findall(r"\{\{([^}]+)\}\}", text)
    missing = sorted({k for k in keys if k not in values})
    if missing:
        raise KeyError(f"missing registry keys: {', '.join(missing)}")
    return re.sub(r"\{\{([^}]+)\}\}", lambda m: values[m.group(1)], text)


def fill_blocks(text: str, blocks: dict[str, str]) -> str:
    def sub(m: re.Match[str]) -> str:
        name = m.group("name")
        if name not in blocks:
            return m.group(0)
        return m.group(1) + blocks[name].rstrip("\n") + "\n" + m.group(4)

    return BLOCK.sub(sub, text)


# --- docs/validation.md ---------------------------------------------------------------------------


def _full(df: pd.DataFrame) -> pd.DataFrame:
    return df[(df["seed"] == SEED) & (df["variant"] == "full")]


def _scenarios(bt: Path) -> str:
    s = pd.read_csv(bt / "scenarios.csv")
    rows = [
        [
            r.scenario,
            fx(r.mae_holdout_bp, 2),
            fx(r.mae_fair_bp, 2),
            int(r.cov90_n),
            fx(r.cov90, 3),
            iv(r.cov90_wilson_lo, r.cov90_wilson_hi),
            iv(r.cov90_boot_lo, r.cov90_boot_hi),
            pv(r.kupiec_p90),
            pv(r.cov90_dk_p),
            f"{r.holdout_width90_spread_bp_mean:.1f} / {r.holdout_width90_spread_bp_median:.1f}",
            f"{r.live_width90_yield_bp_mean:.1f} / {r.live_width90_yield_bp_median:.1f}",
            fx(r.fair_cov90, 3),
        ]
        for r in s.itertuples()
    ]
    head = [
        "scenario",
        "hold-out MAE bp",
        "fair MAE bp",
        "n",
        "90% cov",
        "Wilson 95%",
        "day-bootstrap 95%",
        "Kupiec p",
        "day-clustered p",
        "hold-out 90% spread width bp, mean / median",
        "live 90% yield width bp, mean / median",
        "fair 90% cov",
    ]
    return table(head, rows)


def _filters(bt: Path) -> str:
    s = pd.read_csv(bt / "scenarios.csv").set_index("scenario")
    rows = []
    for sc in ("baseline", "rate_shock", "credit_stress"):
        r = s.loc[sc]
        rows.append(
            [
                sc,
                f"{r['mae_holdout_bp']:.2f} / {r['mae_holdout_bp_no_level_index']:.2f}",
                f"{r['cov90']:.3f} / {r['cov90_no_level_index']:.3f}",
                f"{r['live_width90_yield_bp_mean']:.1f} / "
                f"{r['live_width90_yield_bp_mean_no_level_index']:.1f}",
                f"{r['cov90_no_vol_filter']:.3f} / {pv(r['kupiec_p90_no_vol_filter'])}",
            ]
        )
    head = [
        "scenario",
        "MAE bp: full / no level index",
        "90% cov: full / no level index",
        "live 90% yield width mean bp: full / no level index",
        "90% cov / Kupiec p, no vol filter",
    ]
    return table(head, rows)


def _cov_rows(c: pd.DataFrame, label: Callable[[Any], list[Any]], days: bool = False) -> list[Any]:
    rows = []
    for r in c.itertuples():
        row = [*label(r), int(r.n)]
        if days:
            row += [int(r.days), int(r.n_no_interval)]
        row += [
            fx(r.coverage, 3),
            iv(r.wilson_lo, r.wilson_hi),
            iv(r.boot_lo, r.boot_hi),
        ]
        if not days:
            row += [pv(r.dk_p)]
        row += [
            f"{r.width_spread_bp_mean:.1f} / {r.width_spread_bp_median:.1f}",
            fx(r.winkler_bp_mean, 1),
        ]
        rows.append(row)
    return rows


def _coverage_levels(bt: Path) -> str:
    c = _full(pd.read_csv(bt / "coverage_holdout.csv"))
    c = c[(c["method"] == "hier") & (c["dimension"] == "all") & c["level"].isin(LEVELS)]
    rows = _cov_rows(c, lambda r: [r.scenario, f"{r.level:.2f}"])
    head = [
        "scenario",
        "level",
        "n",
        "coverage",
        "Wilson 95%",
        "day-bootstrap 95%",
        "day-clustered p",
        "spread width bp, mean / median",
        "Winkler bp, mean",
    ]
    return table(head, rows)


def _flags(bt: Path) -> str:
    s = pd.read_csv(bt / "scenarios.csv")
    rows = [[r.scenario, str(r.flags_hier).replace(";", ", ")] for r in s.itertuples()]
    return table(["scenario", "flag: count"], rows)


def _accuracy_tests(bt: Path) -> str:
    c = _full(pd.read_csv(bt / "comparisons.csv"))
    rows = [
        [
            r.scenario,
            r.target,
            r.baseline,
            fx(r.mae_model_bp, 2),
            fx(r.mae_baseline_bp, 2),
            fx(r.mae_diff_bp, 2),
            iv(r.boot_lo_bp, r.boot_hi_bp, 2),
            fx(r.dm_stat, 2),
            sci(r.dm_p),
        ]
        for r in c.itertuples()
    ]
    head = [
        "scenario",
        "target",
        "baseline",
        "MAE hier bp",
        "MAE baseline bp",
        "diff bp",
        "day-block bootstrap 95%",
        "DM stat",
        "DM p",
    ]
    return table(head, rows)


def _interval_tests(bt: Path) -> str:
    t = pd.read_csv(bt / "interval_tests.csv")
    t = t[(t["seed"] == SEED) & (t["method"] == "hier")]
    rows = [
        [
            r.scenario,
            r.variant,
            f"{r.level:g}",
            int(r.n),
            int(r.misses),
            fx(r.miss_rate, 4),
            pv(r.kupiec_p),
            fx(r.dk_stat, 2),
            pv(r.dk_p),
            fx(r.christoffersen_ind_lr, 2),
            pv(r.christoffersen_ind_p),
            pv(r.christoffersen_cc_p),
        ]
        for r in t.itertuples()
    ]
    head = [
        "scenario",
        "variant",
        "level",
        "n",
        "misses",
        "miss rate",
        "Kupiec p",
        "day-clustered stat",
        "day-clustered p",
        "Christoffersen ind LR",
        "ind p",
        "cc p",
    ]
    return table(head, rows)


def _seeds_summary(bt: Path) -> str:
    s = pd.read_csv(bt / "seeds_summary.csv")
    keep = [
        "mae_holdout_bp",
        "mae_fair_bp",
        "cov50",
        "cov80",
        "cov90",
        "cov90_dk_p",
        "holdout_width90_spread_bp_mean",
        "winkler90_bp_mean",
        "cov95",
        "cov99",
        "fair_cov90",
        "live_width90_yield_bp_mean",
        "live_width90_yield_bp_median",
        "kupiec_p90",
        "mae_diff_vs_last_spread_bp",
        "mae_diff_vs_matrix_bp",
    ]
    s = s[s["metric"].isin(keep)]
    rows = [
        [r.scenario, r.metric, fx(r.mean, 4), fx(r.sd, 4), fx(r.min, 4), fx(r.max, 4)]
        for r in s.itertuples()
    ]
    return table(["scenario", "metric", "mean", "sd", "min", "max"], rows)


def _per_seed(bt: Path) -> str:
    s = pd.read_csv(bt / "seeds.csv")
    rows = [
        [
            r.scenario,
            r.seed,
            fx(r.mae_holdout_bp, 2),
            fx(r.cov90, 3),
            iv(r.cov90_wilson_lo, r.cov90_wilson_hi),
            iv(r.cov90_boot_lo, r.cov90_boot_hi),
            pv(r.kupiec_p90),
            pv(r.cov90_dk_p),
            fx(r.live_width90_yield_bp_mean, 1),
        ]
        for r in s.itertuples()
    ]
    head = [
        "scenario",
        "seed",
        "hold-out MAE bp",
        "90% cov",
        "Wilson 95%",
        "day-bootstrap 95%",
        "Kupiec p",
        "day-clustered p",
        "live 90% yield width mean bp",
    ]
    return table(head, rows)


def _ablations(bt: Path) -> str:
    a = pd.read_csv(bt / "ablations.csv")
    rows = [
        [
            r.variant,
            fx(r.mae_holdout_bp, 2),
            fx(r.mae_fair_bp, 2),
            fx(r.cov50, 3),
            fx(r.cov80, 3),
            fx(r.cov90, 3),
            fx(r.cov95, 3),
            fx(r.cov99, 3),
            iv(r.cov90_boot_lo, r.cov90_boot_hi),
            pv(r.kupiec_p90),
            fx(r.holdout_width90_spread_bp_mean, 1),
            fx(r.live_width90_yield_bp_mean, 1),
            fx(r.winkler90_bp_mean, 1),
            fx(r.fair_cov90, 3),
        ]
        for r in a.itertuples()
    ]
    head = [
        "variant",
        "hold-out MAE bp",
        "fair MAE bp",
        "50%",
        "80%",
        "90%",
        "95%",
        "99%",
        "90% day-bootstrap",
        "Kupiec p 90",
        "hold-out 90% spread width mean bp",
        "live 90% yield width mean bp",
        "Winkler 90 mean bp",
        "fair 90%",
    ]
    return table(head, rows)


def _calibration(bt: Path) -> str:
    c = _full(pd.read_csv(bt / "calibration_curve.csv"))
    parts = []
    for sc in ("baseline", "calm", "credit_stress", "issuer_repricing"):
        cs = c[c["scenario"] == sc]
        if cs.empty:
            continue
        h = cs[cs["method"] == "hier"].set_index("level")
        n = int(h["holdout_n"].iloc[0])
        rows = []
        for lv, r in h.iterrows():
            row = [
                f"{lv:.2f}",
                fx(r["holdout_coverage"], 3),
                iv(r["holdout_wilson_lo"], r["holdout_wilson_hi"]),
                iv(r["holdout_boot_lo"], r["holdout_boot_hi"]),
            ]
            for m in ("last_spread", "last_price", "matrix"):
                o = cs[(cs["method"] == m) & (cs["level"] == lv)]
                row.append(fx(o["holdout_coverage"].iloc[0], 3) if len(o) else "")
            row.append(fx(r["fair_coverage"], 3))
            rows.append(row)
        head = [
            "nominal",
            "hier",
            "hier Wilson",
            "hier day-bootstrap",
            "last_spread",
            "last_price",
            "matrix",
            "hier fair",
        ]
        parts.append(
            f"### Calibration curve, {sc} (hold-out coverage; n = {n})\n\n" + table(head, rows)
        )
    return "\n\n".join(parts)


def _events(bt: Path) -> str:
    e = pd.read_csv(bt / "event_windows.csv")
    e = e[(e["seed"] == SEED) & (e["method"] == "hier")]
    variants = ("full", "no_level_index", "no_vol_filter")
    parts = []
    for ev_type, sc in (
        ("credit_stress", "credit_stress"),
        ("credit_stress", "baseline"),
        ("rate_shock", "baseline"),
        ("rate_shock", "rate_shock"),
    ):
        es = e[(e["event_type"] == ev_type) & (e["scenario"] == sc)]
        if es.empty:
            continue
        rows = []
        for off in OFFSETS:
            cells: dict[str, list[str]] = {"cov": [], "roll": [], "mae": []}
            for v in variants:
                r = es[(es["variant"] == v) & (es["offset"] == off)]
                ok = len(r) > 0
                cells["cov"].append(fx(r["cov_90"].iloc[0], 3) if ok else "")
                cells["roll"].append(fx(r["roll_cov_90"].iloc[0], 3) if ok else "")
                cells["mae"].append(fx(r["mae_bp"].iloc[0], 1) if ok else "")
            full = es[(es["variant"] == "full") & (es["offset"] == off)]
            m_t = fx(full["stress_factor"].iloc[0], 2) if len(full) else ""
            rows.append([str(off), *cells["cov"], *cells["roll"], *cells["mae"], m_t])
        head = (
            ["offset"]
            + [f"daily cov {v}" for v in variants]
            + [f"rolling 10d {v}" for v in variants]
            + [f"MAE bp {v}" for v in variants]
            + ["m_t full"]
        )
        parts.append(
            f"### 90% coverage around the {ev_type} event, scenario {sc} (business-day offsets)"
            "\n\n" + table(head, rows)
        )
    return "\n\n".join(parts)


def _rating_events(bt: Path) -> str:
    r = _full(pd.read_csv(bt / "rating_events.csv"))
    r = r[(r["method"] == "hier") & (r["level"] == 0.9)]
    acted = r[(r["since_action_bd"] != "none within 60") & (r["n"] > 0)]["scenario"].unique()
    r = r[r["scenario"].isin(acted)]
    rows = [
        [
            x.scenario,
            x.since_action_bd,
            int(x.n),
            fx(x.coverage, 3),
            iv(x.wilson_lo, x.wilson_hi),
            fx(x.mae_bp, 2),
        ]
        for x in r.itertuples()
    ]
    head = ["scenario", "since action bd", "n", "90% coverage", "Wilson", "MAE bp"]
    return table(head, rows)


GROUP_ORDER = (
    ("all", "all", "all"),
    ("staleness", "<=5", "<=5"),
    ("staleness", "6-20", "6-20"),
    ("staleness", "21-60", "21-60"),
    ("staleness", ">60", ">60"),
    ("staleness", "never", "never"),
    ("staleness", "illiquid (>60 and never)", "illiquid (>60 and never)"),
    ("rating", "AAA", "AAA"),
    ("rating", "AA", "AA"),
    ("rating", "A", "A"),
    ("rating", "BBB", "BBB"),
    ("rating", "BB and below", "BB and below"),
    ("rating band", "AAA to AA-", "AAA to AA-"),
    ("rating band", "A+ to A-", "A+ to A-"),
    ("rating band", "BBB+ and below", "BBB+ and below"),
)


def _mae_groups(bt: Path) -> str:
    a = _full(pd.read_csv(bt / "accuracy_holdout.csv"))
    a = a[a["scenario"] == "baseline"]
    rows = []
    for dim, grp, label in GROUP_ORDER:
        g = a[(a["dimension"] == dim) & (a["group"] == grp)]
        if g.empty:
            continue
        h = g[g["method"] == "hier"]
        row = [label, int(h["n"].iloc[0])]
        for m in ("hier", "last_spread", "last_price", "matrix"):
            r = g[g["method"] == m]
            row.append(fx(r["mae_bp"].iloc[0], 2) if len(r) else "")
        rows.append(row)
    return table(["group", "n", "hier", "last_spread", "last_price", "matrix"], rows)


def _cov_groups(bt: Path) -> str:
    c = _full(pd.read_csv(bt / "coverage_holdout.csv"))
    c = c[(c["scenario"] == "baseline") & (c["method"] == "hier") & (c["level"] == 0.9)]
    rows = []
    for dim, grp, label in GROUP_ORDER:
        g = c[(c["dimension"] == dim) & (c["group"] == grp)]
        if g.empty:
            continue
        rows += _cov_rows(g, lambda r, lab=label: [lab], days=True)
    head = [
        "group",
        "n",
        "days",
        "no interval",
        "coverage",
        "Wilson 95%",
        "day-bootstrap 95%",
        "spread width bp, mean / median",
        "Winkler bp, mean",
    ]
    return table(head, rows)


def _fair(bt: Path) -> str:
    c = _full(pd.read_csv(bt / "coverage_fair.csv"))
    c = c[(c["scenario"] == "baseline") & (c["dimension"] == "all") & (c["level"] == 0.9)]
    rows = [
        [
            r.method,
            int(r.n),
            fx(r.coverage, 3),
            iv(r.wilson_lo, r.wilson_hi),
            iv(r.boot_lo, r.boot_hi),
            f"{r.width_spread_bp_mean:.1f} / {r.width_spread_bp_median:.1f}",
            f"{r.width_yield_bp_mean:.1f} / {r.width_yield_bp_median:.1f}",
            f"{r.width_price_mean:.2f} / {r.width_price_median:.2f}",
        ]
        for r in c.itertuples()
    ]
    head = [
        "method",
        "n",
        "fair coverage",
        "Wilson 95%",
        "day-bootstrap 95%",
        "spread width bp, mean / median",
        "yield width bp, mean / median",
        "price width pts, mean / median",
    ]
    return table(head, rows)


def _bench(bench: Path, before: Path | None) -> str:
    b = json.loads(bench.read_text(encoding="utf-8"))
    prev = json.loads(before.read_text(encoding="utf-8")) if before and before.is_file() else None
    res = b["results"]
    out = ["### Environment", "", table(["field", "value"], sorted(b["environment"].items()))]
    rows = []
    for bm in res["bondmath"]:
        n = bm["n_bonds"]
        for op in ("clean_price", "risk", "yield"):
            x = bm["batch"][op]
            sc = bm.get("scalar", {}).get(op)
            rows.append(
                [
                    n,
                    op,
                    f"{1000 * x['p50']:.3f}",
                    f"{1000 * x['p95']:.3f}",
                    f"{1000 * x['p99']:.3f}",
                    f"{x['bonds_per_second']:.3g}",
                    f"{sc['loop_bonds_per_second']:.3g}" if sc else "",
                    f"{sc['speedup']:.1f}" if sc else "",
                ]
            )
        rows.append(
            [
                n,
                "flow build (once)",
                f"{1000 * bm['flow_build_seconds']:.1f}",
                "",
                "",
                f"{n / bm['flow_build_seconds']:.3g}",
                "",
                "",
            ]
        )
    head = [
        "bonds",
        "op",
        "p50 ms",
        "p95 ms",
        "p99 ms",
        "bonds/s (p50)",
        "scalar loop bonds/s",
        "speedup",
    ]
    out += ["", "### bondmath throughput", "", table(head, rows)]

    timings = (
        ("value_cold", "value cold", "s", 1.0),
        ("value_cold_no_intervals", "value cold, no intervals", "s", 1.0),
        ("value_warm", "value warm", "ms", 1000.0),
        ("value_incremental", "value incremental", "ms", 1000.0),
        ("holdout_per_day", "holdout per day", "ms", 1000.0),
    )
    prev_eng = {e["target_bonds"]: e for e in prev["results"]["engine"]} if prev else {}
    rows = []
    for e in res["engine"]:
        for key, label, unit, k in timings:
            x = e[key]
            d = 2 if unit == "s" else 1
            p = prev_eng.get(e["target_bonds"], {}).get(key)
            rows.append(
                [
                    e["live_bonds_valued"],
                    label,
                    unit,
                    x["n"],
                    fx(k * x["p50"], d),
                    fx(k * x["p95"], d),
                    fx(k * x["p99"], d),
                    fx(k * p["p50"], d) if p else "",
                ]
            )
        hist = e["value_cold"]["p50"] - e["value_cold_no_intervals"]["p50"]
        rows.append(
            [
                e["live_bonds_valued"],
                "hold-out history in cold start (cold minus no intervals)",
                "s",
                "",
                fx(hist, 2),
                "",
                "",
                f"{100 * hist / e['value_cold']['p50']:.0f}% of cold",
            ]
        )
    horizon = res["engine"][0]["horizon_business_days"]
    head = [
        "live bonds",
        "timing",
        "unit",
        "n",
        "p50",
        "p95",
        "p99",
        "previous bench p50" if prev else "",
    ]
    out += ["", f"### Engine latency (horizon {horizon} business days)", "", table(head, rows)]

    sc = res["engine_scaling"]
    prev_sc = prev["results"]["engine_scaling"] if prev else {}
    rows = [
        [k, fx(v["exponent"], 2), fx(prev_sc[k]["exponent"], 2) if k in prev_sc else ""]
        for k, v in sorted(sc.items())
    ]
    out += [
        "",
        "### Scaling exponent b (time ~ live bonds^b, p50)",
        "",
        table(["timing", "b", "previous bench b"], rows),
    ]
    rows = [[x["scenario"], fx(x["seconds"], 1)] for x in res["backtest"]]
    out += [
        "",
        "### Full backtest wall time per scenario (one task, 4 methods, sequential)",
        "",
        table(["scenario", "seconds"], rows),
        "",
        f"Bench total: {b['seconds_total']:.0f} s, mode {b['mode']}.",
    ]
    return "\n".join(out)


def _paired(bt: Path, before: Path) -> dict[str, tuple[float, float]]:
    """Per scenario: mean over days of (new daily MAE - old daily MAE), and its Diebold-Mariano
    p-value (hier, full variant, the days both runs evaluated)."""
    from ivengine.backtest.stats import diebold_mariano

    def daily(d: Path) -> pd.DataFrame:
        s = pd.read_csv(d / "series.csv")
        return s[(s["variant"] == "full") & (s["method"] == "hier") & (s["seed"] == SEED)]

    new, old = daily(bt), daily(before)
    out = {}
    for sc in sorted(set(new["scenario"]) & set(old["scenario"])):
        a = old[old["scenario"] == sc].set_index("asof")["mae_bp"]
        b = new[new["scenario"] == sc].set_index("asof")["mae_bp"]
        days = a.index.intersection(b.index)
        d = (b.loc[days] - a.loc[days]).to_numpy(dtype=np.float64)
        out[sc] = (float(d.mean()), float(diebold_mariano(d).p_value))
    return out


def _before_after(bt: Path, before: Path) -> str:
    new = pd.read_csv(bt / "scenarios.csv").set_index("scenario")
    old = pd.read_csv(before / "scenarios.csv").set_index("scenario")
    paired = _paired(bt, before)
    rows = []
    for sc in new.index:
        n = new.loc[sc]
        o = old.loc[sc] if sc in old.index else None

        def pair(col: str, d: int, n: pd.Series = n, o: pd.Series | None = o) -> str:
            left = fx(o[col], d) if o is not None else "-"
            return f"{left} / {fx(n[col], d)}"

        rows.append(
            [
                sc,
                pair("mae_holdout_bp", 2),
                pair("mae_fair_bp", 2),
                pair("cov90", 3),
                f"{iv(o['cov90_boot_lo'], o['cov90_boot_hi']) if o is not None else '-'} / "
                f"{iv(n['cov90_boot_lo'], n['cov90_boot_hi'])}",
                pair("fair_cov90", 3),
                pair("mae_diff_vs_last_spread_bp", 2),
                f"{int(o['n_holdout']) if o is not None else '-'} / {int(n['n_holdout'])}",
                f"{paired[sc][0]:+.3f}" if sc in paired else "-",
                pv(paired[sc][1]) if sc in paired else "-",
            ]
        )
    head = [
        "scenario",
        "hold-out MAE bp",
        "fair MAE bp",
        "90% cov",
        "90% day-bootstrap",
        "fair 90% cov",
        "MAE minus last_spread bp",
        "hold-outs",
        "paired daily MAE change bp",
        "DM p",
    ]
    return table(head, rows)


def validation_blocks(
    bt: Path, bench: Path, before_bt: Path | None, before_bench: Path | None
) -> dict[str, str]:
    blocks = {
        "scenarios": _scenarios(bt),
        "filters": _filters(bt),
        "coverage_levels": _coverage_levels(bt),
        "flags": _flags(bt),
        "accuracy_tests": _accuracy_tests(bt),
        "interval_tests": _interval_tests(bt),
        "seeds_summary": _seeds_summary(bt),
        "per_seed": _per_seed(bt),
        "ablations": _ablations(bt),
        "calibration": _calibration(bt),
        "events": _events(bt),
        "rating_events": _rating_events(bt),
        "mae_groups": _mae_groups(bt),
        "cov_groups": _cov_groups(bt),
        "fair": _fair(bt),
        "bench": _bench(bench, before_bench),
    }
    if before_bt is not None and (before_bt / "scenarios.csv").is_file():
        blocks["before_after"] = _before_after(bt, before_bt)
    return blocks


# --- docs/generalization.md -----------------------------------------------------------------------


def _gen_before_after(gen: Path, before: Path) -> str:
    new = pd.read_csv(gen / "summary.csv").set_index("variant")
    old = pd.read_csv(before / "summary.csv").set_index("variant")
    rows = []
    for v in new.index:
        n = new.loc[v]
        o = old.loc[v] if v in old.index else None

        def pair(col: str, d: int, n: pd.Series = n, o: pd.Series | None = o) -> str:
            return f"{fx(o[col], d) if o is not None else '-'} / {fx(n[col], d)}"

        rows.append(
            [
                f"`{v}`",
                pair("mae_hier_bp", 2),
                pair("fair_mae_hier_bp", 2),
                pair("cov90", 3),
                pair("fair_cov90", 3),
                f"{int(o['holdouts_hier']) if o is not None else '-'} / {int(n['holdouts_hier'])}",
            ]
        )
    head = ["variant", "hold-out MAE bp", "fair MAE bp", "90% cov", "fair 90% cov", "hold-outs"]
    return table(head, rows)


def generalization_blocks(gen: Path, before: Path | None = None) -> dict[str, str]:
    s = pd.read_csv(gen / "summary.csv")
    v = pd.read_csv(gen / "variants.csv").set_index("variant")
    rows = [
        [
            f"`{r.variant}`",
            r.group,
            v.loc[r.variant, "description"],
            f"{r.bonds_mean:.0f}",
            f"{r.trades_mean:.0f}",
            f"{r.rf_short_mean:.4f} / {r.rf_long_mean:.4f}",
            fx(r.initial_rating_ordinal_mean, 2),
            f"{r.share_semiannual:.2f} / {r.share_30_360:.2f}",
        ]
        for r in s.itertuples()
    ]
    head = [
        "variant",
        "prompt item",
        "change",
        "bonds",
        "trades",
        "rf short / long",
        "rating ordinal",
        "semiannual / 30/360",
    ]
    blocks = {"variants": table(head, rows)}

    def p(x: float) -> str:
        if x < 1e-300:
            return "< 1e-300"
        return f"{x:.3f}" if x >= 1e-3 else f"{x:.0e}"

    rows = [
        [
            f"`{r.variant}`",
            f"{r.holdouts_hier:,}",
            fx(r.mae_hier_bp, 2),
            fx(r.mae_last_spread_bp, 2),
            p(r.dm_p_vs_last_spread),
            fx(r.mae_matrix_bp, 2),
            p(r.dm_p_vs_matrix),
            fx(r.fair_mae_hier_bp, 2),
        ]
        for r in s.itertuples()
    ]
    head = ["variant", "hold-outs", "hier", "last_spread", "DM p", "matrix", "DM p", "hier vs fair"]
    blocks["accuracy"] = table(head, rows)
    rows = [
        [
            f"`{r.variant}`",
            f"{fx(r.cov90, 3)} {iv(r.cov90_boot_lo, r.cov90_boot_hi)}",
            f"{fx(r.cov90_illiquid, 3)} {iv(r.cov90_illiquid_boot_lo, r.cov90_illiquid_boot_hi)}",
            f"{int(r.cov90_illiquid_n):,}",
            fx(r.holdout_width90_spread_bp_mean, 1),
            fx(r.live_width90_spread_bp_mean, 1),
            fx(r.fair_cov90, 3),
        ]
        for r in s.itertuples()
    ]
    head = [
        "variant",
        "coverage [95%]",
        "illiquid coverage [95%]",
        "illiquid n",
        "hold-out width",
        "live width",
        "fair coverage",
    ]
    blocks["coverage"] = table(head, rows)

    cs = pd.read_csv(gen / "calib_sources.csv")
    srcs = sorted(cs["calib_source"].unique(), key=_source_order)
    rows = []
    for name in s["variant"]:
        sub = cs[cs["variant"] == name].set_index("calib_source")["share"]
        rows.append([f"`{name}`"] + [fx(float(sub.get(x, 0.0)), 3) for x in srcs])
    blocks["calib_sources"] = table(["variant"] + [f"`{x}`" for x in srcs], rows)

    fl = pd.read_csv(gen / "flags.csv")
    order = [f for f in FLAG_ORDER if f in set(fl["flag"])]
    rows = []
    for r in s.itertuples():
        sub = fl[fl["variant"] == r.variant].set_index("flag")["count"]
        live = r.live_valuations_hier
        rows.append(
            [f"`{r.variant}`", f"{live:,}"]
            + [fx(1000 * float(sub.get(f, 0)) / live, 1) for f in order]
        )
    blocks["flags"] = table(["variant", "live valuations", *order], rows)

    d = pd.read_csv(gen / "seeds.csv")
    rows = [
        [
            f"`{r.variant}`",
            r.seed,
            r.bonds,
            fx(r.mae_hier_bp, 2),
            fx(r.mae_last_spread_bp, 2),
            fx(r.mae_matrix_bp, 2),
            f"{fx(r.cov90, 3)} {iv(r.cov90_boot_lo, r.cov90_boot_hi)}",
            f"{fx(r.cov90_illiquid, 3)} ({int(r.cov90_illiquid_n)})",
        ]
        for r in d.itertuples()
    ]
    head = [
        "variant",
        "seed",
        "bonds",
        "hier MAE",
        "last_spread MAE",
        "matrix MAE",
        "coverage [95%]",
        "illiquid coverage (n)",
    ]
    blocks["per_seed"] = table(head, rows)

    ev = repricing_summary(gen)
    if ev is not None:
        rows = []
        for (seed, date, issuer, move, first), g in ev.groupby(
            ["seed", "event_date", "issuer_id", "move_bp", "first_trade_offset"], sort=True
        ):
            g = g.set_index("offset")
            cells = []
            for off in (0, 2, 5, 10, 20, 40):
                if off in g.index and not np.isnan(g.loc[off, "fair_mae_bp"]):
                    x = g.loc[off]
                    cov = "" if np.isnan(x["fair_cov90"]) else f" ({x['fair_cov90']:.2f})"
                    cells.append(f"{x['fair_mae_bp']:.1f}{cov}")
                else:
                    cells.append("-")
            first_s = "none" if np.isnan(first) else f"{first:.0f}"
            rows.append([seed, date, issuer, f"{move:+.0f}", first_s, *cells])
        head = [
            "seed",
            "event day",
            "issuer",
            "move bp",
            "first trade (bd)",
            "+0",
            "+2",
            "+5",
            "+10",
            "+20",
            "+40",
        ]
        blocks["repricing_events"] = table(head, rows)
    if before is not None and (before / "summary.csv").is_file():
        blocks["before_after"] = _gen_before_after(gen, before)
    return blocks


FLAG_ORDER = (
    "NEVER_TRADED",
    "STALE",
    "SPARSE_BUCKET",
    "RATING_EXTRAPOLATED",
    "GROUP_POOLED",
    "ALPHA_CLIPPED",
    "OUTLIER_PENDING",
    "REPRICING_ABSORBED",
    "INSUFFICIENT_CALIBRATION",
    "UNSEEN_SECTOR",
    "RHO_DEFAULT",
    "INTERVAL_BOUND_INVALID",
)


def _source_order(x: str) -> tuple[int, int]:
    base = ("<=5", "6-20", "21-60", ">60", "never", "illiquid", "pooled", "none")
    name, _, ext = x.partition(":")
    return (base.index(name) if name in base else len(base), 1 if ext else 0)


# --- main -----------------------------------------------------------------------------------------


def render_all(args: argparse.Namespace) -> dict[Path, str]:
    reg: Registry = build(REPO, args.backtest, args.bench, args.generalization, args.ci)
    out: dict[Path, str] = {}
    values = dict(reg.values)
    # Section 8 of SUBMISSION.md (the AI assistance log) is written by hand and kept verbatim, so
    # no template in the repository repeats it.
    sub = (REPO / "SUBMISSION.md").read_text(encoding="utf-8")
    values["section8"] = sub[sub.index(SECTION8) :]
    for name in ("README.md", "SUBMISSION.md"):
        tmpl = (TEMPLATES / f"{name}.tmpl").read_text(encoding="utf-8")
        out[REPO / name] = render_template(tmpl, values)
    val = REPO / "docs" / "validation.md"
    out[val] = fill_blocks(
        val.read_text(encoding="utf-8"),
        validation_blocks(args.backtest, args.bench, args.before, args.before_bench),
    )
    gen = REPO / "docs" / "generalization.md"
    out[gen] = fill_blocks(
        gen.read_text(encoding="utf-8"),
        generalization_blocks(args.generalization, args.before_generalization),
    )
    if args.sources:
        lines = [f"| `{k}` | {reg.values[k]} | {reg.sources[k]} |" for k in sorted(reg.values)]
        args.sources.write_text(
            "| key | value | source |\n| --- | --- | --- |\n" + "\n".join(lines) + "\n",
            encoding="utf-8",
        )
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    ap.add_argument("--backtest", type=Path, default=REPO / "out" / "backtest")
    ap.add_argument("--bench", type=Path, default=REPO / "out" / "bench" / "bench.json")
    ap.add_argument("--generalization", type=Path, default=REPO / "out" / "generalization")
    ap.add_argument("--ci", type=Path, default=REPO / "tools" / "ci_runs.json")
    ap.add_argument(
        "--before",
        type=Path,
        default=REPO / "out" / "backtest-previous",
        help="backtest output of the previous release, for the before-and-after table",
    )
    ap.add_argument(
        "--before-bench",
        type=Path,
        default=REPO / "out" / "bench-previous" / "bench.json",
        help="bench.json of the previous release, for the comparison columns",
    )
    ap.add_argument(
        "--before-generalization",
        type=Path,
        default=REPO / "out" / "generalization-previous",
        help="generalization output of the previous release, for its before-and-after table",
    )
    ap.add_argument("--sources", type=Path, default=None, help="write the key-to-source table")
    ap.add_argument("--check", action="store_true", help="exit 1 if a doc would change")
    args = ap.parse_args(argv)
    rendered = render_all(args)
    stale = [p for p, text in rendered.items() if p.read_text(encoding="utf-8") != text]
    if args.check:
        for p in stale:
            print(f"out of date: {p.relative_to(REPO)}")
        return 1 if stale else 0
    for p in stale:
        p.write_text(rendered[p], encoding="utf-8", newline="\n")
        print(f"rendered {p.relative_to(REPO)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
