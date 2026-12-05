# Outputs, commands and the evaluator path

## Running on your own data

Put the four contract files (docs/data-contract.md) in a directory and run, from the repository:

    make run                          # builds the image and runs the demo (simulated data)
    docker run --rm --user "$(id -u):$(id -g)" \
      -v /path/to/your/data:/data:ro -v "$(pwd)/out:/app/out" \
      yubi-ive:local value --data /data --asof 2025-06-30 --out /app/out

The input is mounted read-only; nothing is written to it. `--user` makes the container write the
output files as your user (the image's default user is uid 10001). Without Docker:

    uv run ivengine validate --data /path/to/your/data
    uv run ivengine value --data /path/to/your/data --asof 2025-06-30 --out out
    uv run ivengine check-quote --data /path/to/your/data --asof 2025-06-30 \
      --isin INE001A07011 --price 101.10

`value` uses only records dated on or before `--asof`. A non-business date, a date before most of
the history, or a dataset with no trades at all is valued anyway: the numbers that cannot be
supported are empty (NaN) and the `flags` column says why.

## Commands and exit codes

| command | what it does |
| --- | --- |
| `validate --data DIR [--out DIR]` | loads the four files, prints the data quality report; writes data_quality.json with `--out` |
| `value --data DIR --asof DATE [--method hier] [--levels 0.5,0.9] --out DIR` | values every live bond; writes the files below |
| `check-quote --data DIR --asof DATE --isin X --price P` | conformal p-value, verdict and the bond's 90% clean-price range |
| `explain --data DIR --asof DATE --isin X [--json]` | the full decomposition of one bond's hier valuation (below) |
| `demo [--full] [--out DIR] [--jobs N]` | the end-to-end demo on simulated data (stages below) |
| `config show [--json]` | every engine setting with its value; settings changed by `--set` are marked with their default |
| `generalize [--jobs N] [--variants a,b]` | the generalization study of docs/generalization.md |
| `simulate`, `backtest`, `bench` | the simulator, the full walk-forward validation and the benchmarks |

**Configuration overrides.** `value`, `check-quote`, `explain`, `demo`, `backtest` and `config`
accept `--set section.field=value`, repeatable, for any field of `EngineConfig` (the keys are
the paths `ivengine config show` prints), for example
`--set uncertainty.aci_gamma=0.01 --set surface.lookback_days=40`. Each value is parsed with the
field's type (bool `true`/`false`, integer, finite number, text, comma-separated tuple, `none`
for an optional field) and checked against the value rules (positive windows, levels in (0, 1),
increasing edges and similar). An unknown key, a section name, an unparseable value or a value
that breaks a rule stops the command with exit 2 and names the key; unknown keys get the closest
valid ones as suggestions. The settings that differ from the defaults are written to
summary.json as `config_overrides` (and to the backtest's metrics.json when any are set).

**explain.** For one bond and date it prints, in this order: the curve quote date, model and the
risk-free rate at the bond's tenor; the surface components (rating effect with its status and
window weight, sector, seniority and tenor term with d0 and d1); the rating-band and global level
index; the issuer effect with its shrinkage weight W / (W + kappa); the bond residual as
rho^lag x s x e_last with each factor; the point spread (checked to equal the sum of its
components), yield and prices; every variance term of sigma_hat; the stress factor, the
calibration set and its n; per level the adaptive alpha, the rung of the calibration ladder, the
quantile, the half-width and the clean-price interval; the grade; and every flag with its meaning.
`--json` prints the same content as JSON.

Exit codes: 0 success; 2 usage error (bad argument, unknown ISIN, a bond not alive on the date);
3 the input failed structural validation (every problem is listed with file, row, column and
reason); 4 runtime error (set `IVE_DEBUG=1` for a traceback). Errors print one line, then
details. `--levels` accepts decimals or percentages; 0.9 is always added because the grade uses
the 90% interval.

## Demo stages

