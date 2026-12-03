# Data contract

IVE reads a directory containing exactly four CSV files: UTF-8 (a leading byte-order mark is
accepted), a header row, ISO dates (`YYYY-MM-DD`). The loader opens only these four files and
reads nothing else in the directory. A hand-written example lives in `tests/fixtures/tiny_market/`.

```python
from ivengine.data import load_market_data

market, report = load_market_data("tests/fixtures/tiny_market")
view = market.as_of("2025-02-14")  # only records dated on or before 2025-02-14
view.rating_at("ISS002", "2025-02-14")  # 'A+'
print(report.summary())  # quarantined rows and removed duplicates
```

Units: rates and yields are decimals per annum (`0.0745`), prices are per 100 of face, issue sizes
are INR crore, notionals and face values are INR face amounts.

## bonds.csv

One row per bond.

| Column | Type | Rule |
| --- | --- | --- |
| `isin` | text | non-empty, unique |
| `issuer_id` | text | non-empty |
| `sector` | text | non-empty, free-text category |
| `seniority` | enum | `senior_secured`, `senior_unsecured`, `subordinated` |
| `coupon_rate` | number | decimal, 0 <= r < 1 (0 for a zero-coupon bond) |
| `coupon_freq` | integer | 1, 2, 4 or 12 |
| `day_count` | enum | `ACT/365F`, `ACT/360`, `30/360`, `30E/360`, `ACT/ACT-ICMA` (case-insensitive) |
| `issue_date` | date | |
| `maturity_date` | date | after `issue_date` |
| `face_value` | number | > 0 |
| `issue_size` | number | > 0, INR crore |
| `eom` | bool, optional | `true`/`false`/`1`/`0`; default `true` if the column or cell is empty |

```
isin,issuer_id,sector,seniority,coupon_rate,coupon_freq,day_count,issue_date,maturity_date,face_value,issue_size,eom
INE001A07011,ISS001,PSU,senior_unsecured,0.0745,1,ACT/365F,2022-03-15,2032-03-15,100000,1500,true
INE002B08033,ISS002,NBFC,subordinated,0.0975,12,30/360,2024-01-31,2034-01-31,100000,75,false
```

## rating_actions.csv

Point-in-time issuer ratings.

| Column | Type | Rule |
| --- | --- | --- |
| `issuer_id` | text | non-empty |
| `effective_date` | date | |
| `rating` | enum | the scale below (case-insensitive) |

Scale, best to worst, with ordinal 1 to 18 (higher is riskier):
AAA, AA+, AA, AA-, A+, A, A-, BBB+, BBB, BBB-, BB+, BB, BB-, B+, B, B-, C, D.

```
issuer_id,effective_date,rating
ISS002,2021-05-10,AA-
ISS002,2025-02-14,A+
```

`rating_at(issuer, t)` returns the rating of the latest action with `effective_date <= t`. An
issuer with no action on or before t has no rating at t (`None`); none is ever invented. Later
steps flag such valuations.

## trades.csv

Executed trades. Columns other than these five (for example a reported yield) are ignored.

| Column | Type | Rule |
| --- | --- | --- |
| `trade_id` | text | non-empty, unique per trade |
| `trade_date` | date | |
| `isin` | text | non-empty |
| `clean_price` | number | per 100 of face; must be > 0, else quarantined |
| `notional` | number | face amount; must be > 0, else quarantined |

```
trade_id,trade_date,isin,clean_price,notional,reported_yield
T0001,2025-01-06,INE001A07011,101.2500,50000000,0.0726
T0002,2025-01-06,INE002B07022,99.8000,10000000,0.0896
```

## riskfree_quotes.csv

Government bond yields by tenor.

| Column | Type | Rule |
| --- | --- | --- |
| `quote_date` | date | |
| `tenor_years` | number | > 0 |
| `yield` | number | decimal, > -compounding_freq |
| `compounding_freq` | integer, optional | 1, 2, 4 or 12; default 2 |

```
quote_date,tenor_years,yield,compounding_freq
2025-01-06,0.25,0.0655,2
2025-01-06,10,0.0694,2
```

## Validation policy

Row numbers in every message are CSV line numbers: the header is row 1, so the first data row is
row 2. Cells are stripped of surrounding whitespace before validation.

| Problem | Handling |
| --- | --- |
| Missing file, missing required column | structural error |
| Unparseable date or number, non-finite number, empty required value | structural error |
| Unknown enumeration value (seniority, coupon_freq, day_count, eom, rating, compounding_freq) | structural error |
| Duplicate `isin`; `maturity_date <= issue_date`; out-of-range coupon, face value, issue size or tenor | structural error |
| Same `trade_id` with different content; conflicting rating actions or quotes for one key | structural error |
| Exact duplicate trade, rating action or quote | removed and counted in the report |
| Trade with unknown `isin` | quarantined |
| Trade dated before `issue_date`, or on or after `maturity_date` | quarantined |
| Trade with `clean_price <= 0` or `notional <= 0` | quarantined |

Structural errors are collected across all four files and raised together as one
`DataValidationError`. Its message prints the first 20 problems as `file, row R, column C:
reason`; `DataValidationError.issues` holds the full list. Quarantined trades are dropped and
recorded in `DataQualityReport.quarantined` with file, row, trade id and reason; the rest of the
data is still used. Removing exact duplicates makes loading idempotent: loading the same files
twice, appending copies of any rows, or reordering rows gives an identical `MarketData`.

## MarketData

`MarketData` is immutable: its accessors (`bonds`, `rating_actions`, `trades`, `riskfree_quotes`)
return copies, and `as_of(t)` returns a new container holding only records dated on or before t:
bonds with `issue_date <= t`, rating actions with `effective_date <= t`, trades with
`trade_date <= t` and quotes with `quote_date <= t`. A view never moves forward past its own
as-of date. `bond(isin)` returns the terms as a `bondmath.FixedRateBond`.

## Simulator output

`ivengine simulate --out <dir> --seed <int> --scenario <name>` writes the four contract files
above, plus files the engine never reads:

| Path | Content |
| --- | --- |
| `truth/fair_values.csv` | per business day and live bond: fair yield (bond compounding), fair spread (effective-annual basis), fair clean price, accrued, rating |
| `truth/curve_params.csv` | per business day: Nelson-Siegel level, slope, curvature, decay, rate shock applied |
| `truth/events.csv` | rating downgrades and upgrades, the rate shock, the credit-stress episode, fat-finger prints and duplicate records |
| `manifest.json` | generator version, seed, scenario, full configuration and the sha256 of every file |

Only `ivengine.sim` (which writes it) and `ivengine.backtest` (which will read it) may refer to the
`truth/` folder; an architecture test enforces this. Default output goes under `data/generated/`,
which is not committed. Rates are written with 15 decimals, prices with 10, amounts with 2, so
output is byte-identical for the same seed and scenario on the same platform.
