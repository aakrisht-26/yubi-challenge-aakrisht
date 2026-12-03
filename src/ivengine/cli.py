"""Command-line entry point for IVE.

Subcommands: demo, value, backtest, simulate, bench. ``demo`` and ``simulate`` are wired up;
the others exit with status 2 until their step lands.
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


def main(argv: Sequence[str] | None = None) -> int:
    """Parse ``argv`` and dispatch to the selected subcommand. Returns the exit status."""
    args = build_parser().parse_args(argv)
    if args.command == "demo":
        return _run_demo()
    if args.command == "simulate":
        return _run_simulate(args.out, args.seed, args.scenario)
    print(f"ivengine {args.command}: not implemented yet", file=sys.stderr)
    return EXIT_NOT_IMPLEMENTED


if __name__ == "__main__":
    sys.exit(main())
