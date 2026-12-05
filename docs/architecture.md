# Architecture

How the package is layered, how data moves through one valuation, and what is cached. Formulas
are in [methodology.md](methodology.md); commands and outputs in [outputs.md](outputs.md).

## Layers and dependency rules

```mermaid
flowchart BT
    bondmath["bondmath (NumPy only)"]
    config["config, flags, atomic"]
    data["data"] --> bondmath
    curves["curves"] --> config
    models["models"] --> curves
    models --> data
    uncertainty["uncertainty"] --> bondmath
    uncertainty --> config
    engine["engine.py"] --> models
    engine --> uncertainty
    explain["explain.py"] --> engine
    service["service.py (REST)"] --> explain
    service --> report
    service --> observability["observability.py"]
    overrides["overrides.py"] --> config
    sim["sim"] --> data
    backtest["backtest"] --> engine
    backtest --> sim
    report["report"] --> backtest
    report --> engine
    bench["bench"] --> backtest
    cli["cli.py"] --> report
    cli --> bench
    cli --> explain
    cli --> service
    cli --> overrides
```

The engine side is `bondmath`, `curves`, `data`, `models`, `uncertainty`, `engine.py`,
`config.py`, `flags.py`, `overrides.py` (the `--set` parser) and `explain.py` (the decomposition
behind `ivengine explain`). Its rules:

| rule | why | enforced by |
| --- | --- | --- |
| `bondmath` imports only the standard library, NumPy and itself | the pricing core stays small, fast and testable on its own | `tests/architecture/test_bondmath_imports.py` |
| the engine side never imports `sim` | the engine must run unchanged on real data and can never see the simulator's ground truth | `tests/architecture/test_layering.py::test_engine_side_never_imports_sim` |
| only `sim` (which writes it) and `backtest` (which reads it) refer to the ground-truth folder | no valuation path can read fair values | `tests/architecture/test_layering.py::test_only_sim_and_backtest_refer_to_the_truth_folder` |
| every configurable number lives in `config.py` | no hidden constants; one config hash identifies a run's methodology | review; `summary.json` records the config sha256 |

Above the engine: `backtest` evaluates the engine against the simulator (including the
generalization study, `backtest/generalization.py`), `report` writes output files and runs the
demo, `bench` measures latency, `service.py` serves `value`, `explain` and the quote check over
HTTP (FastAPI; requests that run the engine are serialized by a lock because the caches below are
shared; `observability.py` adds the request IDs, the JSON access log and the Prometheus
metrics, whose latency buckets are operational settings, not methodology), and `cli.py` exposes
all of them.
`tests/architecture/test_docs.py` checks the SUBMISSION.md template and word limit.

## Data flow of one valuation

1. **Load** (`data/loader.py`): the four CSV files are parsed and validated. Structural errors
   raise one `DataValidationError` listing every problem (file, row, column, reason); row-level
   problems in trades (unknown ISIN, trade before issue or on or after maturity, non-positive
   price or notional) are quarantined and reported; exact duplicates are
   removed. The result is an immutable `MarketData`; `market.as_of(t)` keeps only records dated
   on or before t.
2. **Curve** (`curves/`): one Nelson-Siegel or Svensson fit per quote date, robust to bad quotes.
   A valuation uses the latest quote date within 5 business days.
3. **Observations** (`models/observations.py`): each clean trade becomes a spread over the curve
   on an effective-annual basis; prints far from their bond-day's median are dropped.
4. **Daily fits** (`models/estimator.py`): observation days are processed in date order. Each
   day applies the cross-sectional outlier filter, updates the rating-band level indices, and
   fits the surface, issuer effects, residual dynamics and the matrix baseline on a window that
   ends on that day.
5. **Valuation** (`engine.value`): for every live bond, the surface value plus issuer effect plus
   decayed residual gives the spread; bondmath turns it into yield, prices and risk in one
   vectorized call.
6. **Calibration** (`uncertainty/`): hold-out scores of earlier days give the conformal quantile
   per staleness group and level through the fallback ladder, scaled by the stress factor and
   adjusted by ACI; intervals are mapped to yield and price.
7. **Outputs** (`report/`): CSV, JSON and the HTML report, each written atomically.

## Caching

Everything the engine computes for day d uses only data dated on or before d, so each result is
computed once and reused by every later call.

| cache | key | holds | where |
| --- | --- | --- | --- |
| estimator | (MarketData object, EngineConfig) | one `Estimator` per market and config; dropped when the market is garbage-collected (weak reference) | `engine.estimator_for` |
| curve fits | quote date | the fitted curve (or none) | `curves/book.py` |
| daily fits | calendar day | surface, issuer effects, residual dynamics, matrix, level indices | `FitHistory` in `models/estimator.py` |
| hold-out fold fits | (day, fold) | the day's fit without one fold's bonds, shared by every method | `Estimator.fold_fit` |
| hold-out predictions | (method, day) | the day's hold-out frame and scores | `Estimator.holdout_cache` |
| calibration state | method | raw and devolatilised scores per day, stress factor, ACI snapshots, calibrations per date | `uncertainty/calibration.py` |

Consequences: a cold `value(t)` processes every day up to t once (fits and hold-outs, because the
calibration needs them); a later `value(t + 1)` adds one day. The walk-forward backtest therefore
costs about one cold start plus one incremental day per evaluation day per method. Processing is
sequential in date order inside one estimator; parallelism is across independent tasks
(scenarios, seeds, ablations, the demo's stress stage) in separate processes, which is why
`--jobs` cannot change any result.

## Determinism

All randomness (simulator, bootstrap) comes from explicit seeds through `numpy.random.Generator`
objects. Hold-out folds are assigned by sorted ISIN. Tables are written with fixed float formats
and sorted keys, so the same commit and seed give byte-identical backtest files for any `--jobs`
(`tests/unit/test_backtest.py`).
