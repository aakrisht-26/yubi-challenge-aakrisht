"""Seeded synthetic market generator with ground truth (for samples, backtests and stress tests).

Never imported by bondmath, curves, data, models, uncertainty or engine.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from ivengine.data import DataQualityReport, MarketData, load_market_data
from ivengine.sim.config import SCENARIOS, SimConfig, scenario_config
from ivengine.sim.generate import SimResult, generate_market
from ivengine.sim.realism import RealismSummary, realism_summary
from ivengine.sim.writer import write_market


@dataclass(frozen=True)
class SimulationRun:
    result: SimResult
    market: MarketData
    report: DataQualityReport
    realism: RealismSummary
    hashes: dict[str, str]


def run_simulation(
    out_dir: str | Path, seed: int, scenario: str = "baseline", config: SimConfig | None = None
) -> SimulationRun:
    """Generate a market, write it to ``out_dir``, load it back and summarize it."""
    cfg = scenario_config(scenario, config)
    result = generate_market(cfg, seed)
    hashes = write_market(result, cfg, seed, scenario, out_dir)
    market, report = load_market_data(out_dir)
    return SimulationRun(result, market, report, realism_summary(result, market, report), hashes)


__all__ = [
    "SCENARIOS",
    "RealismSummary",
    "SimConfig",
    "SimResult",
    "SimulationRun",
    "generate_market",
    "realism_summary",
    "run_simulation",
    "scenario_config",
    "write_market",
]
