# IVE: Illiquid Valuation Engine

IVE values fixed-rate bonds that trade rarely or not at all. For every live bond as of a date it
estimates a fair yield, spread, clean and dirty price and risk measures from sparse trade prints,
a daily risk-free curve and point-in-time issuer ratings. Each estimate comes with conformal
prediction intervals at 50, 80, 90, 95 and 99% (in spread, yield and clean price), a grade, the
calibration set it used and flags whenever the data cannot support a number. The intervals are
calibrated on hold-out predictions of bonds that did trade, so their coverage is measured, not
assumed. Real Indian OTC trade data is not freely available, so the repository includes a seeded
market simulator with ground truth for the demo, the backtest and the stress tests; the engine
never sees that ground truth.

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
190), 7 scenarios, 5 seeds and the ablations, evaluated on business days 70 to 259. All results
below come from that suite.

Runtime on GitHub `ubuntu-24.04` runners, cold build included: `make run` took 44.3
to 61.6 s and the demo itself 16.8 to 36.3 s over six CI runs of
this demo (runs 47504294819, 47504298048, 47504964807, 47504967749, 47505445021 and
47505446779; limit in the PDF: 3 minutes).
Outputs stay inside the container unless you export
them:

    make run-export        # writes everything to ./out on the host

Without make:

    docker build -t yubi-ive:local .
    docker run --rm yubi-ive:local                       # the demo
    mkdir -p out
    docker run --rm --user "$(id -u):$(id -g)" -v "$(pwd)/out:/app/out" yubi-ive:local

Open `out/report.html` (one offline file). Without Docker: `uv sync --frozen` then
`uv run ivengine demo`.

![Fan charts in report.html](docs/images/report-fan-charts.png)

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
      overrides.py  --set parsing and validation against EngineConfig
      backtest/     walk-forward evaluation, metrics, statistical tests, scenarios, the
                    generalization study (reads ground truth)
      sim/          seeded synthetic market with ground truth (never imported by the engine side)
      report/       output files, inline-SVG charts, report.html, the demo pipeline
      bench/        latency and throughput benchmarks, environment record
      cli.py        validate, value, check-quote, explain, demo, simulate, backtest, generalize,
                    config, bench
      config.py     every methodological setting, with documented defaults
    tests/          unit, invariants, edge, adversarial, parity, architecture
    docs/           methodology, validation, outputs, data contract, conventions, architecture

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
| 50% | 0.502 | [0.489, 0.516] | [0.484, 0.521] | 0.500 | [0.486, 0.516] |
| 80% | 0.799 | [0.788, 0.810] | [0.785, 0.813] | 0.804 | [0.794, 0.814] |
| 90% | 0.900 | [0.891, 0.908] | [0.888, 0.910] | 0.902 | [0.894, 0.910] |
| 95% | 0.952 | [0.946, 0.958] | [0.944, 0.960] | 0.953 | [0.947, 0.959] |
| 99% | 0.991 | [0.988, 0.993] | [0.988, 0.993] | 0.991 | [0.987, 0.994] |

Hold-outs: 4982 (baseline), 4925 (calm). Over 5 seeds the 90% coverage is
0.904 (sd 0.004) in baseline and 0.904
(sd 0.003) in calm.

90% coverage by business days since the bond's previous trade (baseline):

| group | <=5 | 6-20 | 21-60 | >60 | never traded |
| --- | --- | --- | --- | --- | --- |
| coverage | 0.897 | 0.901 | 0.905 | 0.932 | 0.915 |
| day-bootstrap 95% | [0.885, 0.908] | [0.881, 0.919] | [0.874, 0.932] | [0.882, 0.973] | [0.852, 0.966] |
| hold-outs | 3252 | 1111 | 420 | 117 | 82 |

![Coverage by staleness group in report.html](docs/images/report-coverage-groups.png)

Accuracy on hold-outs (mean absolute error of the predicted spread against the traded spread,
basis points; difference with a day-block bootstrap interval and a Diebold-Mariano test with
Newey-West variance on daily MAE):

| scenario | hier | last_spread | hier minus last_spread [95%] | DM p | matrix | DM p |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | 6.76 | 10.54 | -3.77 [-6.09, -1.91] | 2e-04 | 20.45 | 9e-17 |
| calm | 6.46 | 7.83 | -1.37 [-1.68, -1.09] | 1e-19 | 16.13 | 1e-192 |
| credit_stress | 7.57 | 18.39 | -10.82 [-17.75, -5.20] | 3e-04 | 33.62 | 3e-04 |
| liquidity_drought | 8.70 | 10.22 | -1.52 [-2.31, -0.77] | 2e-05 | 15.53 | 2e-43 |

Benchmarks (laptop on mains power, 12th Gen Intel(R) Core(TM) i7-12650H, 16 logical cores,
15.7 GB RAM, Windows-11-10.0.26300-SP0, Python 3.12.13, NumPy 2.5.5, BLAS scipy-openblas 0.3.34.237.2; markets
simulated over 120 business days):

