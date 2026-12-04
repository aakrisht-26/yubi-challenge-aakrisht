"""Command-line entry point for IVE (the Illiquid Valuation Engine).

Commands: validate, value, check-quote, demo, simulate, backtest, bench.

Exit codes: 0 success; 2 usage error (bad arguments, unknown ISIN); 3 input data failed
validation (structural errors); 4 runtime error. Errors print one line, then details.
Set IVE_DEBUG=1 to print a traceback for runtime errors.
"""

from __future__ import annotations

import argparse
import datetime as dt
import os
import sys
import time
import traceback
from collections.abc import Callable, Sequence
from pathlib import Path

from ivengine import __version__

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_DATA = 3
EXIT_RUNTIME = 4
DEFAULT_SEED = 20261206
DEFAULT_OUT_ROOT = Path("data") / "generated"
DEFAULT_OUT = Path("out")
DEFAULT_BACKTEST_OUT = Path("out") / "backtest"
DEFAULT_BENCH_OUT = Path("out") / "bench"
FIXTURE_HINT = "tests/fixtures/tiny_market"


class UsageError(Exception):
    """A bad argument value: exit 2."""


SUBCOMMANDS: dict[str, tuple[str, str]] = {
    "validate": (
        "Load the four input files and print the data quality report.",
        f"examples:\n  ivengine validate --data {FIXTURE_HINT}\n"
        "  ivengine validate --data /data --out out   # also writes out/data_quality.json",
    ),
    "value": (
        "Value every live bond as of a date, using only data dated on or before it.",
        f"examples:\n  ivengine value --data {FIXTURE_HINT} --asof 2025-02-14 --out out\n"
        "  ivengine value --data /data --asof 2025-06-30 --levels 0.5,0.9,0.99 --out out\n\n"
        "writes valuations.csv, valuations.json, data_quality.json, summary.json and report.html\n"
        "(columns documented in docs/outputs.md). The input directory is only read.",
    ),
    "check-quote": (
        "Conformal plausibility check of a quoted clean price for one bond.",
        f"example:\n  ivengine check-quote --data {FIXTURE_HINT} --asof 2025-02-14 "
        "--isin INE001A07011 --price 101.10",
    ),
    "demo": (
        "Run the end-to-end demo on simulated sample data (one command).",
        "examples:\n  ivengine demo                 # about a minute\n"
        "  ivengine demo --full --jobs 4 # the complete validation suite instead\n\n"
        "writes everything under --out (default out/): data/, backtest/, valuations.*, "
        "summary.json, report.html",
    ),
    "simulate": (
        "Generate a synthetic market with ground truth.",
        "example:\n  ivengine simulate --scenario credit_stress --seed 7 --out data/generated/cs7",
    ),
    "backtest": (
        "Run the walk-forward backtest, stress scenarios, seeds and ablations.",
        "examples:\n  ivengine backtest --jobs 6\n  ivengine backtest --quick\n"
        "  ivengine backtest --scenarios baseline,calm --seeds 2 --no-ablations",
    ),
    "bench": (
        "Run latency and throughput benchmarks.",
        "examples:\n  ivengine bench --quick\n  ivengine bench --out out/bench",
    ),
}