Default (`ivengine demo`, about 30 s on a laptop). It uses a shorter market than the validation
suite: 180 business days instead of 260, the rate shock on day 100 and the credit stress on day
130 (instead of 130 and 190), evaluated from day 60. Every stage runs:

1. **simulate** the baseline market (seed 20261206) into `out/data`.
2. **validate** it through the data contract.
3. **backtest**: walk-forward over business days 60 to 179, hier against last_spread and matrix,
   every Step 5 metric, tables in `out/backtest/`.
4. **stress**: the credit_stress scenario (one 3x credit jump), hier with the level index and the
   volatility filter, tables in `out/backtest/credit_stress/`. It runs in a second process at the
   same time as stage 3.
5. **value** every live bond on the last date, **fan charts** and one **check-quote** example (a
   quote 1 point above the model price of the most stale traded bond with at least 3 years to
   maturity), computed in a third process at the same time as stage 3; then the output files
   and the **report**. Stages that ran in parallel are marked "(parallel)" in the timings and
   are left out of the sequential total.

`ivengine demo --full` simulates the standard 260-day market (rate shock on day 130, credit
stress on day 190) and replaces stages 3 and 4 with the complete validation suite of
docs/validation.md: 8 scenarios, 5 seeds, ablations, comparison runs, business days 70 to 259
(about 5 minutes with `--jobs 6`). Stage 5 is the same.

## Files

| file | content |
| --- | --- |
| `valuations.csv` | one row per live bond, columns below |
| `valuations.json` | the same rows as `valuations`, plus `asof`, `method`, `levels`, `columns`, `meta` (data and config sha256) and `diagnostics` (curve, issuer shrinkage, residual dynamics, level index, stress factor) |
| `data_quality.json` | structural errors (empty when the run succeeded), quarantined rows with file, row, key and reason, exact duplicates removed per file |
| `summary.json` | headline counts, timings per stage, environment, `config_sha256`, `data_sha256`, `config_overrides`; the demo adds the backtest headline, accuracy against the baselines, coverage per level and the quote check |
| `report.html` | one self-contained offline page (no external resources), sections below |
| `backtest/*.csv` | demo only: the backtest tables of docs/validation.md for the demo run |
| `data/` | demo only: the simulated input files and the simulator's fair values |

All files are written atomically (temporary file, then rename).

## valuations.csv columns

Units: rates, yields and spreads are decimals per annum (`spread_bp` is in basis points); prices
are per 100 of face.

| column | meaning |
| --- | --- |
| `asof` | valuation date |
| `method` | `hier` (default), `matrix`, `last_spread` or `last_price` |
| `isin`, `issuer_id`, `sector` | from bonds.csv |
| `rating`, `rating_ordinal` | point-in-time issuer rating as of `asof` (ordinal 1 = AAA) |
| `tenor_years` | remaining maturity, ACT/365 |
| `staleness_bd` | business days since the bond's last clean trade; empty if it never traded |
| `last_obs_date` | date of that trade |
| `curve_eay` | risk-free effective annual yield at the bond's tenor |
| `spread`, `spread_bp` | credit spread over the curve, effective annual basis |
| `yield` | yield to maturity on the bond's own compounding frequency |
| `yield_eay` | the same yield as an effective annual rate (`curve_eay + spread`) |
| `clean_price`, `dirty_price`, `accrued` | per 100 face, T+0 settlement |
| `modified_duration`, `dv01` | analytic risk at `yield`; dv01 per 100 face per 1 bp |
| `surface`, `issuer_effect`, `residual_effect` | the three spread components of the hier model (they sum to `spread` for hier) |
| `sigma_hat` | predictive standard deviation of the next trade spread, the conformal score scale |
| `stress_factor` | market stress factor m_t multiplying every interval half-width |
| `calib_group` | staleness group of the bond's calibration set (`<=5`, `6-20`, `21-60`, `>60`, `never`) |
| `calib_source` | the set actually used: the group, `pooled`, `mixed` across levels, or `none` |
| `calib_n` | number of calibration scores in that set |
| `spread_lo_<L>`, `spread_hi_<L>` | conformal interval for the spread at level L (50, 80, 90, 95, 99 by default) |
| `yield_lo_<L>`, `yield_hi_<L>` | the same interval mapped to yield |
| `price_lo_<L>`, `price_hi_<L>` | the same interval mapped to clean price (`price_lo` from the high yield) |
| `alpha_eff_<L>` | the adaptive miss level used for level L (nominal 1 - L) |
| `yield_half_width_bp` | half-width of the 90% yield interval, bp |
| `grade` | A, B, C, D by the 90% yield half-width (10, 25, 50 bp); D without a finite interval |
| `flags` | `|`-separated reasons, below |