| measure | value |
| --- | --- |
| batch clean price, 100k bonds | 1,126,061 bonds/s |
| batch yield solve, 100k bonds | 157,597 bonds/s |
| batch vs scalar loop, 1k bonds (price / risk / yield) | 33x / 41x / 12x |
| `value()` cold, 390 live bonds (p50) | 3.66 s |
| `value()` warm, 390 / 1767 / 9259 live bonds (p50) | 15.0 / 44.7 / 225.9 ms |
| `value()` warm p95 / p99, 9259 live bonds | 369.6 / 453.8 ms |
| `holdout()` per day, 390 / 9259 live bonds (p50) | 32.3 / 237.7 ms |
| scaling exponent b (time ~ bonds^b): cold / warm / hold-out | 0.57 / 0.86 / 0.64 |

Generalization ([docs/generalization.md](docs/generalization.md)): the unchanged engine with its
default settings on 12 simulator variants never used in development (spread levels, trade
noise, trading intensity, unseen sector names with a riskier rating mix, 40 days of history, a
4,000-bond universe, inverted and 4% or 10% curves, semiannual and 30/360-heavy bonds), 3 new
seeds each:

- 90% coverage stayed between 0.892 and 0.905 in every run, and hier beat
  last_spread (DM p at most 0.004) and matrix in every run.
- Three times noisier trades raise the hold-out MAE from 7.93 to 14.18 bp; the
  intervals widen from 33.3 to 60.6 bp and coverage stays at
  0.900.
- With only 40 business days of history the intervals degrade on the safe side: the bonds without
  a trade in the window are over-covered (0.990 [0.968, 1.000], against
  0.926 with full history on the same dates) and flagged GROUP_POOLED more often; no
  interval becomes narrower. Curve regime and coupon conventions change hold-out MAE by at most
  0.05 bp.

## Testing

    uv sync --frozen
    uv run pytest -q -m "not slow"     # fast set (CI job "tests")
    uv run pytest -q -m slow           # backtest, bench, demo, long properties (two CI jobs)
    uv run pytest tests/parity -q      # QuantLib 1.44 parity

590 tests: unit (432), invariants with Hypothesis (14), edge (74), adversarial (11), parity (47)
and architecture (12). CI combines coverage from the three test jobs and fails under 95%.

Invariants proven by tests:

- Bond math matches QuantLib 1.44 on 3,400 generated bonds (2,400 random, 600 month-end, 400
  single-period stubs) for every day count and frequency: schedules exactly, clean price within
  1e-9 per 100, yield within 1e-10.
- Price is strictly decreasing and convex in yield; price-yield round trips recover price within
  1e-9 and yield within 1e-10; the batch path equals the scalar path within 1e-12.
- No lookahead: changing or adding any record dated after t leaves `value(t)`, `holdout(t)`, the
  calibration, the stress factor and the level index at t unchanged; a weekend trade is invisible
  on the Friday before.
- A hold-out bond never informs its own prediction, including its fold's level index.
- Determinism: the same inputs give identical outputs, and `--jobs 1` and `--jobs 4` give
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
- Docker base images (`python:3.12-slim-bookworm`, `ghcr.io/astral-sh/uv`) pinned by digest;
  GitHub Actions pinned by commit SHA.
- No network access at run time; the demo generates its own data.
- Every random draw comes from an explicit seed (default 20261206) through
  `numpy.random.Generator` objects; no global random state. The backtest's `metrics.json` and
  CSV files are byte-identical across runs and across `--jobs`.

## Documentation and known limitations

- [docs/methodology.md](docs/methodology.md): every formula and setting.
- [docs/validation.md](docs/validation.md): acceptance checks, findings and every table.
- [docs/architecture.md](docs/architecture.md): module rules, data flow, caching.
- [docs/generalization.md](docs/generalization.md): the default engine on 12 unseen market
  variants.
- [docs/outputs.md](docs/outputs.md): commands, exit codes, output columns, report sections.
- [docs/data-contract.md](docs/data-contract.md): the four input files.
- [docs/conventions.md](docs/conventions.md): day counts, schedules, yield conventions.
- [SUBMISSION.md](SUBMISSION.md): the challenge write-up.

Known limitations (measured; details in docs/methodology.md):

- A very large common jump is not fully absorbed on its own day: in credit_stress (one credit
  jump three times the baseline one) the hold-out MAE is 49.1 bp on the jump day against
  5.8 bp the day before, and the 90% coverage that day is 0.154.
- Never-traded intervals are conservative in calm markets: 90% coverage 0.892 to
  0.970 over 5 seeds, because the extended calibration window reaches the start of the
  data (accepted; censoring that warm-up period is future work).
- The rating-band level indices cost a small, statistically significant amount of hold-out
  accuracy in markets where every rating moves alike, in exchange for much smaller low-rating
  errors after a common jump (docs/validation.md, finding 4).
- Illiquid intervals over-cover when trading is sparse or the history is short (generalization
  study: 0.932 at 0.3x trading intensity, 0.990 with 40 days of history).
- The data is synthetic; the engine has not been run on real Indian OTC prints. The
  generalization study varies the simulator's parameters, not its model.
- Settlement is T+0 and coupons are unadjusted for holidays.
