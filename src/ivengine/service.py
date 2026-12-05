"""REST valuation service over the engine: ``ivengine serve --data DIR``.

``create_app(data_dir)`` loads and validates the four contract files once, when the app is
created; the resulting ``MarketData`` is immutable and nothing is written to ``data_dir``. Every
request values that market as of its own date, using only records dated on or before it, with the
same code paths as the CLI (``engine.value``, ``report.run.quote_check``, ``explain.explain``), so
the API and the CLI give identical numbers.

The engine memoizes daily fits per market and config and those caches are not thread-safe, so
requests that touch the engine run one at a time under a lock. Responses follow the columns and
keys of docs/outputs.md; numbers that the engine cannot support are ``null`` (NaN in the CSV)
and the ``flags`` field says why. Interactive OpenAPI documentation is served at ``/docs``.

Every response carries an ``X-Request-ID`` header, every request is logged as one JSON line and
``GET /metrics`` serves request counts and latency histograms in the Prometheus text format
(``ivengine.observability``).
"""

from __future__ import annotations

import datetime as dt
import math
import threading
from collections.abc import Hashable
from pathlib import Path
from typing import Annotated, Any, Literal

import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator

from ivengine import __version__, engine
from ivengine.config import EngineConfig
from ivengine.data import load_market_data
from ivengine.explain import explain
from ivengine.observability import CONTENT_TYPE, Metrics, Observability
from ivengine.report.outputs import BASE_COLUMNS, export_frame
from ivengine.report.run import engine_config, quote_check
from ivengine.uncertainty.intervals import level_tag

Number = float | None


def _num(x: Any) -> float | None:
    """A finite float, or None for NaN, inf, None and empty values."""
    if x is None or (isinstance(x, str) and x == ""):
        return None
    try:
        f = float(x)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _text(x: Any) -> str | None:
    if x is None or (isinstance(x, float) and math.isnan(x)) or x == "":
        return None
    return str(x)


# --- response and request models ------------------------------------------------------------------


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Health(Model):
    status: Literal["ok"]
    version: str
    bonds: int = Field(description="rows of bonds.csv")
    trades: int = Field(description="clean trades after validation and quarantine")
    quarantined_rows: int
    first_quote_date: dt.date | None
    last_quote_date: dt.date | None


class Bond(Model):
    isin: str
    issuer_id: str
    sector: str
    seniority: str
    coupon_rate: float
    coupon_freq: int
    day_count: str
    issue_date: dt.date
    maturity_date: dt.date
    face_value: float
    issue_size: float | None
    eom: bool = Field(description="end-of-month schedule rule")


class BondList(Model):
    count: int
    bonds: list[Bond]


def _levels(values: list[float] | None) -> list[float] | None:
    """Decimals in (0, 1) or percentages below 100, as in ``value --levels``."""
    if values is None:
        return None
    out = []
    for x in values:
        if not math.isfinite(x):
            raise ValueError(f"level {x} is not a finite number")
        y = x / 100.0 if x > 1 else x
        if not 0 < y < 1:
            raise ValueError(f"level {x} must be in (0, 1) or a percentage below 100")
        out.append(round(y, 6))
    if not out:
        raise ValueError("levels is empty; leave it out for the defaults")
    return sorted(set(out))


class ValueRequest(Model):
    asof: dt.date = Field(description="valuation date; only records dated on or before it are used")
    isins: list[str] | None = Field(
        default=None, description="bonds to return (default: every live bond)", min_length=1
    )
    levels: list[float] | None = Field(
        default=None,
        description="interval levels as decimals or percentages (default 50, 80, 90, 95, 99); "
        "90% is always added because the grade uses it",
    )

    @field_validator("levels")
    @classmethod
    def _check_levels(cls, v: list[float] | None) -> list[float] | None:
        return _levels(v)


class Interval(Model):
    """The ``<column>_<L>`` columns of valuations.csv for one level L."""

    level: float
    spread_lo: Number
    spread_hi: Number
    yield_lo: Number
    yield_hi: Number
    price_lo: Number = Field(description="clean price at the high yield")
    price_hi: Number = Field(description="clean price at the low yield")
    alpha_eff: Number


class Valuation(Model):
    """One row of valuations.csv (docs/outputs.md), with the per-level columns in ``intervals``."""

    asof: dt.date
    method: str
    isin: str
    issuer_id: str
    rating: str | None
    rating_ordinal: int | None
    sector: str
    tenor_years: Number
    staleness_bd: Number
    last_obs_date: dt.date | None
    curve_eay: Number
    spread: Number
    spread_bp: Number
    yield_: Number = Field(alias="yield")
    yield_eay: Number
    clean_price: Number
    dirty_price: Number
    accrued: Number
    modified_duration: Number
    dv01: Number
    surface: Number
    issuer_effect: Number
    residual_effect: Number
    sigma_hat: Number
    stress_factor: Number
    calib_group: str | None
    calib_source: str | None
    calib_n: int | None
    intervals: list[Interval]
    yield_half_width_bp: Number
    grade: str | None
    flags: list[str]

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ValueResponse(Model):
    asof: dt.date
    method: str
    levels: list[float]
    count: int
    valuations: list[Valuation]


