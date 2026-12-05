"""ivengine explain: the decomposition adds up to exactly what engine.value reports."""

from __future__ import annotations

import dataclasses
import json
import math
from pathlib import Path
from typing import Any

import pandas as pd
import pytest

from ivengine import cli, engine
from ivengine import flags as fl
from ivengine.data import load_market_data
from ivengine.explain import explain, render
from ivengine.sim import SimConfig, run_simulation

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "tiny_market"


@pytest.fixture(scope="module")
def sim_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    cfg = SimConfig()
    cfg = dataclasses.replace(
        cfg,
        issuers=dataclasses.replace(cfg.issuers, count=12),
        calendar=dataclasses.replace(cfg.calendar, horizon_days=90),
    )
    root = tmp_path_factory.mktemp("explain_sim")
    run_simulation(root, seed=5, scenario="baseline", config=cfg)
    return root


def _check_consistent(doc: dict[str, Any], row: pd.Series) -> None:
    p = doc["point"]
    assert p["spread"] == pytest.approx(row["spread"], abs=1e-15)
    assert p["components_sum"] == pytest.approx(p["spread"], abs=1e-12)
    s = doc["surface"]
    assert s["total"] == pytest.approx(row["surface"], abs=1e-12)
    parts = s["rating_effect"] + s["sector_effect"] + s["seniority_effect"] + s["tenor_term"]
    assert parts == pytest.approx(s["total"], abs=1e-15)
    r = doc["residual"]
    if r.get("predicted") is not None:
        assert r["predicted"] == pytest.approx(r["effect"], abs=1e-15)
    va = doc["variance"]
    total = sum(va[k] for k in ("var_surface", "var_issuer", "var_residual", "var_noise"))
    assert math.sqrt(total) == pytest.approx(va["sigma_hat"], rel=1e-12)
    if doc["issuer"] is not None:
        i = doc["issuer"]
        assert i["shrinkage_weight"] == pytest.approx(
            i["window_weight"] / (i["window_weight"] + i["kappa"])
        )


def test_explain_on_the_fixture_adds_up_and_names_every_flag() -> None:
    market, _ = load_market_data(FIXTURE)
    doc = explain("INE001A07011", "2025-02-18", market)
    row = engine.value("2025-02-18", market.as_of("2025-02-18")).frame.set_index("isin")
    _check_consistent(doc, row.loc["INE001A07011"])
    names = {f["flag"] for f in doc["flags"]}
    assert names == set(str(row.loc["INE001A07011", "flags"]).split("|"))
    assert all(f["meaning"] for f in doc["flags"])
    text = "\n".join(render(doc))
    assert "rho^lag x s x e_last" in text and "sigma_hat" in text


def test_explain_on_a_simulated_bond_matches_its_valuation_and_intervals(sim_dir: Path) -> None:
    market, _ = load_market_data(sim_dir)
    asof = pd.to_datetime(market.riskfree_quotes["quote_date"]).max().date()
    frame = engine.value(asof, market.as_of(asof)).frame.set_index("isin")
    traded = frame[frame["staleness_bd"].notna() & frame["spread_lo_90"].notna()]
    isin = str(traded.sort_values("staleness_bd").index[len(traded) // 2])
    doc = explain(isin, asof, market)
    row = frame.loc[isin]
    _check_consistent(doc, row)
    u = doc["uncertainty"]
    assert u["calib_n"] > 0 and u["staleness_group"] == row["calib_group"]
    assert u["calib_source"] == row["calib_source"]
    by_level = {x["level"]: x for x in u["levels"]}
    x = by_level[0.9]
    half = (row["spread_hi_90"] - row["spread_lo_90"]) / 2
    assert x["half_width_spread"] == pytest.approx(half, rel=1e-12)
    assert x["half_width_spread"] == pytest.approx(
        x["quantile"] * row["sigma_hat"] * u["stress_factor"], rel=1e-12
    )
    assert x["clean_price"] == [row["price_lo_90"], row["price_hi_90"]]
    assert doc["residual"]["lag_business_days"] == row["staleness_bd"]
    assert doc["level_index"]["band_value"] > 0


def test_every_flag_has_a_plain_english_meaning() -> None:
    assert set(fl.MEANINGS) == set(fl.ALL_FLAGS)
    assert all(len(m) > 10 for m in fl.MEANINGS.values())


def test_cli_explain_text_and_json(capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["explain", "--data", str(FIXTURE), "--asof", "2025-02-18", "--isin", "INE001A07011"]
    assert cli.main(argv) == 0
    out = capsys.readouterr().out
    assert out.startswith("INE001A07011 as of 2025-02-18") and "Flags" in out
    assert cli.main([*argv, "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["isin"] == "INE001A07011" and doc["point"]["clean_price"] > 0


def test_cli_explain_respects_overrides(capsys: pytest.CaptureFixture[str]) -> None:
    argv = ["explain", "--data", str(FIXTURE), "--asof", "2025-02-18", "--isin", "INE001A07011"]
    assert cli.main([*argv, "--json", "--set", "residual.enabled=false"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["residual"]["effect"] == 0.0


@pytest.mark.parametrize(
    ("isin", "asof"),
    [("NOPE00000000", "2025-02-18"), ("INE002B08033", "2023-01-02")],
)
def test_cli_explain_unknown_or_dead_bond_is_a_usage_error(isin: str, asof: str) -> None:
    argv = ["explain", "--data", str(FIXTURE), "--asof", asof, "--isin", isin]
    assert cli.main(argv) == 2