def build_parser() -> argparse.ArgumentParser:
    """Top-level parser with one subparser per command."""
    parser = argparse.ArgumentParser(
        prog="ivengine",
        description="IVE: Illiquid Valuation Engine. Point estimates and calibrated intervals "
        "for bonds that rarely trade.",
        epilog="exit codes: 0 ok, 2 usage error, 3 data validation error, 4 runtime error",
    )
    parser.add_argument("--version", action="version", version=f"ivengine {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True
    p = {
        name: sub.add_parser(
            name,
            help=desc,
            description=desc,
            epilog=epilog,
            formatter_class=argparse.RawDescriptionHelpFormatter,
        )
        for name, (desc, epilog) in SUBCOMMANDS.items()
    }
    p["validate"].add_argument("--data", type=Path, required=True, help="input directory")
    p["validate"].add_argument(
        "--out", type=Path, default=None, help="also write data_quality.json here"
    )
    v = p["value"]
    v.add_argument("--data", type=Path, required=True, help="input directory (read only)")
    v.add_argument("--asof", required=True, help="valuation date, YYYY-MM-DD")
    v.add_argument(
        "--method", default="hier", help="hier (default), matrix, last_spread or last_price"
    )
    v.add_argument(
        "--levels",
        default=None,
        help="interval levels, comma-separated, e.g. 0.5,0.9,0.99 "
        "(default 0.5,0.8,0.9,0.95,0.99; 0.9 is always added for the grade)",
    )
    v.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory (default out)")
    q = p["check-quote"]
    q.add_argument("--data", type=Path, required=True, help="input directory")
    q.add_argument("--asof", required=True, help="date of the quote, YYYY-MM-DD")
    q.add_argument("--isin", required=True, help="bond ISIN")
    q.add_argument("--price", type=float, required=True, help="quoted clean price per 100")
    q.add_argument("--method", default="hier", help="valuation method (default hier)")
    d = p["demo"]
    d.add_argument("--full", action="store_true", help="run the complete validation suite")
    d.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output directory (default out)")
    d.add_argument(
        "--jobs",
        type=int,
        default=0,
        help="parallel backtest tasks for --full (default: CPU count)",
    )
    sim = p["simulate"]
    sim.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output directory (default: data/generated/<scenario>-seed<seed>)",
    )
    sim.add_argument("--seed", type=int, default=DEFAULT_SEED, help="random seed")
    sim.add_argument("--scenario", default="baseline", help="scenario preset name")
    bt = p["backtest"]
    bt.add_argument("--out", type=Path, default=DEFAULT_BACKTEST_OUT, help="output directory")
    bt.add_argument("--jobs", type=int, default=1, help="parallel tasks (days stay sequential)")
    bt.add_argument(
        "--quick",
        action="store_true",
        help="small market, baseline and credit_stress only, one seed, no ablations",
    )
    bt.add_argument("--scenarios", default=None, help="comma-separated scenario names")
    bt.add_argument("--seeds", type=int, default=None, help="number of robustness seeds (1-5)")
    bt.add_argument("--start-day", type=int, default=None, help="first evaluation business day")
    bt.add_argument("--no-ablations", action="store_true", help="skip the ablation variants")
    bench = p["bench"]
    bench.add_argument("--out", type=Path, default=DEFAULT_BENCH_OUT, help="output directory")
    bench.add_argument("--quick", action="store_true", help="short run (under 30 s)")
    return parser


def _say(msg: str) -> None:
    print(msg, flush=True)


def _parse_date(text: str) -> dt.date:
    try:
        return dt.date.fromisoformat(text)
    except ValueError:
        raise UsageError(f"--asof {text!r} is not a date in YYYY-MM-DD form") from None


def _parse_levels(text: str | None) -> tuple[float, ...] | None:
    if not text:
        return None
    out = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            x = float(part)
        except ValueError:
            raise UsageError(f"--levels: {part!r} is not a number") from None
        x = x / 100.0 if x > 1 else x
        if not 0 < x < 1:
            raise UsageError(f"--levels: {part!r} must be in (0, 1) or a percentage below 100")
        out.append(round(x, 6))
    if not out:
        raise UsageError("--levels: no level given")
    return tuple(sorted(set(out)))


def _check_method(method: str) -> None:
    from ivengine.engine import METHODS

    if method not in METHODS:
        raise UsageError(f"--method {method!r} is unknown; choose one of: {', '.join(METHODS)}")


def _load(data: Path):  # type: ignore[no-untyped-def]
    from ivengine.data import load_market_data

    if not data.is_dir():
        raise UsageError(f"--data {str(data)!r} is not a directory")
    return load_market_data(data)


# --- commands ------------------------------------------------------------------------------------


def _cmd_validate(args: argparse.Namespace) -> int:
    import pandas as pd

    from ivengine.atomic import write_json
    from ivengine.report.outputs import data_quality_dict

    market, report = _load(args.data)
    t = market.trades
    q = pd.to_datetime(market.riskfree_quotes["quote_date"])
    print(f"ivengine validate: {args.data}: OK (no structural errors)")
    print(
        f"  bonds {len(market.bonds)}, rating actions {len(market.rating_actions)}, "
        f"trades {len(t)}, risk-free quotes {len(market.riskfree_quotes)}"
    )
    if len(q):
        print(f"  quote dates {q.min().date()} to {q.max().date()} ({q.dt.date.nunique()} days)")
    print("  " + report.summary().replace("\n", "\n  "))
    if args.out is not None:
        write_json(args.out / "data_quality.json", data_quality_dict(report))
        print(f"  wrote {args.out / 'data_quality.json'}")
    return EXIT_OK