Interval columns are empty when there are too few calibration scores for a finite quantile
(flag `INSUFFICIENT_CALIBRATION`); a finite bound is never invented.

**Flags.** `NO_CURVE` (no risk-free quotes within 5 business days), `CURVE_STALE` (quotes older
than the as-of date), `NO_RATING`, `RATING_EXTRAPOLATED`, `UNSEEN_SECTOR`, `NEVER_TRADED`,
`STALE` (more than 20 business days since the last trade), `SPARSE_BUCKET`, `DEFAULTED`,
`NO_MARKET_DATA` (no usable trades in the window: no valuation), `RHO_DEFAULT`,
`FALLBACK_MATRIX`, `OUTLIER_PENDING` (an unconfirmed outlier print of the issuer can still be
confirmed), `REPRICING_ABSORBED` (an issuer repricing was confirmed in the last 5 business days),
`GROUP_POOLED`, `INSUFFICIENT_CALIBRATION`, `ALPHA_CLIPPED`, `INTERVAL_BOUND_INVALID` (a bound
implies an effective annual yield of -100% or less; its yield and price are empty). The
diagnostics count rejected or pending outliers (`outliers_stage_b`) and confirmed ones
(`outliers_confirmed`).

## JSON keys

`valuations.json`: `asof`, `method`, `levels`, `columns`, `meta` (`data_dir`, `data_sha256`,
`config_sha256`, `method`), `diagnostics`, `valuations` (list of rows with the columns above).

`data_quality.json`: `structural_errors`, `structural_error_count`, `quarantined_count`,
`quarantined_by_reason`, `quarantined`, `duplicates_removed`.

`summary.json`: `asof`, `method`, `levels`, `data_dir`, `data_sha256` (per file and `all`),
`config_sha256`, `ivengine_version`, `valuation` (`bonds_live`, `bonds_valued`,
`bonds_with_interval_90`, `grades`, `flags`, `yield_half_width_90_bp_median`,
`yield_half_width_90_bp_mean`), `data_quality`, `environment`, `timings_seconds`. The demo adds
`demo`, `backtest_headline`, `backtest_accuracy` (`holdout_mae_bp`, `holdout_n`,
`hier_minus_baseline`, `coverage`), `stress_headline` and `quote_check`.

The structure is also defined in `src/ivengine/report/schema.py`; a test checks every output
against it.

## report.html sections

1. Run summary: data, as-of, stages and timings, environment, data and config hashes.
2. Valuations: every live bond, sortable by any column, with a text filter and a grade filter.
3. Fan charts: the three most stale bonds whose last trade falls inside a 120-day window; point
   estimate with 50% and 90% clean-price bands, trade prints and, for simulated data, the fair
   value.
4. Calibration curve: nominal against empirical hold-out coverage, and the same as a deviation
   in percentage points, with day-block bootstrap 95% intervals (demo only).
5. Coverage by staleness group, with day-block bootstrap intervals (demo only).
6. Hold-out error by staleness group, hier against the baselines (demo only).
7. Rolling 90% coverage around the simulator's rate shock and credit jumps (demo only).
8. Data quality summary.
9. The quote check example (demo only).

Sections 4 to 7 and 9 need a backtest or the simulator's fair values and are left out of a
`value` report on real data.
