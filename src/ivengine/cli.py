"""Command-line entry point for IVE.

Subcommands: demo, value, backtest, simulate, bench. ``value`` exits with status 2 until its
step lands; ``demo`` is a placeholder.
"""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from ivengine import __version__

EXIT_OK = 0
EXIT_NOT_IMPLEMENTED = 2
EXIT_USAGE = 2
DEFAULT_SEED = 20261206
DEFAULT_OUT_ROOT = Path("data") / "generated"
DEFAULT_BACKTEST_OUT = Path("out") / "backtest"
DEFAULT_BENCH_OUT = Path("out") / "bench"

SUBCOMMANDS: dict[str, str] = {
    "demo": "Run the end-to-end demo on sample data.",
    "value": "Value bonds as of a date from an input data directory.",
    "backtest": "Run the walk-forward backtest and stress scenarios.",
    "simulate": "Generate a synthetic market with ground truth.",
    "bench": "Run latency and throughput benchmarks.",
}


def build_parser() -> argparse.ArgumentParser:
    """Build the top-level argument parser with one subparser per subcommand."""
    parser = argparse.ArgumentParser(
        prog="ivengine",
        description="IVE: Illiquid Valuation Engine.",
    )
    parser.add_argument("--version", action="version", version=f"ivengine {__version__}")
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")
    sub.required = True
    parsers = {
        name: sub.add_parser(name, help=help_text, description=help_text)
        for name, help_text in SUBCOMMANDS.items()
    }
    sim = parsers["simulate"]
    sim.add_argument(
        "--out",
        type=Path,
        default=None,
        help="output directory (default: data/generated/<scenario>-seed<seed>)",
    )
    sim.add_argument("--seed", type=int, default=DEFAULT_SEED, help="random seed")
    sim.add_argument("--scenario", default="baseline", help="scenario preset name")
    bt = parsers["backtest"]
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
    bench = parsers["bench"]
    bench.add_argument("--out", type=Path, default=DEFAULT_BENCH_OUT, help="output directory")
    bench.add_argument("--quick", action="store_true", help="short run (under 30 s)")
    return parser


def _run_demo() -> int:
    print(f"ivengine {__version__}")
    print("scaffold ok")
    return EXIT_OK


def _run_simulate(out: Path | None, seed: int, scenario: str) -> int:
    from ivengine.sim import SCENARIOS, run_simulation

    if scenario not in SCENARIOS:
        print(
            f"ivengine simulate: unknown scenario {scenario!r}; choose one of: "
            + ", ".join(SCENARIOS),
            file=sys.stderr,
        )
        return EXIT_USAGE
    target = out if out is not None else DEFAULT_OUT_ROOT / f"{scenario}-seed{seed}"
    start = time.perf_counter()
    run = run_simulation(target, seed=seed, scenario=scenario)
    elapsed = time.perf_counter() - start
    print(f"ivengine simulate: scenario {scenario}, seed {seed} -> {target} ({elapsed:.1f} s)")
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
            raise ValueError(
                f"unknown scenario(s) {', '.join(unknown)}; choose from: {', '.join(BT_SCENARIOS)}"
            )
        cfg = r(cfg, scenarios=names)
    if args.seeds is not None:
        if not 1 <= args.seeds <= len(BacktestConfig().seeds):
            raise ValueError(f"--seeds must be between 1 and {len(BacktestConfig().seeds)}")
        cfg = r(cfg, seeds=BacktestConfig().seeds[: args.seeds])
    if args.start_day is not None:
        cfg = r(cfg, start_day=args.start_day)
    if args.no_ablations:
        cfg = r(cfg, ablations=())
    return cfg


def _run_backtest(args: argparse.Namespace) -> int:
    from ivengine.backtest import BacktestConfig, run_backtest

    try:
        cfg = _backtest_config(args)
    except ValueError as exc:
        print(f"ivengine backtest: {exc}", file=sys.stderr)
        return EXIT_USAGE
    assert isinstance(cfg, BacktestConfig)
    start = time.perf_counter()
    metrics, _ = run_backtest(
        args.out, cfg, jobs=max(1, args.jobs), progress=lambda m: print(f"  {m}", flush=True)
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


def _run_bench(args: argparse.Namespace) -> int:
    from ivengine.bench import run_bench

    start = time.perf_counter()
    run_bench(args.out, quick=args.quick, progress=lambda m: print(f"  {m}", flush=True))
    elapsed = time.perf_counter() - start
    mode = "quick" if args.quick else "full"
    print(f"ivengine bench ({mode}): -> {args.out / 'bench.json'} ({elapsed:.1f} s)")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    """Parse ``argv`` and dispatch to the selected subcommand. Returns the exit status."""
    args = build_parser().parse_args(argv)
    if args.command == "demo":
        return _run_demo()
    if args.command == "simulate":
        return _run_simulate(args.out, args.seed, args.scenario)
    if args.command == "backtest":
        return _run_backtest(args)
    if args.command == "bench":
        return _run_bench(args)
    print(f"ivengine {args.command}: not implemented yet", file=sys.stderr)
    return EXIT_NOT_IMPLEMENTED


if __name__ == "__main__":
    sys.exit(main())