def _cmd_value(args: argparse.Namespace) -> int:
    from ivengine.report.run import run_value

    asof = _parse_date(args.asof)
    levels = _parse_levels(args.levels)
    _check_method(args.method)
    market, report = _load(args.data)
    start = time.perf_counter()
    res = run_value(market, report, args.data, asof, args.out, method=args.method, levels=levels)
    val = res.summary["valuation"]
    print(
        f"ivengine value: {val['bonds_valued']} of {val['bonds_live']} live bonds valued as of "
        f"{asof} ({time.perf_counter() - start:.1f} s) -> {args.out}"
    )
    print("  grades: " + (", ".join(f"{k} {n}" for k, n in val["grades"].items()) or "none"))
    if val["flags"]:
        print("  flags: " + ", ".join(f"{k} {n}" for k, n in val["flags"].items()))
    print("  files: valuations.csv, valuations.json, data_quality.json, summary.json, report.html")
    return EXIT_OK


def _cmd_check_quote(args: argparse.Namespace) -> int:
    from ivengine.report.run import engine_config, quote_check

    asof = _parse_date(args.asof)
    _check_method(args.method)
    market, _ = _load(args.data)
    view = market.as_of(asof)
    if args.isin not in set(view.bonds["isin"]):
        raise UsageError(f"--isin {args.isin!r} is not in bonds.csv")
    try:
        q = quote_check(view, engine_config(), asof, args.isin, args.price, args.method)
    except KeyError:
        raise UsageError(f"{args.isin} is not alive on {asof} (issue to maturity)") from None
    print(f"ivengine check-quote: {q['isin']} at {q['clean_price']:.4f} on {q['asof']}")
    lo, hi = q["price_lo_90"], q["price_hi_90"]
    rng = f"{lo:.4f} to {hi:.4f}" if lo == lo and hi == hi else "none (insufficient calibration)"
    print(f"  model clean price {q['model_clean_price']:.4f}, 90% range {rng}")
    print(
        f"  conformal p-value {q['p_value']:.4f} (calibration group {q['calib_group']}, "
        f"n {q['calib_n']}); verdict: {q['verdict']}"
    )
    return EXIT_OK


def _cmd_demo(args: argparse.Namespace) -> int:
    from ivengine.report.demo import DemoConfig, format_summary, run_demo

    jobs = max(0, args.jobs)
    cfg = DemoConfig.full_suite(jobs) if args.full else DemoConfig(jobs=jobs)
    start = time.perf_counter()
    mode = "full validation suite" if args.full else "default"
    print(f"ivengine demo ({mode}) -> {args.out}", flush=True)
    summary = run_demo(args.out, cfg, progress=lambda m: _say(f"  {m}"))
    print(format_summary(summary))
    print(
        f"ivengine demo: done in {time.perf_counter() - start:.1f} s; open "
        f"{args.out / 'report.html'}"
    )
    return EXIT_OK


def _cmd_simulate(args: argparse.Namespace) -> int:
    from ivengine.sim import SCENARIOS, run_simulation

    if args.scenario not in SCENARIOS:
        raise UsageError(
            f"unknown scenario {args.scenario!r}; choose one of: " + ", ".join(SCENARIOS)
        )
    target = (
        args.out
        if args.out is not None
        else (DEFAULT_OUT_ROOT / f"{args.scenario}-seed{args.seed}")
    )
    start = time.perf_counter()
    run = run_simulation(target, seed=args.seed, scenario=args.scenario)
    elapsed = time.perf_counter() - start
    print(
        f"ivengine simulate: scenario {args.scenario}, seed {args.seed} -> {target} "
        f"({elapsed:.1f} s)"
    )
    print(run.realism.render())
    return EXIT_OK


