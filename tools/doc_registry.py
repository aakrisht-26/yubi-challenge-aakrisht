"""Number registry for the docs: every value quoted in README.md and SUBMISSION.md.

Each key is read from one output file and formatted once; ``build`` returns the values and, per
key, the file and row it came from (for the audit table of a change). Inputs:

- the backtest directory (``ivengine backtest --out``),
- ``bench.json`` (``ivengine bench --out``),
- the generalization directory (``ivengine generalize --out``),
- ``tools/ci_runs.json``: CI wall-clock times read from the docker-e2e job logs, and the combined
  line coverage read from the coverage job log.
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pandas as pd

SEED = 20261206
LEVELS = (0.5, 0.8, 0.9, 0.95, 0.99)
GROUPS = ("<=5", "6-20", "21-60", ">60", "never")
LARGE_MOVE_BP = 120.0
"""Repricings of at least this size (150, 250, 120 bp) against the smaller ones (100, 80, 60)."""
TEST_DIRS = ("unit", "invariants", "edge", "adversarial", "parity", "architecture")


def fx(x: float, d: int) -> str:
    return f"{x:.{d}f}"


def iv(lo: float, hi: float, d: int = 3) -> str:
    return f"[{lo:.{d}f}, {hi:.{d}f}]"


def p1(x: float) -> str:
    """One significant digit in e-notation (2e-04)."""
    return f"{x:.0e}"


def comma(x: float) -> str:
    return f"{round(x):,}"


class Registry:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.sources: dict[str, str] = {}

    def put(self, key: str, value: str, source: str) -> None:
        if key in self.values:
            raise KeyError(f"duplicate key {key}")
        self.values[key] = value
        self.sources[key] = source


def _backtest(reg: Registry, bt: Path) -> None:
    cov = pd.read_csv(bt / "coverage_holdout.csv")
    cov = cov[(cov["seed"] == SEED) & (cov["variant"] == "full") & (cov["method"] == "hier")]
    base = f"coverage_holdout.csv: seed={SEED}, variant=full, method=hier"
    for sc in ("baseline", "calm"):
        for lv in LEVELS:
            r = cov[(cov["scenario"] == sc) & (cov["dimension"] == "all") & (cov["level"] == lv)]
            row = r.iloc[0]
            where = f"{base}, scenario={sc}, dimension=all, level={lv}"
            reg.put(f"cov_{sc}_{lv}", fx(row["coverage"], 3), where + ", coverage")
            reg.put(f"boot_{sc}_{lv}", iv(row["boot_lo"], row["boot_hi"]), where + ", boot")
            if sc == "baseline":
                reg.put(f"wilson_{sc}_{lv}", iv(row["wilson_lo"], row["wilson_hi"]), where)
            if lv == 0.9:
                reg.put(f"n_{sc}_0.9", str(int(row["n"])), where + ", n")
    for g in GROUPS:
        sel = (
            (cov["scenario"] == "baseline")
            & (cov["dimension"] == "staleness")
            & (cov["group"] == g)
            & (cov["level"] == 0.9)
        )
        row = cov[sel].iloc[0]
        where = f"{base}, scenario=baseline, dimension=staleness, group={g}, level=0.9"
        reg.put(f"gcov_baseline_{g}", fx(row["coverage"], 3), where + ", coverage")
        reg.put(f"gboot_baseline_{g}", iv(row["boot_lo"], row["boot_hi"]), where + ", boot")
        reg.put(f"gn_baseline_{g}", str(int(row["n"])), where + ", n")
    ill = "illiquid (>60 and never)"
    sel = (
        (cov["scenario"] == "baseline")
        & (cov["dimension"] == "staleness")
        & (cov["group"] == ill)
        & (cov["level"] == 0.9)
    )
    row = cov[sel].iloc[0]
    where = f"{base}, scenario=baseline, dimension=staleness, group={ill}, level=0.9"
    reg.put("gcov_baseline_illiquid", fx(row["coverage"], 3), where + ", coverage")
    reg.put("gboot_baseline_illiquid", iv(row["boot_lo"], row["boot_hi"]), where + ", boot")
    reg.put("gn_baseline_illiquid", str(int(row["n"])), where + ", n")

    sc_df = pd.read_csv(bt / "scenarios.csv")
    reg.put("n_scenarios", str(len(sc_df)), "scenarios.csv: number of rows")
    for s in sc_df["scenario"]:
        r = sc_df[sc_df["scenario"] == s].iloc[0]
        where = f"scenarios.csv: scenario={s}"
        reg.put(f"mae_{s}", fx(r["mae_holdout_bp"], 2), where + ", mae_holdout_bp")
        reg.put(f"cov90_{s}", fx(r["cov90"], 3), where + ", cov90")
        reg.put(f"fairmae_{s}", fx(r["mae_fair_bp"], 2), where + ", mae_fair_bp")
        reg.put(f"faircov90_{s}", fx(r["fair_cov90"], 3), where + ", fair_cov90")

    cmp = pd.read_csv(bt / "comparisons.csv")
    cmp = cmp[(cmp["seed"] == SEED) & (cmp["variant"] == "full") & (cmp["target"] == "holdout")]
    for s in sc_df["scenario"]:
        for b in ("last_spread", "matrix"):
            row = cmp[(cmp["scenario"] == s) & (cmp["baseline"] == b)].iloc[0]
            where = f"comparisons.csv: scenario={s}, variant=full, target=holdout, baseline={b}"
            reg.put(f"cmp_{s}_{b}_mae", fx(row["mae_baseline_bp"], 2), where + ", mae_baseline_bp")
            reg.put(f"cmp_{s}_{b}_p", p1(row["dm_p"]), where + ", dm_p")
            if b == "last_spread":
                reg.put(f"cmp_{s}_{b}_diff", fx(row["mae_diff_bp"], 2), where + ", mae_diff_bp")
                reg.put(f"cmp_{s}_{b}_boot", iv(row["boot_lo_bp"], row["boot_hi_bp"], 2), where)
    ls = cmp[cmp["baseline"] == "last_spread"]
    reg.put(
        "max_dm_p",
        p1(ls["dm_p"].max()),
        f"comparisons.csv: target=holdout, baseline=last_spread, max dm_p over {len(ls)} rows",
    )
    if not (ls["mae_diff_bp"] < 0).all():
        raise ValueError("hier does not beat last_spread in every scenario: reword the docs")

    ss = pd.read_csv(bt / "seeds_summary.csv")
    for s in ("baseline", "calm"):
        r = ss[(ss["scenario"] == s) & (ss["metric"] == "cov90")].iloc[0]
        where = f"seeds_summary.csv: scenario={s}, metric=cov90"
        reg.put(f"seed_{s}_cov90_mean", fx(r["mean"], 3), where + ", mean")
        reg.put(f"seed_{s}_cov90_sd", fx(r["sd"], 3), where + ", sd")
    sd = pd.read_csv(bt / "seeds.csv")
    never = sd[sd["scenario"] == "calm"]["cov90[never]"]
    reg.put("never_calm_min", fx(never.min(), 3), "seeds.csv: scenario=calm, cov90[never], min")
    reg.put("never_calm_max", fx(never.max(), 3), "seeds.csv: scenario=calm, cov90[never], max")

    ev = pd.read_csv(bt / "event_windows.csv")
    ev = ev[
        (ev["scenario"] == "credit_stress")
        & (ev["seed"] == SEED)
        & (ev["variant"] == "full")
        & (ev["method"] == "hier")
        & (ev["event_type"] == "credit_stress")
    ]
    for off, name in ((0, "day0"), (-1, "daym1")):
        r = ev[ev["offset"] == off].iloc[0]
        where = f"event_windows.csv: scenario=credit_stress, variant=full, hier, offset={off}"
        reg.put(f"ev_cs_{name}_mae", fx(r["mae_bp"], 1), where + ", mae_bp")
        if off == 0:
            reg.put("ev_cs_day0_cov", fx(r["cov_90"], 3), where + ", cov_90")


def _bench(reg: Registry, bench: Path) -> None:
    b = json.loads(bench.read_text(encoding="utf-8"))
    env = b["environment"]
    for k in ("blas", "blas_version", "cpu_model", "logical_cores", "numpy", "os", "python"):
        reg.put(f"env_{k}", str(env[k]), f"bench.json: environment.{k}")
    reg.put("env_ram_gb", str(env["ram_gb"]), "bench.json: environment.ram_gb")
    res = b["results"]
    for bm in res["bondmath"]:
        n = bm["n_bonds"]
        where = f"bench.json: results.bondmath[n_bonds={n}]"
        if n == 100000:
            for op, key in (("clean_price", "clean_price"), ("yield", "yield")):
                reg.put(
                    f"bm_100000_{key}",
                    comma(bm["batch"][op]["bonds_per_second"]),
                    where + f".batch.{op}.bonds_per_second",
                )
            reg.put(
                "bm_100000_flow_build",
                comma(n / bm["flow_build_seconds"]),
                where + ": n_bonds / flow_build_seconds",
            )
        if n == 1000:
            for op in ("clean_price", "risk", "yield"):
                reg.put(
                    f"bm_1000_{op}_speedup",
                    str(round(bm["scalar"][op]["speedup"])),
                    where + f".scalar.{op}.speedup",
                )
    for e in res["engine"]:
        t = e["target_bonds"]
        where = f"bench.json: results.engine[target_bonds={t}]"
        cold, noint = e["value_cold"]["p50"], e["value_cold_no_intervals"]["p50"]
        reg.put(f"eng_{t}_live", str(e["live_bonds_valued"]), where + ".live_bonds_valued")
        reg.put(f"eng_{t}_horizon", str(e["horizon_business_days"]), where + ".horizon")
        reg.put(f"eng_{t}_value_cold_p50", fx(cold, 2), where + ".value_cold.p50")
        reg.put(f"eng_{t}_value_cold_noint_p50", fx(noint, 2), where + ".value_cold_no_intervals")
        reg.put(f"eng_{t}_history", fx(cold - noint, 2), where + ": cold p50 - no-interval p50")
        reg.put(
            f"eng_{t}_history_share",
            str(round(100 * (cold - noint) / cold)),
            where + ": (cold p50 - no-interval p50) / cold p50",
        )
        for timing in ("value_warm", "holdout_per_day"):
            for q in ("p50", "p95", "p99"):
                reg.put(
                    f"eng_{t}_{timing}_{q}",
                    fx(1000 * e[timing][q], 1),
                    where + f".{timing}.{q} in ms",
                )
    for timing in ("value_cold", "value_warm", "holdout_per_day"):
        reg.put(
            f"scal_{timing}",
            fx(res["engine_scaling"][timing]["exponent"], 2),
            f"bench.json: results.engine_scaling.{timing}.exponent",
        )


def _generalization(reg: Registry, gen: Path) -> None:
    gs = pd.read_csv(gen / "summary.csv").set_index("variant")
    gd = pd.read_csv(gen / "seeds.csv")
    where = "generalization/summary.csv"
    reg.put("gen_n_variants", str(len(gs) - 2), where + ": rows minus reference and control")
    reg.put("gen_variant_cov_min", fx(gs["cov90"].min(), 3), where + ": min cov90")
    reg.put("gen_variant_cov_max", fx(gs["cov90"].max(), 3), where + ": max cov90")
    reg.put("gen_seed_cov_min", fx(gd["cov90"].min(), 3), "generalization/seeds.csv: min cov90")
    reg.put("gen_seed_cov_max", fx(gd["cov90"].max(), 3), "generalization/seeds.csv: max cov90")
    reg.put("gen_n_runs", str(len(gd)), "generalization/seeds.csv: rows")
    worse = gs.index[
        (gs["mae_hier_bp"] >= gs["mae_last_spread_bp"]) | (gs["mae_hier_bp"] >= gs["mae_matrix_bp"])
    ].tolist()
    if set(worse) - {"issuer_repricing"}:
        raise ValueError(f"hier is not best in {worse}: reword the docs")
    others = gs.drop(index=worse)
    reg.put(
        "gen_max_dm_p_ls",
        fx(others["dm_p_vs_last_spread"].max(), 3),
        where + ": max dm_p_vs_last_spread over variants where hier is best",
    )
    reg.put("gen_rep_hier_best", "no" if worse else "yes", where + ": issuer_repricing hier best")
    for v in ("reference", "noise_x3", "short_history", "short_history_control", "intensity_x0.3"):
        r = gs.loc[v]
        key = v.replace(".", "")
        w = f"{where}: variant={v}"
        reg.put(f"gen_{key}_mae", fx(r["mae_hier_bp"], 2), w + ", mae_hier_bp")
        reg.put(f"gen_{key}_width", fx(r["holdout_width90_spread_bp_mean"], 1), w + ", width")
        reg.put(f"gen_{key}_cov", fx(r["cov90"], 3), w + ", cov90")
        reg.put(f"gen_{key}_ill", fx(r["cov90_illiquid"], 3), w + ", cov90_illiquid")
        reg.put(
            f"gen_{key}_ill_boot",
            iv(r["cov90_illiquid_boot_lo"], r["cov90_illiquid_boot_hi"]),
            w + ", cov90_illiquid boot",
        )
    conv = ("curve_inverted", "curve_level_4pct", "curve_level_10pct", "semiannual_30360")
    ref = gs.loc["reference", "mae_hier_bp"]
    d = max(abs(gs.loc[v, "mae_hier_bp"] - ref) for v in conv)
    reg.put("gen_conv_max_mae_change", fx(d, 2), where + ": max |mae_hier - reference|, g and h")
    if "issuer_repricing" in gs.index:
        r = gs.loc["issuer_repricing"]
        w = f"{where}: variant=issuer_repricing"
        reg.put("gen_rep_mae", fx(r["mae_hier_bp"], 2), w + ", mae_hier_bp")
        reg.put("gen_rep_ls_mae", fx(r["mae_last_spread_bp"], 2), w + ", mae_last_spread_bp")
        reg.put("gen_rep_cov", fx(r["cov90"], 3), w + ", cov90")
        reg.put("gen_rep_cov_boot", iv(r["cov90_boot_lo"], r["cov90_boot_hi"]), w + ", boot")
        reg.put("gen_rep_fair_mae", fx(r["fair_mae_hier_bp"], 2), w + ", fair_mae_hier_bp")
        reg.put("gen_rep_dm_p", fx(r["dm_p_vs_last_spread"], 3), w + ", dm_p_vs_last_spread")
    _repricing_events(reg, gen)


def repricing_summary(gen: Path) -> pd.DataFrame | None:
    """Mean over seeds of the repriced issuers' fair MAE and 90% fair coverage, per move size and
    offset (generalization/repricing_events.csv)."""
    path = gen / "repricing_events.csv"
    if not path.is_file():
        return None
    ev = pd.read_csv(path)
    ev["large"] = ev["move_bp"].abs() >= LARGE_MOVE_BP
    return ev


def _repricing_events(reg: Registry, gen: Path) -> None:
    ev = repricing_summary(gen)
    if ev is None:
        return
    src = "generalization/repricing_events.csv"
    for large, name in ((True, "big"), (False, "small")):
        part = ev[ev["large"] == large]
        cls = f"|move| {'>=' if large else '<'} 120 bp"
        reg.put(f"rep_{name}_events", str(int((part["offset"] == 0).sum())), f"{src}: {cls}")
        for off in (10, 20, 40):
            p = part[part["offset"] == off]
            w = f"{src}: {cls}, offset={off}"
            reg.put(f"rep_{name}_mae_{off}", fx(p["fair_mae_bp"].mean(), 1), w + ", mean")
            reg.put(f"rep_{name}_med_{off}", fx(p["fair_mae_bp"].median(), 1), w + ", median")
            reg.put(f"rep_{name}_mae_{off}_max", fx(p["fair_mae_bp"].max(), 1), w + ", max")
            reg.put(f"rep_{name}_cov_{off}", fx(p["fair_cov90"].mean(), 2), w + ", fair_cov90")
            reg.put(
                f"rep_{name}_conv_{off}",
                f"{int((p['fair_mae_bp'] < 20).sum())} of {len(p)}",
                w + ", events with fair_mae_bp < 20",
            )
    first = ev[ev["offset"] == 0]["first_trade_offset"]
    reg.put("rep_first_trade_med", fx(first.median(), 0), f"{src}: median first_trade_offset")
    reg.put("rep_first_trade_max", fx(first.max(), 0), f"{src}: max first_trade_offset")


def _tests(reg: Registry, repo: Path) -> None:
    total = 0
    for d in TEST_DIRS:
        out = subprocess.run(
            [sys.executable, "-m", "pytest", "--collect-only", "-q", f"tests/{d}"],
            cwd=repo,
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        n = sum(1 for line in out.splitlines() if "::" in line)
        reg.put(f"test_{d}", str(n), f"pytest --collect-only -q tests/{d}")
        total += n
    reg.put("test_total", str(total), "sum of the test directories")


def _ci(reg: Registry, ci: Path) -> None:
    runs: list[dict[str, Any]] = json.loads(ci.read_text(encoding="utf-8"))["runs"]
    make = [float(r["make_run_seconds"]) for r in runs]
    demo = [float(r["demo_seconds"]) for r in runs]
    src = f"{ci.name}: docker-e2e logs of runs " + ", ".join(str(r["run_id"]) for r in runs)
    reg.put("ci_makerun_min", fx(min(make), 1), src)
    reg.put("ci_makerun_max", fx(max(make), 1), src)
    reg.put("ci_demo_min", fx(min(demo), 1), src)
    reg.put("ci_demo_max", fx(max(demo), 1), src)
    reg.put("ci_n_runs", str(len(runs)), src)
    ids = [str(r["run_id"]) for r in runs]
    reg.put("ci_run_ids", ", ".join(ids[:-1]) + " and " + ids[-1] if len(ids) > 1 else ids[0], src)
    reg.put("ci_commit", str(runs[0]["commit"]), src)
    cov: dict[str, Any] = json.loads(ci.read_text(encoding="utf-8"))["coverage"]
    reg.put(
        "ci_coverage",
        str(int(cov["total_percent"])),
        f"{ci.name}: combined coverage (TOTAL line) of run {cov['run_id']}, commit {cov['commit']}",
    )


def build(
    repo: Path, bt: Path, bench: Path, gen: Path, ci: Path | None = None, tests: bool = True
) -> Registry:
    reg = Registry()
    _backtest(reg, bt)
    _bench(reg, bench)
    _generalization(reg, gen)
    if tests:
        _tests(reg, repo)
    if ci is not None and ci.is_file():
        _ci(reg, ci)
    return reg
