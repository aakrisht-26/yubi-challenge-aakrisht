# IVE: Illiquid Valuation Engine

Daily fair values for bonds that rarely trade, each with prediction intervals whose coverage is
measured on hold-out trades.

[![CI](https://github.com/aakrisht-26/yubi-challenge-aakrisht/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/aakrisht-26/yubi-challenge-aakrisht/actions/workflows/ci.yml?query=branch%3Amain)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](LICENSE)
![Tests: 687](https://img.shields.io/badge/tests-687-brightgreen)
![Coverage: 97%](https://img.shields.io/badge/coverage-97%25-brightgreen)
[![Pages](https://github.com/aakrisht-26/yubi-challenge-aakrisht/actions/workflows/pages.yml/badge.svg?branch=main)](https://aakrisht-26.github.io/yubi-challenge-aakrisht/)
[![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/aakrisht-26/yubi-challenge-aakrisht)

**[View the sample report](https://aakrisht-26.github.io/yubi-challenge-aakrisht/)**: the `report.html` of the
default demo, rebuilt in the Docker image and published to GitHub Pages on every push to main.

![Fan charts in report.html](docs/images/report-fan-charts.png)

IVE values fixed-rate bonds that trade rarely or not at all. For every live bond as of a date it
estimates a fair yield, spread, clean and dirty price and risk measures from sparse trade prints,
a daily risk-free curve and point-in-time issuer ratings. Each estimate comes with conformal
prediction intervals at 50, 80, 90, 95 and 99% (in spread, yield and clean price), a grade, the
calibration set it used and flags whenever the data cannot support a number. The intervals are
calibrated on hold-out predictions of bonds that did trade, so their coverage is measured, not
assumed. Real Indian OTC trade data is not freely available, so the repository includes a seeded
market simulator with ground truth for the demo, the backtest and the stress tests; the engine
never sees that ground truth.

## At a glance

| measure | result |
| --- | --- |
| 90% interval coverage, baseline hold-outs | 0.904 (day-bootstrap 95% [0.892, 0.914], 4981 hold-outs) |
| 90% coverage, illiquid bonds (last trade more than 60 business days before, or never traded) | 0.929 (day-bootstrap 95% [0.890, 0.963], 198 hold-outs) |
| hold-out MAE, baseline | 6.73 bp, against 10.54 bp (last spread) and 20.35 bp (rating x tenor matrix); lower than last spread in all 8 scenarios, DM p <= 3e-04 |
| QuantLib 1.44 parity | 3,400 generated bonds: schedules exact, clean price within 1e-9 per 100, yield within 1e-10 |
| `make run` (cold build plus demo) | 32.3 to 37.3 s on GitHub runners (limit 3 minutes) |
| unseen market variants | 13 variants, 3 new seeds each: 90% coverage 0.889 to 0.906 per variant |
| tests | 687, combined line coverage 97% in CI |

Coverage and MAE are hold-out figures on business days 70 to 259 of the simulated baseline market
(seed 20261206); the variants use seeds never seen in development. Every table is in
[docs/validation.md](docs/validation.md) and [docs/generalization.md](docs/generalization.md).
The design choices behind them are recorded in [docs/adr/](docs/adr/README.md).

## Contents

- [Quick start](#quick-start)
- [Run without building](#run-without-building)
- [Evaluating your own data](#evaluating-your-own-data)
- [Run as a service](#run-as-a-service)
- [Architecture](#architecture)
- [Repository layout](#repository-layout)
- [Headline results](#headline-results)
- [Regenerating the numbers](#regenerating-the-numbers)
- [Testing](#testing)
- [Reproducibility](#reproducibility)
- [Supply-chain checks](#supply-chain-checks)
- [Documentation and known limitations](#documentation-and-known-limitations)
- [Decision records](#decision-records)
- [License](#license)
- [Contributing](CONTRIBUTING.md): development setup, tests and the pull request checklist

## Quick start

    make run

`make run` builds the Docker image and runs `ivengine demo` in it. The default demo uses a
shorter market than the validation suite so that it stays well inside the time limit; every
stage runs:

1. **simulate**: a 180-business-day market (120 issuers, seed 20261206) with a rate shock on
   day 100, a credit jump on day 130 and rating actions, written as the four input files.
2. **validate**: the files are loaded through the data contract; bad rows are quarantined.
3. **backtest**: walk-forward over business days 60 to 179; every day each method predicts the
   bonds that traded without their own trades (hold-outs), hier against last_spread and matrix.
4. **stress**: the credit_stress scenario (one credit jump three times the baseline one), in a
   second process at the same time as stage 3.
5. **value**: every live bond on the last date, fan charts and one quote check, in a third
   process at the same time as stage 3; then the output files and the report.

`ivengine demo --full` runs the complete validation suite instead of stages 3 and 4: the
standard 260-business-day market (about 425 bonds, rate shock on day 130, credit jump on day
190), 8 scenarios, 5 seeds and the ablations, evaluated on business days 70 to 259. All results
below come from that suite.

Runtime on GitHub `ubuntu-24.04` runners, from a cold Docker state (images removed and the build
cache pruned, so the base images, the uv image and every wheel are downloaded): `make run` took
32.3 to 37.3 s and the demo itself 13.5 to 14.9 s
over 2 CI runs of commit 4a497db (runs 47579601340 and 47579605188; limit in the PDF: 3
minutes). These times assume a data-centre network. Most of a cold build is downloading, so on a
slow connection the download dominates: on a residential link of about 70 KB/s a local cold build
took 1361 s, of which 287 s pulling the uv image and 873 s downloading wheels. Pulling the two base
images beforehand removes most of that (the digests are the ones in the Dockerfile):

    docker pull python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64
    docker pull ghcr.io/astral-sh/uv:0.11.26@sha256:3d868e555f8f1dbc324afa005066cd11e1053fc4743b9808ca8025283e65efa5

Outputs stay inside the container unless you export them:

    make run-export        # writes everything to ./out on the host

Without make (POSIX shell):

    docker build -t yubi-ive:local .
    docker run --rm yubi-ive:local                       # the demo
    mkdir -p out
    docker run --rm --user "$(id -u):$(id -g)" -v "$(pwd)/out:/app/out" yubi-ive:local

Without make (Windows PowerShell; Docker Desktop maps file ownership, so no `--user`):

```powershell
docker build -t yubi-ive:local .
docker run --rm yubi-ive:local
New-Item -ItemType Directory -Force out | Out-Null
docker run --rm -v "${PWD}\out:/app/out" yubi-ive:local
```

Open `out/report.html` (one offline file). Without Docker: `uv sync --frozen` then
`uv run ivengine demo`. The image at the top of this page is the report's fan-chart section.

## Run without building

The release workflow publishes the image to the GitHub Container Registry as
`ghcr.io/aakrisht-26/yubi-ive`. Pull it by digest, which names exactly one image (a tag can be
moved, a digest cannot):

    docker pull ghcr.io/aakrisht-26/yubi-ive@sha256:c4ff3764b6281f9407a4d1151db11cca9a66c8d391c2c37e061cfcf4ce9bb871
    docker run --rm ghcr.io/aakrisht-26/yubi-ive@sha256:c4ff3764b6281f9407a4d1151db11cca9a66c8d391c2c37e061cfcf4ce9bb871
    mkdir -p out
    docker run --rm --user "$(id -u):$(id -g)" -v "$(pwd)/out:/app/out" ghcr.io/aakrisht-26/yubi-ive@sha256:c4ff3764b6281f9407a4d1151db11cca9a66c8d391c2c37e061cfcf4ce9bb871

Windows PowerShell:

```powershell
$IMAGE = "ghcr.io/aakrisht-26/yubi-ive@sha256:c4ff3764b6281f9407a4d1151db11cca9a66c8d391c2c37e061cfcf4ce9bb871"
docker pull $IMAGE
docker run --rm $IMAGE
New-Item -ItemType Directory -Force out | Out-Null
docker run --rm -v "${PWD}\out:/app/out" $IMAGE
docker run --rm -v "C:\path\to\data:/data:ro" -v "${PWD}\out:/app/out" $IMAGE value --data /data --asof 2025-06-30 --out /app/out
docker run --rm -p 8000:8000 -v "C:\path\to\data:/data:ro" $IMAGE serve --data /data --host 0.0.0.0
```

The first `docker run` is the demo of `make run` without the build; every other command in this
README works with the image reference in place of `yubi-ive:local`. This digest was built by the
release workflow (run [47580021663](https://github.com/aakrisht-26/yubi-challenge-aakrisht/actions/runs/47580021663)) from commit 3a7c271, whose `src/`, `pyproject.toml`, `uv.lock`
and `Dockerfile` are those of the submission; its labels record the source, revision, version
(1.2.0) and license (`docker inspect`). The image built from the `v1.2.0-submission` tag itself is
tagged `1.2.0`, and its digest is in the release notes.

## Evaluating your own data

Put `bonds.csv`, `rating_actions.csv`, `trades.csv` and `riskfree_quotes.csv` in a directory
(format: [docs/data-contract.md](docs/data-contract.md)) and mount it read-only:

    docker run --rm -v /path/to/data:/data:ro yubi-ive:local validate --data /data

    docker run --rm --user "$(id -u):$(id -g)" \
      -v /path/to/data:/data:ro -v "$(pwd)/out:/app/out" \
      yubi-ive:local value --data /data --asof 2025-06-30 --out /app/out

    docker run --rm -v /path/to/data:/data:ro yubi-ive:local \
      check-quote --data /data --asof 2025-06-30 --isin INE001A07011 --price 101.10

    docker run --rm -v /path/to/data:/data:ro yubi-ive:local \
      explain --data /data --asof 2025-06-30 --isin INE001A07011

The same commands in Windows PowerShell (replace `C:\path\to\data` with your directory):

```powershell
docker run --rm -v "C:\path\to\data:/data:ro" yubi-ive:local validate --data /data
New-Item -ItemType Directory -Force out | Out-Null
docker run --rm -v "C:\path\to\data:/data:ro" -v "${PWD}\out:/app/out" yubi-ive:local value --data /data --asof 2025-06-30 --out /app/out
docker run --rm -v "C:\path\to\data:/data:ro" yubi-ive:local check-quote --data /data --asof 2025-06-30 --isin INE001A07011 --price 101.10
docker run --rm -v "C:\path\to\data:/data:ro" yubi-ive:local explain --data /data --asof 2025-06-30 --isin INE001A07011
```

**No data at hand? Simulate a market, then value it.** The repository's only shipped sample,
`tests/fixtures/tiny_market`, has 3 bonds: too few for a calibrated interval, so every bond gets
grade D and `INSUFFICIENT_CALIBRATION`. A simulated market of about 400 bonds shows real intervals
and a quote check that can say "consistent" or "suspicious":

    docker run --rm -v "$(pwd)/out:/app/out" yubi-ive:local simulate --scenario baseline --seed 20261206 --out /app/out/sample
    docker run --rm -v "$(pwd)/out:/app/out" yubi-ive:local value --data /app/out/sample --asof 2025-12-30 --out /app/out/valued
    docker run --rm -v "$(pwd)/out:/app/out" yubi-ive:local check-quote --data /app/out/sample --asof 2025-12-30 --isin INEAA0007016 --price 95.07

```powershell
New-Item -ItemType Directory -Force out | Out-Null
docker run --rm -v "${PWD}\out:/app/out" yubi-ive:local simulate --scenario baseline --seed 20261206 --out /app/out/sample
docker run --rm -v "${PWD}\out:/app/out" yubi-ive:local value --data /app/out/sample --asof 2025-12-30 --out /app/out/valued
docker run --rm -v "${PWD}\out:/app/out" yubi-ive:local check-quote --data /app/out/sample --asof 2025-12-30 --isin INEAA0007016 --price 95.07
```

On Linux, add `--user "$(id -u):$(id -g)"` so the files in `./out` belong to you. The first
command writes the four input files (and the simulator's ground truth, which the engine never
reads) to `out/sample`; the second values the 375 live bonds on the last date and writes
`out/valued/report.html`; the third checks the bond's model price.

`value` uses only records dated on or before `--asof` and writes `valuations.csv`,
`valuations.json`, `data_quality.json`, `summary.json` and `report.html` (columns and keys in
[docs/outputs.md](docs/outputs.md)). A weekend date, a date before most of the history or a
dataset without trades is valued with flags instead of failing. Exit codes: 0 ok, 2 usage error,
3 the input failed validation (each problem listed with file, row, column and reason),
4 runtime error. `make evaluate DATA=/path/to/data ASOF=2025-06-30` does the same.

`explain` prints how one bond's number is built: the curve rate at its tenor, each surface
component, the level index, the issuer effect and its shrinkage weight, the bond residual with
its decay, every variance term of sigma_hat, the calibration set, the quantile and interval per
level, the grade and each flag in plain English. Any engine setting can be changed for one run
with `--set section.field=value` (repeatable, on `value`, `check-quote`, `explain`, `demo` and
`backtest`); `ivengine config show` lists every setting, and unknown or mistyped keys stop the
command with exit 2. The changed settings are recorded in `summary.json`.

## Run as a service

`ivengine serve --data DIR` serves the same engine over HTTP (FastAPI). The data directory is
loaded and validated once at startup and only read; every request values it as of its own date,
using only records dated on or before that date, through the same code as the CLI, so the
numbers are identical. Interactive OpenAPI documentation is at `/docs`.

| endpoint | what it returns |
| --- | --- |
| `GET /health` | status, version, bonds, clean trades, quarantined rows, first and last quote date |
| `GET /bonds` | the static data of every bond (bonds.csv) |
| `POST /value` | `{"asof": "2025-12-30", "isins": [...], "levels": [...]}` (`isins` and `levels` optional): one valuation per bond with the columns of valuations.csv, the per-level intervals in `intervals` |
| `GET /explain/{isin}?asof=2025-12-30` | the decomposition of `ivengine explain --json` |
| `POST /check-quote` | `{"asof": "2025-12-30", "isin": "...", "price": 95.07}`: the conformal p-value and verdict of `ivengine check-quote` |
| `GET /metrics` | request counts and latency histograms per endpoint in the Prometheus text format |

A malformed body or date, a level outside (0, 1) and a non-positive price give 422 with the
field and the reason; an ISIN that is not in bonds.csv gives 404; a bond that is not alive on the
date gives 422. Numbers the engine cannot support are `null` and the `flags` field says why.
Requests that run the engine are served one at a time, because its daily-fit caches are shared.
Field-by-field description: [docs/outputs.md](docs/outputs.md#rest-service).

Observability, with no extra dependency:

- **Request ID.** Every response, errors included, has an `X-Request-ID` header. A client's own
  ID is kept when it is 1 to 128 characters from `A-Z a-z 0-9 . _ : -`; otherwise the service
  generates one (UUID4 in hex). An unhandled error is a JSON 500 that carries the ID.
- **Access log.** One JSON line per request on stdout, in place of uvicorn's text access log:
  `{"ts": ..., "request_id": ..., "method": "POST", "path": "/value", "endpoint": "/value",
  "status": 200, "latency_ms": 41.2}`. `path` has no query string; `endpoint` is the route
  template (`/explain/{isin}`).
- **Metrics.** `GET /metrics` serves `ive_http_requests_total{method, endpoint, status}`,
  the histogram `ive_http_request_duration_seconds{method, endpoint}` (buckets 5 ms to 30 s) and
  `ive_build_info{version}`. Paths that match no route count as `endpoint="unmatched"`, so
  clients cannot create new series. Details: [docs/outputs.md](docs/outputs.md#observability).

In the container, with the data mounted read-only (Windows PowerShell):

```powershell
docker build -t yubi-ive:local .
docker run --rm -p 8000:8000 -v "C:\path\to\data:/data:ro" yubi-ive:local serve --data /data --host 0.0.0.0 --port 8000
Invoke-RestMethod http://localhost:8000/health
Invoke-RestMethod -Method Post -Uri http://localhost:8000/value -ContentType "application/json" -Body '{"asof": "2025-06-30", "isins": ["INE001A07011"]}'
Invoke-RestMethod -Method Post -Uri http://localhost:8000/check-quote -ContentType "application/json" -Body '{"asof": "2025-06-30", "isin": "INE001A07011", "price": 101.10}'
(Invoke-WebRequest http://localhost:8000/health -Headers @{"X-Request-ID" = "my-trace-1"}).Headers["X-Request-ID"]
(Invoke-WebRequest http://localhost:8000/metrics).Content
```

POSIX shell:

    docker run --rm -p 8000:8000 -v /path/to/data:/data:ro yubi-ive:local serve --data /data --host 0.0.0.0
    curl -s http://localhost:8000/health
    curl -s -X POST http://localhost:8000/value -H 'content-type: application/json' \
      -d '{"asof": "2025-06-30", "isins": ["INE001A07011"]}'
    curl -si http://localhost:8000/health -H 'X-Request-ID: my-trace-1' | grep -i x-request-id
    curl -s http://localhost:8000/metrics

Then open http://localhost:8000/docs. Without Docker: `uv run ivengine serve --data DIR`
(default host 127.0.0.1, port 8000). `--host 0.0.0.0` is needed inside a container so that the
published port reaches the server; outside a container keep the default, which accepts local
connections only.

## Architecture

Valuation pipeline (one call to `engine.value(asof, market)`):

```mermaid
flowchart TD
    A["Input CSVs: bonds, rating_actions, trades, riskfree_quotes"] --> B["Validation and quarantine (data/)"]
    B --> C["Risk-free curve per day: Nelson-Siegel or Svensson, Huber weights (curves/)"]
    B --> D["Spread observations: trade yield minus curve, effective annual basis"]
    C --> D
    D --> E["Outlier filter: intraday and cross-sectional"]
    E --> F["Rating-band level index: daily common move per band"]
    F --> G["Surface: rating, sector, seniority, tenor; weighted ridge plus PAV"]
    G --> H["Issuer effect: empirical Bayes shrinkage"]
    H --> I["Bond residual: AR(1) signal plus trade noise"]
    I --> J["Point estimate: spread, yield, clean and dirty price, duration, DV01"]
    J --> K["Calibration ladder, volatility filter, adaptive alpha (uncertainty/)"]
    K --> L["Nested intervals mapped to yield and clean price, grade, flags"]
    L --> M["valuations.csv / .json, summary.json, report.html (report/)"]
```

Demo execution flow (`ivengine demo`):

```mermaid
flowchart LR
    S["simulate baseline market"] --> V["validate"]
    V --> BT["backtest: hier, last_spread, matrix"]
    V --> ST["stress: credit_stress, second process"]
    BT --> JN["join"]
    ST --> JN
    JN --> VA["value last date"] --> FC["fan charts"] --> Q["check-quote"] --> R["report.html, summary.json"]
```

Module dependency rules, data flow and caching are in [docs/architecture.md](docs/architecture.md);
formulas in [docs/methodology.md](docs/methodology.md).

## Repository layout

    src/ivengine/
      bondmath/     day counts, schedules, cash flows, price/yield, accrued, duration, DV01 (NumPy only)
      curves/       daily risk-free curve fit (Nelson-Siegel, Svensson) and staleness lookup
      data/         input schema, loading, validation, quarantine, point-in-time MarketData
      models/       spread observations, surface, issuer shrinkage, residual dynamics, level index
      uncertainty/  conformal quantiles, calibration ladder, ACI, volatility filter, intervals
      engine.py     value(), holdout() and check_quote(): the public valuation API
      explain.py    the decomposition of one valuation (ivengine explain)
      service.py    the REST service (ivengine serve, FastAPI)
      overrides.py  --set parsing and validation against EngineConfig
      backtest/     walk-forward evaluation, metrics, statistical tests, scenarios, the
                    generalization study (reads ground truth)
      sim/          seeded synthetic market with ground truth (never imported by the engine side)
      report/       output files, inline-SVG charts, report.html, the demo pipeline
      bench/        latency and throughput benchmarks, environment record
      cli.py        validate, value, check-quote, explain, serve, demo, simulate, backtest,
                    generalize, config, bench
      config.py     every methodological setting, with documented defaults
    tests/          unit, invariants, edge, adversarial, parity, architecture
    tools/          render_docs.py: writes the numbers of the docs from the output files;
                    audit_summary.py: the supply-chain job summary; release_notes.py: the
                    release body from CHANGELOG.md
    docs/           methodology, validation, outputs, data contract, conventions, architecture,
                    generalization; docs/adr/ holds the decision records

## Headline results

From `uv run ivengine backtest --jobs 6` (seed 20261206, hold-outs on business days 70 to 259,
the default `hier` method) and `uv run ivengine bench`. All tables, tests and per-scenario
numbers: [docs/validation.md](docs/validation.md).

What the intervals guarantee. Within one staleness group, split conformal calibration with n
calibration scores gives 1 - alpha <= P(cover) <= 1 - alpha + 1/(n + 1) for the next traded
spread, under exchangeability of the scores (the upper bound also needs continuous scores). The
volatility filter and adaptive conformal inference (ACI) are deployed on top to handle drift.
ACI guarantees long-run average coverage under arbitrary distribution shift (Gibbs and Candes
2021, for unclipped alphas), not a bound for any single day. Calibration of the deployed
intervals is therefore shown empirically, below. Details: docs/methodology.md, section 13.

Coverage of the observed trade spread by the hold-out intervals (Wilson interval assumes
independent observations; the day-block bootstrap resamples whole days, so same-day correlated
misses are not counted as independent):

| level | baseline coverage | Wilson 95% | day-bootstrap 95% | calm coverage | day-bootstrap 95% |
| --- | --- | --- | --- | --- | --- |
| 50% | 0.505 | [0.491, 0.519] | [0.487, 0.523] | 0.504 | [0.489, 0.519] |
| 80% | 0.801 | [0.789, 0.812] | [0.786, 0.814] | 0.805 | [0.795, 0.815] |
| 90% | 0.904 | [0.895, 0.912] | [0.892, 0.914] | 0.905 | [0.896, 0.913] |
| 95% | 0.955 | [0.948, 0.960] | [0.947, 0.961] | 0.954 | [0.947, 0.961] |
| 99% | 0.991 | [0.988, 0.993] | [0.988, 0.994] | 0.991 | [0.988, 0.994] |

Hold-outs: 4981 (baseline), 4925 (calm). Over 5 seeds the 90% coverage is
0.905 (sd 0.002) in baseline and 0.905
(sd 0.003) in calm.

90% coverage by business days since the bond's previous trade (baseline):

| group | <=5 | 6-20 | 21-60 | >60 | never traded |
| --- | --- | --- | --- | --- | --- |
| coverage | 0.901 | 0.906 | 0.907 | 0.940 | 0.915 |
| day-bootstrap 95% | [0.889, 0.912] | [0.889, 0.923] | [0.877, 0.934] | [0.890, 0.981] | [0.852, 0.966] |
| hold-outs | 3252 | 1111 | 420 | 116 | 82 |

![Coverage by staleness group in report.html](docs/images/report-coverage-groups.png)

Accuracy on hold-outs (mean absolute error of the predicted spread against the traded spread,
basis points; difference with a day-block bootstrap interval and a Diebold-Mariano test with
Newey-West variance on daily MAE):

| scenario | hier | last_spread | hier minus last_spread [95%] | DM p | matrix | DM p |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | 6.73 | 10.54 | -3.81 [-6.12, -1.96] | 1e-04 | 20.35 | 1e-16 |
| calm | 6.46 | 7.91 | -1.45 [-1.87, -1.10] | 2e-14 | 16.13 | 5e-197 |
| credit_stress | 7.77 | 18.51 | -10.74 [-17.68, -5.10] | 3e-04 | 33.73 | 3e-04 |
| liquidity_drought | 8.64 | 10.56 | -1.92 [-3.17, -0.88] | 1e-04 | 15.86 | 4e-39 |

Benchmarks (laptop on mains power, 12th Gen Intel(R) Core(TM) i7-12650H, 16 logical cores,
15.7 GB RAM, Windows-11-10.0.26300-SP0, Python 3.12.13, NumPy 2.5.5, BLAS scipy-openblas 0.3.34.237.2; markets
simulated over 120 business days):

| measure | value |
| --- | --- |
| batch clean price, 100k bonds | 1,481,264 bonds/s |
| batch yield solve, 100k bonds | 185,385 bonds/s |
| batch vs scalar loop, 1k bonds (price / risk / yield) | 35x / 34x / 21x |
| `value()` cold, 390 live bonds (p50) | 2.47 s |
| `value()` warm, 390 / 1767 / 9259 live bonds (p50) | 9.3 / 38.2 / 209.5 ms |
| `value()` warm p95 / p99, 9259 live bonds | 363.4 / 453.7 ms |
| `holdout()` per day, 390 / 9259 live bonds (p50) | 17.5 / 229.6 ms |
| scaling exponent b (time ~ bonds^b): cold / warm / hold-out | 0.67 / 0.98 / 0.81 |

Generalization ([docs/generalization.md](docs/generalization.md)): the unchanged engine with its
default settings on 13 simulator variants never used in development (spread levels, trade
noise, trading intensity, unseen sector names with a riskier rating mix, 40 days of history, a
4,000-bond universe, inverted and 4% or 10% curves, semiannual and 30/360-heavy bonds, issuer
repricings with no rating action), 3 new seeds each:

- Pooled over its 3 seeds, every variant's 90% coverage lies between 0.889 and
  0.906; per seed (45 runs) it ranges from 0.876 to
  0.909. hier beat last_spread (DM p at most 0.005) and matrix in every
  variant except issuer_repricing, where last_spread had the lower hold-out MAE
  (8.75 against 9.35 bp, DM p 0.011).
- Issuer repricings with no rating action (9 moves of 120 to 250 bp and 9 of 60 to 100 bp
  over the three seeds; the corroboration rules were fixed before these seeds were run and not
  changed after): a repriced issuer's value moves only once its own prints confirm the move, and
  its first print came a median 10 business days after the event (at most 34). 40
  business days after a move of 120 bp or more, 5 of 9 issuers were within 20 bp of
  the true spread (median error 12.3 bp); for the smaller moves, 2 of 9 (median
  41.7 bp). Per-event table in docs/generalization.md.
- Three times noisier trades raise the hold-out MAE from 8.18 to 14.46 bp; the
  intervals widen from 34.1 to 62.0 bp and coverage stays at
  0.901.
- With only 40 business days of history the intervals degrade on the safe side: the bonds without
  a trade in the window are over-covered (0.970 [0.945, 0.990], against
  0.942 with full history on the same dates) and flagged GROUP_POOLED more often; no
  interval becomes narrower. Curve regime and coupon conventions change hold-out MAE by at most
  0.06 bp.

## Regenerating the numbers

Every number in this README, SUBMISSION.md, docs/validation.md and docs/generalization.md comes
from one set of output files. After

    uv run ivengine backtest --jobs 6 --out out/backtest
    uv run ivengine generalize --jobs 6 --out out/generalization
    uv run ivengine bench --out out/bench

`uv run python tools/render_docs.py` writes them into the docs (`--check` only reports which docs
are out of date; `--sources FILE` writes the file and row behind each key). README.md and
SUBMISSION.md are rendered from `tools/templates/*.tmpl`; `tools/doc_registry.py` defines every
key; in the two docs/ files only the marked generated blocks are rewritten, and Section 8 of
SUBMISSION.md is written by hand. CI wall-clock times
come from the docker-e2e job logs and are recorded in `tools/ci_runs.json`.

## Testing

    uv sync --frozen
    uv run pytest -q -m "not slow"     # fast set (CI job "tests")
    uv run pytest -q -m slow           # backtest, bench, demo, long properties (two CI jobs)
    uv run pytest tests/parity -q      # QuantLib 1.44 parity

687 tests: unit (512), invariants with Hypothesis (16), edge (77), adversarial (11), parity (47)
and architecture (24). CI combines coverage from the three test jobs and fails under 95%.

`.devcontainer/` defines a development container for VS Code Dev Containers and GitHub
Codespaces (badge at the top): the runtime image's digest-pinned Python 3.12 base, uv 0.11.26
from its digest-pinned image, git and make, the Python and Ruff extensions, and
`uv sync --frozen` as the post-create command. The CI job `devcontainer` builds it and runs that
command and the smoke tests in it.

The same quality gates can run before every commit: `.pre-commit-config.yaml` defines local hooks
only (`ruff check`, `ruff format --check` and `mypy src`, each through `uv run --frozen`), so no
hook code is downloaded from another repository. pre-commit itself is not a project dependency;
with it installed, `pre-commit install` enables the hooks and `pre-commit run --all-files` runs
them once.

Invariants proven by tests:

- Bond math matches QuantLib 1.44 on 3,400 generated bonds (2,400 random, 600 month-end, 400
  single-period stubs) for every day count and frequency: schedules exactly, clean price within
  1e-9 per 100, yield within 1e-10.
- Price is strictly decreasing and convex in yield; price-yield round trips recover price within
  1e-9 and yield within 1e-10; the batch path equals the scalar path within 1e-12.
- No lookahead: changing or adding any record dated after t leaves `value(t)`, `holdout(t)`, the
  calibration, the stress factor and the level index at t unchanged; a weekend trade is invisible
  on the Friday before.
- A hold-out bond never informs its own prediction, including its fold's level index and any
  outlier confirmation or repricing that rests on its own print.
- An isolated bad print stays out of every fit and moves other bonds by less than 0.5 bp; two bad
  prints of unrelated issuers do not confirm each other; an issuer repricing with no rating
  action is in the value from the day it is confirmed, never before (the independent review's
  +150 bp case: before the fix no later print of the issuer was inside its 90% interval).
- Call order does not matter: `value` and `holdout` give identical frames whichever dates were
  valued before.
- Determinism: the same inputs give identical outputs in any call order, and `--jobs 1` and `--jobs 4` give
  byte-identical backtest files.
- Ingestion is idempotent: duplicated or shuffled input rows give the same valuations.
- Intervals are nested across levels and map exactly from spread to yield to price, so coverage
  transfers without loss.
- No interval is invented: with too few calibration scores the bounds are NaN and flagged.
- Layering: the engine never imports the simulator, and only the simulator and the backtest
  read the ground-truth folder.
- Malformed input (Hypothesis fuzzing of the four files: dropped, duplicated and extra columns,
  garbage, NaN, inf, huge and negative values, unicode, BOM, CRLF, empty and header-only files,
  other date formats, very long strings, shuffled rows) either loads with quarantine records or
  raises a validation error naming file, row and column; the CLI exits 0 or 3, never 4, with no
  traceback or numeric warning, and no output value is NaN without a flag.

## Reproducibility

- Python dependencies pinned with `==` in `pyproject.toml` and locked in `uv.lock`
  (`uv sync --frozen` in CI and in the image).
- Docker base images (`python:3.12-slim-bookworm`, `ghcr.io/astral-sh/uv`) pinned by digest, and
  no floating Dockerfile frontend (the built-in BuildKit frontend runs the cache mounts);
  GitHub Actions pinned by commit SHA.
- No network access at run time; the demo generates its own data.
- Every random draw comes from an explicit seed (default 20261206) through
  `numpy.random.Generator` objects; no global random state. The backtest's `metrics.json` and
  CSV files are byte-identical across runs and across `--jobs`.

## Supply-chain checks

The CI job `supply-chain` runs on every push and pull request:

- `uv export --frozen` writes the locked runtime dependencies (what the image ships) and the full
  locked set (runtime plus development tools) as requirements files with hashes.
- pip-audit 2.10.1, pinned, checks both files against the PyPI vulnerability service, without
  installing or resolving anything (`--require-hashes --disable-pip`).
- `uv export --format cyclonedx1.5` writes a CycloneDX 1.5 SBOM of each set (the format is marked
  experimental in uv 0.11). The SBOMs and the audit reports are uploaded as the `supply-chain`
  artifact, and the findings are written to the job summary.

The job reports and never fails the build. An advisory published after a commit would otherwise
turn that unchanged commit red, and the remedy, raising a pin, changes `uv.lock` and has to pass
the normal gates and the validation runs like any other change rather than happen inside CI. The
pins stay exact for reproducibility; advisories are reviewed by hand from the job summary.

## Documentation and known limitations

- [docs/methodology.md](docs/methodology.md): every formula and setting.
- [docs/validation.md](docs/validation.md): acceptance checks, findings and every table.
- [docs/architecture.md](docs/architecture.md): module rules, data flow, caching.
- [docs/generalization.md](docs/generalization.md): the default engine on 12 unseen market
  variants.
- [docs/outputs.md](docs/outputs.md): commands, exit codes, output columns, report sections.
- [docs/data-contract.md](docs/data-contract.md): the four input files.
- [docs/conventions.md](docs/conventions.md): day counts, schedules, yield conventions.
- [docs/adr/](docs/adr/README.md): decision records for the main design choices.
- [SUBMISSION.md](SUBMISSION.md): the challenge write-up.
- [CHANGELOG.md](CHANGELOG.md): release history.
- [CONTRIBUTING.md](CONTRIBUTING.md): development setup, tests, rendering the docs, commit
  conventions and the pull request checklist.

Known limitations (measured; details in docs/methodology.md):

- A very large common jump is not fully absorbed on its own day: in credit_stress (one credit
  jump three times the baseline one) the hold-out MAE is 49.1 bp on the jump day against
  5.9 bp the day before, and the 90% coverage that day is 0.154.
- Never-traded intervals are conservative in calm markets: 90% coverage 0.891 to
  0.970 over 5 seeds, because the extended calibration window reaches the start of the
  data (accepted; censoring that warm-up period is future work).
- The rating-band level indices cost a small, statistically significant amount of hold-out
  accuracy in markets where every rating moves alike, in exchange for much smaller low-rating
  errors after a common jump (docs/validation.md, finding 4).
- Issuer repricings lag. A move is in the value only after the issuer's own prints confirm it,
  so a thinly traded issuer stays at its old level, flagged OUTLIER_PENDING, until it trades
  again. A move of 100 bp or less often stays under the stage (b) floor (75 bp of residual), so
  it is never an outlier and is absorbed only at the model's normal speed (60-day issuer
  half-life, noise-shrunk bond residual). On the unseen seeds these moves were still
  41.7 bp off (median; worst 118.4 bp) 40 business days later.
- Two bad prints in the same direction and of comparable size on one issuer, close together or
  on consecutive trading days of the issuer, confirm each other and enter the fit as a repricing
  (methodology 4, limits; measured in dirty_data, docs/validation.md).
- Illiquid intervals over-cover when trading is sparse or the history is short (generalization
  study: 0.924 at 0.3x trading intensity, 0.970 with 40 days of history).
- The data is synthetic; the engine has not been run on real Indian OTC prints. The
  generalization study varies the simulator's parameters, not its model.
- Settlement is T+0 and coupons are unadjusted for holidays.

## Decision records

[docs/adr/](docs/adr/README.md) holds one record per major design decision: its context, the
decision, the alternatives considered and why each was rejected, the consequences including known
limitations, and links to the evidence in docs/validation.md and docs/generalization.md. Release
history is in [CHANGELOG.md](CHANGELOG.md).

## License

MIT, see [LICENSE](LICENSE).
