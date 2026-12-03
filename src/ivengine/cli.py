"""Command-line entry point for IVE.

Subcommands: demo, value, backtest, simulate, bench. Only ``demo`` is wired up in the
scaffold; the others exit with status 2 until their step lands.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from ivengine import __version__

EXIT_OK = 0
EXIT_NOT_IMPLEMENTED = 2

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
    for name, help_text in SUBCOMMANDS.items():
        sub.add_parser(name, help=help_text, description=help_text)
    return parser


def _run_demo() -> int:
    print(f"ivengine {__version__}")
    print("scaffold ok")
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    """Parse ``argv`` and dispatch to the selected subcommand. Returns the exit status."""
    args = build_parser().parse_args(argv)
    if args.command == "demo":
        return _run_demo()
    print(f"ivengine {args.command}: not implemented yet", file=sys.stderr)
    return EXIT_NOT_IMPLEMENTED


if __name__ == "__main__":
    sys.exit(main())