class CheckQuoteRequest(Model):
    asof: dt.date
    isin: str = Field(min_length=1)
    price: float = Field(gt=0, description="quoted clean price per 100 face")

    @field_validator("price")
    @classmethod
    def _finite(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("price must be a finite number")
        return v


class CheckQuoteResponse(Model):
    """The quote check of ``ivengine check-quote`` (summary.json ``quote_check``)."""

    isin: str
    asof: dt.date
    clean_price: float
    quote_spread: Number
    model_spread: Number
    model_clean_price: Number
    price_lo_90: Number
    price_hi_90: Number
    sigma_hat: Number
    score: Number
    p_value: Number
    calib_group: str
    calib_n: int
    verdict: Literal["consistent", "suspicious", "unavailable"]


class LevelDetail(Model):
    level: float
    source: str | None
    alpha_eff: Number
    quantile: Number
    half_width_spread: Number
    spread: list[Number]
    yield_: list[Number] = Field(alias="yield")
    clean_price: list[Number]

    model_config = ConfigDict(extra="forbid", populate_by_name=True)


class ExplainUncertainty(Model):
    enabled: bool
    stress_factor: Number = None
    staleness_group: str | None = None
    calib_source: str | None = None
    calib_n: int | None = None
    levels: list[LevelDetail] = []
    grade: str | None = None


class FlagMeaning(Model):
    flag: str
    meaning: str


class Explanation(Model):
    """The decomposition printed by ``ivengine explain --json`` (docs/outputs.md, explain)."""

    isin: str
    asof: dt.date
    method: str
    bond: dict[str, Any]
    curve: dict[str, Any]
    surface: dict[str, Any] | None
    level_index: dict[str, Any]
    issuer: dict[str, Any] | None
    residual: dict[str, Any]
    point: dict[str, Any]
    variance: dict[str, Any]
    uncertainty: ExplainUncertainty
    flags: list[FlagMeaning]


# --- application ---------------------------------------------------------------------------------


def _clean(obj: Any) -> Any:
    """JSON-ready copy: NaN and inf become None, recursively."""
    if isinstance(obj, dict):
        return {k: _clean(v) for k, v in obj.items()}
    if isinstance(obj, list | tuple):
        return [_clean(v) for v in obj]
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    return obj


def _echo(obj: Any) -> Any:
    """Validation errors as JSON: non-finite numbers in the echoed input become strings."""

    def fix(x: Any) -> Any:
        if isinstance(x, dict):
            return {k: fix(v) for k, v in x.items()}
        if isinstance(x, list):
            return [fix(v) for v in x]
        if isinstance(x, float) and not math.isfinite(x):
            return str(x)
        return x

    return fix(jsonable_encoder(obj, custom_encoder={float: lambda x: x}))


def _row(rec: dict[Hashable, Any], levels: list[float]) -> Valuation:
    out: dict[str, Any] = {}
    for c in BASE_COLUMNS:
        v = rec.get(c)
        if c in ("asof", "method", "isin", "issuer_id", "sector"):
            out[c] = str(v)
        elif c in ("rating", "calib_group", "calib_source") or c == "last_obs_date":
            out[c] = _text(v)
        elif c in ("rating_ordinal", "calib_n"):
            f = _num(v)
            out[c] = None if f is None else int(f)
        else:
            out[c] = _num(v)
    out["intervals"] = [
        {
            "level": lv,
            **{
                k: _num(rec.get(f"{k}_{level_tag(lv)}"))
                for k in ("spread_lo", "spread_hi", "yield_lo", "yield_hi", "price_lo", "price_hi")
            },
            "alpha_eff": _num(rec.get(f"alpha_eff_{level_tag(lv)}")),
        }
        for lv in levels
    ]
    out["yield_half_width_bp"] = _num(rec.get("yield_half_width_bp"))
    out["grade"] = _text(rec.get("grade"))
    flags = _text(rec.get("flags"))
    out["flags"] = [] if flags is None else [f for f in flags.split("|") if f]
    return Valuation.model_validate(out)


class Service:
    """The loaded market and the engine lock shared by every request."""

    def __init__(self, data_dir: Path, config: EngineConfig | None = None) -> None:
        self.market, self.report = load_market_data(data_dir)
        self.config = config or EngineConfig()
        self.lock = threading.Lock()
        self.isins = frozenset(str(x) for x in self.market.bonds["isin"])

    def known(self, isins: list[str]) -> None:
        unknown = sorted(set(isins) - self.isins)
        if unknown:
            raise HTTPException(404, f"not in bonds.csv: {', '.join(unknown)}")


def create_app(data_dir: str | Path, config: EngineConfig | None = None) -> FastAPI:
    """The service for one data directory, loaded and validated now (DataValidationError if the
    files fail the contract)."""
    svc = Service(Path(data_dir), config)
    app = FastAPI(
        title="IVE: Illiquid Valuation Engine",
        version=__version__,
        description=(
            "Fair values with calibrated prediction intervals for rarely traded bonds. Every "
            "request uses only records dated on or before its as-of date. Units: rates, yields "
            "and spreads are decimals per annum (`spread_bp` in basis points); prices are per 100 "
            "of face. Columns and flags: docs/outputs.md."
        ),
    )
    app.state.service = svc
    metrics = Metrics()
    app.state.metrics = metrics
    app.add_middleware(Observability, metrics=metrics, routes=lambda: app.routes)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
        # The default handler echoes the rejected input, and a non-finite number in it (a price
        # of Infinity) cannot be written as JSON: it would turn a 422 into a 500.
        return JSONResponse(status_code=422, content={"detail": _echo(exc.errors())})

    @app.get("/health", response_model=Health, summary="Service and data status")
    def health() -> Health:
        q = pd.to_datetime(svc.market.riskfree_quotes["quote_date"])
        return Health(
            status="ok",
            version=__version__,
            bonds=len(svc.market.bonds),
            trades=len(svc.market.trades),
            quarantined_rows=svc.report.quarantined_count,
            first_quote_date=q.min().date() if len(q) else None,
            last_quote_date=q.max().date() if len(q) else None,
        )

    @app.get("/bonds", response_model=BondList, summary="Static data of every bond (bonds.csv)")
    def bonds() -> BondList:
        rows = svc.market.bonds.sort_values("isin").to_dict("records")
        out = [
            Bond.model_validate(
                {
                    **{k: v for k, v in r.items()},
                    "issue_date": pd.Timestamp(r["issue_date"]).date(),
                    "maturity_date": pd.Timestamp(r["maturity_date"]).date(),
                    "issue_size": _num(r.get("issue_size")),
                }
            )
            for r in rows
        ]
        return BondList(count=len(out), bonds=out)

    @app.post("/value", response_model=ValueResponse, summary="Value live bonds as of a date")
    def value(req: ValueRequest) -> ValueResponse:
        if req.isins is not None:
            svc.known(req.isins)
        cfg = engine_config(None if req.levels is None else tuple(req.levels), svc.config)
        levels = sorted(cfg.uncertainty.levels)
        with svc.lock:
            v = engine.value(req.asof, svc.market.as_of(req.asof), cfg, "hier")
        table = export_frame(v, tuple(levels))
        if req.isins is not None:
            wanted = list(dict.fromkeys(req.isins))
            dead = sorted(set(wanted) - set(table["isin"]))
            if dead:
                raise HTTPException(
                    422, f"not alive on {req.asof} (issue to maturity): {', '.join(dead)}"
                )
            table = table.set_index("isin", drop=False).loc[wanted]
        rows = [_row(r, levels) for r in table.to_dict("records")]
        return ValueResponse(
            asof=req.asof, method="hier", levels=levels, count=len(rows), valuations=rows
        )

    @app.get(
        "/explain/{isin}",
        response_model=Explanation,
        summary="Decomposition of one bond's valuation (ivengine explain)",
    )
    def explain_bond(
        isin: str, asof: Annotated[dt.date, Query(description="valuation date, YYYY-MM-DD")]
    ) -> Explanation:
        svc.known([isin])
        try:
            with svc.lock:
                doc = explain(isin, asof, svc.market, svc.config)
        except KeyError:
            raise HTTPException(422, f"{isin} is not alive on {asof} (issue to maturity)") from None
        return Explanation.model_validate(_clean(doc))

    @app.post(
        "/check-quote",
        response_model=CheckQuoteResponse,
        summary="Conformal p-value of a quoted clean price (ivengine check-quote)",
    )
    def check_quote(req: CheckQuoteRequest) -> CheckQuoteResponse:
        svc.known([req.isin])
        view = svc.market.as_of(req.asof)
        try:
            with svc.lock:
                q = quote_check(view, engine_config(base=svc.config), req.asof, req.isin, req.price)
        except KeyError:
            raise HTTPException(
                422, f"{req.isin} is not alive on {req.asof} (issue to maturity)"
            ) from None
        return CheckQuoteResponse.model_validate(_clean(q))

    @app.get(
        "/metrics",
        response_class=PlainTextResponse,
        summary="Request counts and latency histograms (Prometheus text format 0.0.4)",
    )
    def prometheus_metrics() -> Response:
        return Response(metrics.render(__version__), media_type=CONTENT_TYPE)

    return app