def _backtest_config(args: argparse.Namespace) -> object:
    import dataclasses

    from ivengine.backtest import BacktestConfig
    from ivengine.backtest.runner import SCENARIOS as BT_SCENARIOS

    cfg = BacktestConfig()
    r = dataclasses.replace
    if args.quick:
        cfg = r(
            cfg,
            scenarios=("baseline", "credit_stress"),
            seeds=cfg.seeds[:1],
            robustness_scenarios=(),
            ablations=(),
            filter_comparison=("credit_stress",),
            issuers=40,
            horizon_days=200,
            bootstrap_reps=500,
        )
    if args.scenarios:
        names = tuple(x.strip() for x in args.scenarios.split(",") if x.strip())
        unknown = [x for x in names if x not in BT_SCENARIOS]
        if unknown:
            raise UsageError(
                f"unknown scenario(s) {', '.join(unknown)}; choose from: {', '.join(BT_SCENARIOS)}"
            )
        cfg = r(cfg, scenarios=names)
    if args.seeds is not None:
        if not 1 <= args.seeds <= len(BacktestConfig().seeds):
            raise UsageError(f"--seeds must be between 1 and {len(BacktestConfig().seeds)}")
        cfg = r(cfg, seeds=BacktestConfig().seeds[: args.seeds])
    if args.start_day is not None:
        cfg = r(cfg, start_day=args.start_day)
    if args.no_ablations:
        cfg = r(cfg, ablations=())
    return cfg


def _cmd_backtest(args: argparse.Namespace) -> int:
    from ivengine.backtest import BacktestConfig, run_backtest

    cfg = _backtest_config(args)
    assert isinstance(cfg, BacktestConfig)
    start = time.perf_counter()
    metrics, _ = run_backtest(
        args.out, cfg, jobs=max(1, args.jobs), progress=lambda m: _say(f"  {m}")
    )
    elapsed = time.perf_counter() - start
    print(f"ivengine backtest: {len(metrics['tasks'])} tasks -> {args.out} ({elapsed:.1f} s)")
    for row in metrics["summary"]["scenarios"]:
        print(
            f"  {row['scenario']:<18} MAE {row['mae_holdout_bp']:6.2f} bp  "
            f"cov90 {row['cov90']:.3f} [{row['cov90_wilson_lo']:.3f}, {row['cov90_wilson_hi']:.3f}]"
            f"  Kupiec p {row['kupiec_p90']:.3f}"
        )
    return EXIT_OK


def _cmd_bench(args: argparse.Namespace) -> int:
    from ivengine.bench import run_bench

    start = time.perf_counter()
    run_bench(args.out, quick=args.quick, progress=lambda m: _say(f"  {m}"))
    elapsed = time.perf_counter() - start
    mode = "quick" if args.quick else "full"
    print(f"ivengine bench ({mode}): -> {args.out / 'bench.json'} ({elapsed:.1f} s)")
    return EXIT_OK


COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "validate": _cmd_validate,
    "value": _cmd_value,
    "check-quote": _cmd_check_quote,
    "demo": _cmd_demo,
    "simulate": _cmd_simulate,
    "backtest": _cmd_backtest,
    "bench": _cmd_bench,
}


def main(argv: Sequence[str] | None = None) -> int:
    """Parse ``argv``, run the command and return its exit status."""
    from ivengine.data import DataValidationError

    args = build_parser().parse_args(argv)
    name = f"ivengine {args.command}"
    try:
        return COMMANDS[args.command](args)
    except UsageError as exc:
        print(f"{name}: error: {exc}", file=sys.stderr)
        print(f"  see: ivengine {args.command} --help", file=sys.stderr)
        return EXIT_USAGE
    except DataValidationError as exc:
        n = len(exc.issues)
        print(
            f"{name}: input data failed validation ({n} structural problem{'s' if n != 1 else ''})",
            file=sys.stderr,
        )
        for line in str(exc).splitlines()[1:]:
            print(line, file=sys.stderr)
        print("  the input contract is documented in docs/data-contract.md", file=sys.stderr)
        return EXIT_DATA
    except Exception as exc:
        print(f"{name}: runtime error: {type(exc).__name__}: {exc}", file=sys.stderr)
        if os.environ.get("IVE_DEBUG"):
            traceback.print_exc()
        else:
            print("  set IVE_DEBUG=1 for a traceback", file=sys.stderr)
        return EXIT_RUNTIME


if __name__ == "__main__":
    sys.exit(main())
