# Generalization study

Does the engine, unchanged and with its default configuration, work on markets it was never
developed on? Every variant below starts from the baseline simulator preset and changes one aspect
of the market, except `issuer_repricing`, which is the issuer_repricing scenario preset (calm plus
six issuer moves with no rating action). None of these seeds (31001, 31002, 31003) were used during
development, and nothing in `EngineConfig` was changed for or after these runs. The first twelve
variants were added in Step 07b. `issuer_repricing` was added in Step 07c, after the stage (b)
corroboration rules had been developed on the same scenario with seed 20261206 and on the
independent review's case; it was run once on these seeds after the rules were fixed, and no rule
was changed afterwards.

Reproduce with `uv run ivengine generalize --jobs 6` (about 15 minutes on the laptop of
docs/validation.md); the tables below are rendered from `out/generalization/*.csv`.

**Method.** Per variant and seed: simulate, walk forward from business day 70 with hold-outs for
hier, last_spread and matrix and the daily valuation of every live bond with hier, exactly as in the
main backtest. The three seeds are then pooled (ISINs prefixed with the seed) and evaluated with the
backtest's metrics: MAE against the traded spread of hold-outs, Diebold-Mariano on daily MAE, and
coverage with a day-block bootstrap interval (2000 draws). The short-history variant values each
as-of date (business days 60, 63, ..., 117 of a 120-day market) on a copy of the market cut to the
last 40 business days of trades and risk-free quotes (bonds and point-in-time ratings are kept); its
control uses the same markets and dates with the full history. Ground truth is read only to score
the fair-value columns.

## Variants and what they changed

Measured on the generated input (mean over the seeds): bonds, trades, mean risk-free yield at the
shortest and longest quoted tenor, mean initial rating ordinal (1 = AAA), and the shares of
semiannual and 30/360-family bonds.

<!-- BEGIN GENERATED: variants -->
| variant | prompt item | change | bonds | trades | rf short / long | rating ordinal | semiannual / 30/360 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `reference` | - | baseline preset, unchanged | 417 | 6895 | 0.0678 / 0.0748 | 3.62 | 0.30 / 0.17 |
| `spread_x2` | a | spread levels x2 (rating base, tenor term and seniority add-ons) | 417 | 6895 | 0.0678 / 0.0748 | 3.62 | 0.30 / 0.17 |
| `spread_x0.5` | a | spread levels x0.5 | 417 | 6895 | 0.0678 / 0.0748 | 3.62 | 0.30 / 0.17 |
| `noise_x3` | b | trade yield noise x3 (and its cap) | 417 | 6895 | 0.0678 / 0.0748 | 3.62 | 0.30 / 0.17 |
| `intensity_x0.3` | c | trading intensity x0.3 | 417 | 2035 | 0.0678 / 0.0748 | 3.62 | 0.30 / 0.17 |
| `intensity_x3` | c | trading intensity x3 | 417 | 20606 | 0.0678 / 0.0748 | 3.62 | 0.30 / 0.17 |
| `unseen_sectors_low_ratings` | d | 8 sector names never seen before; initial ratings shifted to A and BBB | 417 | 5611 | 0.0678 / 0.0748 | 6.16 | 0.30 / 0.17 |
| `short_history` | e | only 40 business days of trades and quotes before each as-of date | 417 | 3466 | 0.0663 / 0.0732 | 3.62 | 0.30 / 0.17 |
| `short_history_control` | e | the same markets and as-of dates as short_history, with the full history | 417 | 3466 | 0.0663 / 0.0732 | 3.62 | 0.30 / 0.17 |
| `universe_4000` | f | 1130 issuers, about 4,000 bonds | 4027 | 71659 | 0.0678 / 0.0748 | 3.68 | 0.30 / 0.15 |
| `curve_inverted` | g | inverted curve (short end about 150 bp above the long end) | 417 | 6895 | 0.0890 / 0.0763 | 3.62 | 0.30 / 0.17 |
| `curve_level_4pct` | g | curve level near 4% | 417 | 6895 | 0.0353 / 0.0423 | 3.62 | 0.30 / 0.17 |
| `curve_level_10pct` | g | curve level near 10% | 417 | 6895 | 0.0953 / 0.1023 | 3.62 | 0.30 / 0.17 |
| `semiannual_30360` | h | 75% semiannual coupons; 30/360 and 30E/360 on 70% of bonds | 417 | 6895 | 0.0678 / 0.0748 | 3.62 | 0.75 / 0.71 |
| `issuer_repricing` | i | calm plus six persistent issuer moves (+150, -100, +250, +80, -60, +120 bp), no rating action | 417 | 6804 | 0.0660 / 0.0730 | 3.62 | 0.30 / 0.17 |
<!-- END GENERATED: variants -->

Sector names in `unseen_sectors_low_ratings`: Agribusiness, Hotels, Media, Pharmaceuticals, Retail,
Shipping, Specialty Chemicals, Water Utilities.

## Accuracy on hold-outs

MAE in bp of the predicted spread against the traded spread; DM p is the two-sided Diebold-Mariano
p-value of hier against that baseline on daily MAE (Newey-West). The last column is hier's MAE
against the simulator's fair spread over every live bond-day.

<!-- BEGIN GENERATED: accuracy -->
| variant | hold-outs | hier | last_spread | DM p | matrix | DM p | hier vs fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `reference` | 12,159 | 8.18 | 12.79 | 3e-04 | 22.29 | 1e-08 | 10.32 |
| `spread_x2` | 12,152 | 8.37 | 13.45 | 9e-05 | 31.06 | 6e-26 | 11.44 |
| `spread_x0.5` | 12,156 | 8.10 | 12.47 | 4e-04 | 18.81 | 4e-05 | 9.77 |
| `noise_x3` | 12,159 | 14.46 | 20.99 | 5e-09 | 25.53 | 1e-06 | 11.68 |
| `intensity_x0.3` | 4,119 | 10.14 | 18.18 | 1e-05 | 24.10 | 4e-10 | 12.53 |
| `intensity_x3` | 28,618 | 6.69 | 9.44 | 0.003 | 21.77 | 4e-09 | 7.66 |
| `unseen_sectors_low_ratings` | 10,214 | 8.49 | 16.25 | 8e-05 | 27.83 | 1e-07 | 9.73 |
| `short_history` | 1,409 | 7.39 | 8.44 | 9e-05 | 15.39 | 3e-205 | 8.37 |
| `short_history_control` | 1,410 | 7.40 | 8.22 | 0.005 | 15.38 | 9e-132 | 8.17 |
| `universe_4000` | 124,857 | 6.92 | 12.26 | 2e-05 | 24.48 | 4e-15 | 7.85 |
| `curve_inverted` | 12,157 | 8.12 | 12.79 | 3e-04 | 22.29 | 1e-08 | 10.17 |
| `curve_level_4pct` | 12,159 | 8.14 | 12.74 | 4e-04 | 22.27 | 1e-08 | 10.20 |
| `curve_level_10pct` | 12,157 | 8.11 | 12.80 | 3e-04 | 22.29 | 1e-08 | 10.17 |
| `semiannual_30360` | 12,158 | 8.18 | 12.85 | 3e-04 | 22.31 | 1e-08 | 10.21 |
| `issuer_repricing` | 12,042 | 9.35 | 8.75 | 0.011 | 18.87 | 2e-103 | 11.88 |
<!-- END GENERATED: accuracy -->

## Coverage and width at 90%

Hold-out coverage of the traded spread with its day-block bootstrap 95% interval, overall and for
the illiquid group (bonds untraded for more than 60 business days or never traded). Widths are mean
90% spread widths in bp, over hold-outs and over every live bond-day. The last column is the
coverage of the fair spread (reported, not guaranteed).

<!-- BEGIN GENERATED: coverage -->
| variant | coverage [95%] | illiquid coverage [95%] | illiquid n | hold-out width | live width | fair coverage |
| --- | --- | --- | --- | --- | --- | --- |
| `reference` | 0.904 [0.894, 0.913] | 0.914 [0.892, 0.935] | 625 | 34.1 | 44.0 | 0.929 |
| `spread_x2` | 0.902 [0.892, 0.911] | 0.914 [0.892, 0.934] | 625 | 35.1 | 48.7 | 0.927 |
| `spread_x0.5` | 0.901 [0.889, 0.912] | 0.921 [0.903, 0.940] | 624 | 33.8 | 42.4 | 0.933 |
| `noise_x3` | 0.901 [0.894, 0.909] | 0.917 [0.893, 0.938] | 627 | 62.0 | 68.8 | 0.973 |
| `intensity_x0.3` | 0.906 [0.890, 0.921] | 0.924 [0.902, 0.947] | 635 | 45.8 | 62.6 | 0.935 |
| `intensity_x3` | 0.904 [0.895, 0.911] | 0.902 [0.872, 0.931] | 430 | 27.8 | 36.1 | 0.944 |
| `unseen_sectors_low_ratings` | 0.903 [0.889, 0.915] | 0.929 [0.909, 0.948] | 638 | 36.2 | 47.6 | 0.933 |
| `short_history` | 0.889 [0.870, 0.908] | 0.970 [0.945, 0.990] | 100 | 31.3 | 41.0 | 0.934 |
| `short_history_control` | 0.894 [0.879, 0.910] | 0.942 [0.883, 0.987] | 69 | 29.7 | 37.1 | 0.926 |
| `universe_4000` | 0.902 [0.892, 0.911] | 0.903 [0.891, 0.912] | 5,936 | 29.0 | 36.2 | 0.934 |
| `curve_inverted` | 0.904 [0.894, 0.914] | 0.914 [0.891, 0.936] | 625 | 34.1 | 43.9 | 0.930 |
| `curve_level_4pct` | 0.903 [0.893, 0.912] | 0.915 [0.895, 0.935] | 625 | 34.1 | 43.9 | 0.930 |
| `curve_level_10pct` | 0.904 [0.893, 0.913] | 0.913 [0.892, 0.934] | 624 | 33.9 | 43.5 | 0.929 |
| `semiannual_30360` | 0.903 [0.893, 0.913] | 0.910 [0.890, 0.930] | 625 | 34.3 | 43.9 | 0.930 |
| `issuer_repricing` | 0.905 [0.898, 0.912] | 0.904 [0.881, 0.928] | 617 | 39.0 | 51.9 | 0.921 |
<!-- END GENERATED: coverage -->

## Calibration sets used

Share of hier hold-outs by the rung of the calibration ladder used at 90% (methodology.md 13.3).

<!-- BEGIN GENERATED: calib_sources -->
| variant | `<=5` | `6-20` | `21-60` | `21-60:extended` | `>60` | `>60:extended` | `never` | `never:extended` | `illiquid` | `illiquid:extended` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `reference` | 0.593 | 0.260 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `spread_x2` | 0.593 | 0.261 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `spread_x0.5` | 0.593 | 0.261 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `noise_x3` | 0.593 | 0.261 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `intensity_x0.3` | 0.364 | 0.303 | 0.177 | 0.002 | 0.007 | 0.068 | 0.033 | 0.041 | 0.006 | 0.000 |
| `intensity_x3` | 0.772 | 0.171 | 0.042 | 0.000 | 0.000 | 0.007 | 0.002 | 0.005 | 0.001 | 0.000 |
| `unseen_sectors_low_ratings` | 0.554 | 0.274 | 0.109 | 0.000 | 0.006 | 0.028 | 0.008 | 0.018 | 0.003 | 0.000 |
| `short_history` | 0.598 | 0.268 | 0.000 | 0.063 | 0.000 | 0.000 | 0.071 | 0.000 | 0.000 | 0.000 |
| `short_history_control` | 0.599 | 0.267 | 0.085 | 0.000 | 0.000 | 0.008 | 0.036 | 0.001 | 0.004 | 0.000 |
| `universe_4000` | 0.613 | 0.247 | 0.093 | 0.000 | 0.025 | 0.001 | 0.021 | 0.000 | 0.000 | 0.000 |
| `curve_inverted` | 0.593 | 0.261 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `curve_level_4pct` | 0.593 | 0.261 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `curve_level_10pct` | 0.593 | 0.261 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `semiannual_30360` | 0.593 | 0.261 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `issuer_repricing` | 0.592 | 0.260 | 0.096 | 0.000 | 0.001 | 0.026 | 0.008 | 0.014 | 0.002 | 0.000 |
<!-- END GENERATED: calib_sources -->

## Flags on live valuations

Flags per 1,000 live hier valuations (bond-days). Flags not listed did not occur.

<!-- BEGIN GENERATED: flags -->
| variant | live valuations | NEVER_TRADED | STALE | SPARSE_BUCKET | RATING_EXTRAPOLATED | GROUP_POOLED | ALPHA_CLIPPED | OUTLIER_PENDING | REPRICING_ABSORBED | INTERVAL_BOUND_INVALID |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `reference` | 201,812 | 279.3 | 293.1 | 27.5 | 6.2 | 9.1 | 0.0 | 5.5 | 1.1 | 0.0 |
| `spread_x2` | 201,812 | 279.4 | 293.2 | 27.5 | 6.8 | 18.1 | 0.0 | 7.0 | 1.6 | 0.0 |
| `spread_x0.5` | 201,812 | 279.1 | 293.3 | 27.5 | 6.2 | 9.4 | 0.0 | 5.5 | 1.1 | 0.0 |
| `noise_x3` | 201,812 | 279.1 | 293.2 | 27.5 | 6.1 | 14.6 | 0.0 | 8.1 | 1.0 | 0.0 |
| `intensity_x0.3` | 201,812 | 441.5 | 327.7 | 60.9 | 11.5 | 41.3 | 0.0 | 2.8 | 0.3 | 46.6 |
| `intensity_x3` | 201,812 | 197.3 | 186.8 | 13.6 | 0.7 | 42.3 | 0.9 | 6.0 | 1.8 | 0.0 |
| `unseen_sectors_low_ratings` | 201,812 | 307.8 | 299.4 | 12.7 | 1.1 | 12.7 | 0.0 | 2.4 | 0.0 | 0.0 |
| `short_history` | 23,029 | 459.2 | 114.1 | 25.8 | 3.8 | 114.1 | 0.0 | 4.0 | 0.9 | 0.0 |
| `short_history_control` | 23,029 | 345.6 | 227.3 | 19.3 | 2.6 | 63.6 | 0.0 | 3.5 | 0.5 | 0.0 |
| `universe_4000` | 1,960,539 | 270.1 | 294.5 | 0.3 | 0.1 | 0.0 | 0.0 | 4.6 | 0.3 | 0.0 |
| `curve_inverted` | 201,812 | 279.3 | 293.1 | 27.5 | 6.2 | 6.9 | 0.0 | 5.6 | 1.3 | 0.0 |
| `curve_level_4pct` | 201,812 | 279.3 | 293.1 | 27.5 | 6.2 | 11.0 | 0.0 | 5.5 | 1.1 | 0.0 |
| `curve_level_10pct` | 201,812 | 280.2 | 292.3 | 27.5 | 6.2 | 15.7 | 0.0 | 5.7 | 1.2 | 0.0 |
| `semiannual_30360` | 201,812 | 279.3 | 293.1 | 27.5 | 6.2 | 11.0 | 0.0 | 5.6 | 1.3 | 0.0 |
| `issuer_repricing` | 201,812 | 282.5 | 291.6 | 27.2 | 5.3 | 12.0 | 0.0 | 10.7 | 1.7 | 0.0 |
<!-- END GENERATED: flags -->

## Findings

1. **Overall coverage held in every variant.** Pooled 90% hold-out coverage lies between 0.889
   (`short_history`) and 0.906 (`intensity_x0.3`), and every day-block bootstrap interval contains
   0.90. Per seed (45 runs) it ranges from 0.876 (`short_history`) to 0.909
   (`issuer_repricing`). No illiquid group's coverage is below 0.90.
2. **hier beat both baselines in every variant but one**: Diebold-Mariano p at most 0.005 against
   last_spread and below 4e-05 against matrix. The exception is `issuer_repricing`, where
   last_spread has the lower hold-out MAE (8.75 against 9.35 bp, p 0.011); see the next section.
3. **Curve regime and instrument conventions are absorbed.** With an inverted curve, a curve
   level near 4% or near 10%, or 75% semiannual and 71% 30/360-family bonds, hold-out MAE differs
   from the reference by at most 0.06 bp and coverage by at most 0.001. The spread is measured
   over the curve on an effective-annual basis, so neither the curve level nor the compounding
   convention leaks into it. These variants share the reference's seeds and spread paths, so
   the comparison isolates the curve and the conventions.
4. **Noisier trades give wider intervals, not lower coverage.** With 3x trade noise, hier MAE
   rises from 8.18 to 14.46 bp and the mean hold-out 90% width from 34.1 to 62.0 bp, while
   coverage stays at 0.901. Because the intervals target the noisy next trade, they cover the
   fair spread with a wide margin (0.973).
5. **Unseen sector names and a riskier rating mix need no special handling.** Sector effects
   are estimated from the data under whatever names it uses, so no UNSEEN_SECTOR flag appears
   once a sector trades. With initial ratings shifted to A and BBB, hier MAE is 8.49 bp against
   16.25 (last_spread) and 27.83 (matrix), and coverage is 0.903.
6. **Short history degrades honestly.** With only 40 business days of trades and quotes before
   each as-of date, overall coverage is 0.889 [0.870, 0.908] and hold-out MAE 7.39 bp (7.40 with
   the full history on the same dates). Every interval stays finite, no
   INSUFFICIENT_CALIBRATION occurs, and the lack of history shows up as wider intervals and
   flags, never as narrower ones: GROUP_POOLED on 114.1 per 1,000 live valuations (63.6 with
   full history) and a mean live 90% width of 41.0 bp against 37.1 bp. The bonds that did not
   trade inside the window are over-covered: 0.970 [0.946, 0.990] against 0.942 with the full
   history. This is the warm-up effect of methodology.md 13.3, amplified: at the start of a cut
   window every bond counts as never traded, so the never-traded scores come from a period with
   little data.
7. **A 4,000-bond universe** (4,027 bonds, about 71,700 trades per seed) is calibrated as well
   as the reference: coverage 0.902, illiquid coverage 0.903 [0.891, 0.912], hold-out MAE
   6.92 bp.
8. **Issuer repricings are absorbed once the issuer trades** (next section); the moves of 100 bp
   or less and the issuers that hardly trade stay off for weeks.

**Limitations found** (no setting was changed in response):

- Illiquid intervals over-cover when trading is sparse or history is short: the illiquid
  bootstrap interval lies entirely above 0.90 in `spread_x0.5` (0.922 [0.903, 0.940]),
  `intensity_x0.3` (0.924 [0.902, 0.947]), `unseen_sectors_low_ratings` (0.930 [0.909, 0.948])
  and `short_history` (0.970 [0.946, 0.990]). Censoring the warm-up period (methodology.md
  section 16) is the planned remedy.
- Accuracy depends on trade noise: 3x noise almost doubles the hold-out MAE. The intervals widen
  accordingly, but the point estimate cannot be better than the prints it learns from.
- A repricing waits for the issuer's own prints; for a thinly traded issuer that can take months.
- Every variant comes from the same simulator family the engine was developed on. The study
  shows robustness to shifts in its parameters, not to a different data-generating process; the
  engine has still not been run on real Indian OTC prints.

## Issuer repricing on unseen seeds

Each row follows one issuer move of the `issuer_repricing` variant: the business days from the
event to the issuer's first trade, then the mean absolute error (bp) of the issuer's live hier
valuations against the simulator's true spread on the event day and 2 to 40 business days later,
with the share of those valuations whose 90% interval contains the true spread in brackets. A
dash marks a day before the evaluation starts (business day 70; the first event is on day 60).

<!-- BEGIN GENERATED: repricing_events -->
| seed | event day | issuer | move bp | first trade (bd) | +0 | +2 | +5 | +10 | +20 | +40 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 31001 | 2025-03-26 | ISS038 | +150 | 14 | - | - | - | 160.4 (0.00) | 164.3 (0.00) | 8.7 (1.00) |
| 31001 | 2025-06-18 | ISS089 | +250 | 11 | 228.6 (0.00) | 226.8 (0.00) | 231.6 (0.00) | 237.0 (0.00) | 233.4 (0.00) | 239.5 (0.00) |
| 31001 | 2025-07-30 | ISS016 | +80 | 15 | 77.3 (0.00) | 75.3 (0.00) | 64.2 (0.00) | 68.4 (0.00) | 58.7 (0.00) | 41.7 (0.00) |
| 31001 | 2025-09-10 | ISS068 | -60 | 1 | 64.0 (0.00) | 35.8 (0.00) | 10.4 (1.00) | 25.8 (0.40) | 32.6 (0.20) | 18.7 (0.80) |
| 31001 | 2025-10-22 | ISS072 | +120 | 5 | 117.2 (0.00) | 115.1 (0.00) | 121.3 (0.00) | 121.7 (0.00) | 5.7 (1.00) | 6.1 (1.00) |
| 31002 | 2025-05-07 | ISS020 | -100 | 27 | 116.4 (0.00) | 114.3 (0.00) | 113.6 (0.00) | 115.7 (0.00) | 120.1 (0.00) | 118.4 (0.00) |
| 31002 | 2025-06-18 | ISS112 | +250 | 9 | 235.3 (0.00) | 243.5 (0.00) | 245.1 (0.00) | 42.9 (0.00) | 23.2 (1.00) | 12.3 (1.00) |
| 31002 | 2025-07-30 | ISS026 | +80 | 23 | 73.0 (0.00) | 74.5 (0.00) | 69.3 (0.00) | 78.8 (0.00) | 73.8 (0.00) | 36.2 (0.25) |
| 31002 | 2025-09-10 | ISS089 | -60 | 3 | 43.2 (0.00) | 45.3 (0.50) | 17.7 (1.00) | 25.4 (0.50) | 28.4 (1.00) | 34.7 (0.00) |
| 31002 | 2025-10-22 | ISS097 | +120 | 15 | 121.4 (0.00) | 128.2 (0.00) | 129.6 (0.00) | 125.2 (0.00) | 3.6 (1.00) | 7.5 (1.00) |
| 31003 | 2025-03-26 | ISS080 | +150 | 9 | - | - | - | 146.6 (0.00) | 4.7 (1.00) | 9.8 (1.00) |
| 31003 | 2025-05-07 | ISS108 | -100 | 3 | 98.7 (0.00) | 92.2 (0.00) | 93.7 (0.00) | 85.5 (0.00) | 75.4 (0.00) | 64.3 (0.00) |
| 31003 | 2025-06-18 | ISS033 | +250 | 2 | 266.8 (0.00) | 6.8 (1.00) | 8.3 (1.00) | 15.8 (1.00) | 30.8 (0.00) | 28.9 (0.00) |
| 31003 | 2025-07-30 | ISS095 | +80 | 0 | 83.6 (0.00) | 5.0 (1.00) | 9.2 (1.00) | 5.4 (1.00) | 17.3 (0.75) | 12.8 (1.00) |
| 31003 | 2025-09-10 | ISS060 | -60 | 17 | 80.6 (0.00) | 67.7 (0.00) | 87.7 (0.00) | 83.0 (0.00) | 31.4 (0.50) | 58.2 (0.00) |
| 31003 | 2025-10-22 | ISS021 | +120 | 34 | 146.9 (0.00) | 138.3 (0.00) | 139.7 (0.00) | 105.0 (0.00) | 119.5 (0.50) | 189.6 (0.00) |
<!-- END GENERATED: repricing_events -->

What the table shows. A repriced issuer's value moves only after its own prints confirm the move
(rule C2 or C3 of methodology section 4), so the error stays near the full move until the issuer
trades. Most issuers here trade rarely: the first post-event print came 0 to 34 business days
after the event. Once confirmed, the large moves are absorbed (for example the +250 bp move on
seed 31003, first printed on day 2, is 7 bp off that day). The rows that never
converge are issuers with almost no prints: on seed 31001 the +250 bp issuer printed once on day
11 and next on day 48, which confirmed it, and it was flagged OUTLIER_PENDING in between. The
moves of 100 bp or less often stay under the stage (b) floor, so they are absorbed only at the
model's normal speed.

The same variant and seeds with corroboration switched off (the rule before Step 07c; command
below, output `out/generalization-confirm-off`) show what the fix changed on data it never saw:
the median error 40 days after a move of 120 bp or more fell from 148.4 to 12.3 bp (issuers within
20 bp: 0 of 9 against 5 of 9), the error of all live valuations against the true spread from
12.34 to 11.88 bp, and the 90% coverage of the true spread rose from 0.908 to 0.921. The hold-out
MAE rose from 7.68 to 9.35 bp, and in this variant last_spread (8.75 bp) beats hier: with
corroboration off the repriced prints were rejected and dropped from the hold-out set (11,772
hold-outs against 12,042 now), so the earlier figure was measured only on the easy prints, and
last_spread follows a repriced bond from its first print while hier waits for confirmation.

    uv run python -c "import dataclasses as d; from ivengine.backtest import BacktestConfig;     from ivengine.backtest.generalization import GenConfig, run_study; from ivengine.config import EngineConfig as E;     c = d.replace(E(), observations=d.replace(E().observations, outlier_confirm=False));     run_study('out/generalization-confirm-off', GenConfig(variants=('issuer_repricing',), backtest=BacktestConfig(engine=c)))"

## Step 07b against Step 07c

The Step 07c engine (stage (b) corroboration) on the same variants and seeds as the Step 07b run
(Step 07b / Step 07c, pooled over the three seeds). The hold-out sets grow slightly because
corroborated prints are no longer dropped, and those are the harder prints: hold-out MAE rises by
up to 0.33 bp. Against the simulator's true spread, over the same live bond-days, the error falls
in 13 of the 14 variants that exist in both runs (noise_x3: +0.01 bp).

<!-- BEGIN GENERATED: before_after -->
| variant | hold-out MAE bp | fair MAE bp | 90% cov | fair 90% cov | hold-outs |
| --- | --- | --- | --- | --- | --- |
| `reference` | 7.93 / 8.18 | 11.06 / 10.32 | 0.903 / 0.904 | 0.925 / 0.929 | 12122 / 12159 |
| `spread_x2` | 8.05 / 8.37 | 12.78 / 11.44 | 0.904 / 0.902 | 0.920 / 0.927 | 12097 / 12152 |
| `spread_x0.5` | 7.89 / 8.10 | 10.02 / 9.77 | 0.901 / 0.901 | 0.930 / 0.933 | 12126 / 12156 |
| `noise_x3` | 14.18 / 14.46 | 11.67 / 11.68 | 0.900 / 0.901 | 0.972 / 0.973 | 12135 / 12159 |
| `intensity_x0.3` | 9.81 / 10.14 | 14.29 / 12.53 | 0.903 / 0.906 | 0.930 / 0.935 | 4108 / 4119 |
| `intensity_x3` | 6.56 / 6.69 | 8.14 / 7.66 | 0.904 / 0.904 | 0.940 / 0.944 | 28560 / 28618 |
| `unseen_sectors_low_ratings` | 8.52 / 8.49 | 9.74 / 9.73 | 0.905 / 0.903 | 0.932 / 0.933 | 10216 / 10214 |
| `short_history` | 7.19 / 7.39 | 11.93 / 8.37 | 0.897 / 0.889 | 0.925 / 0.934 | 1399 / 1409 |
| `short_history_control` | 7.38 / 7.40 | 9.30 / 8.17 | 0.892 / 0.894 | 0.917 / 0.926 | 1407 / 1410 |
| `universe_4000` | 6.87 / 6.92 | 8.21 / 7.85 | 0.902 / 0.902 | 0.933 / 0.934 | 124675 / 124857 |
| `curve_inverted` | 7.91 / 8.12 | 11.02 / 10.17 | 0.904 / 0.904 | 0.926 / 0.930 | 12121 / 12157 |
| `curve_level_4pct` | 7.88 / 8.14 | 11.02 / 10.20 | 0.903 / 0.903 | 0.925 / 0.930 | 12122 / 12159 |
| `curve_level_10pct` | 7.95 / 8.11 | 10.68 / 10.17 | 0.903 / 0.904 | 0.925 / 0.929 | 12122 / 12157 |
| `semiannual_30360` | 7.97 / 8.18 | 11.06 / 10.21 | 0.903 / 0.903 | 0.926 / 0.930 | 12121 / 12158 |
| `issuer_repricing` | - / 9.35 | - / 11.88 | - / 0.905 | - / 0.921 | - / 12042 |
<!-- END GENERATED: before_after -->

## Per seed

Each seed evaluated on its own.

<!-- BEGIN GENERATED: per_seed -->
| variant | seed | bonds | hier MAE | last_spread MAE | matrix MAE | coverage [95%] | illiquid coverage (n) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `reference` | 31001 | 433 | 8.00 | 12.50 | 23.04 | 0.906 [0.895, 0.917] | 0.892 (212) |
| `reference` | 31002 | 411 | 7.98 | 11.87 | 21.07 | 0.900 [0.886, 0.914] | 0.946 (204) |
| `reference` | 31003 | 408 | 8.57 | 14.02 | 22.70 | 0.906 [0.890, 0.921] | 0.904 (209) |
| `spread_x2` | 31001 | 433 | 8.23 | 13.37 | 34.72 | 0.904 [0.892, 0.915] | 0.910 (212) |
| `spread_x2` | 31002 | 411 | 8.05 | 12.33 | 28.94 | 0.902 [0.889, 0.914] | 0.937 (205) |
| `spread_x2` | 31003 | 408 | 8.84 | 14.66 | 29.22 | 0.901 [0.887, 0.915] | 0.894 (208) |
| `spread_x0.5` | 31001 | 433 | 8.02 | 12.12 | 18.47 | 0.902 [0.889, 0.914] | 0.886 (211) |
| `spread_x0.5` | 31002 | 411 | 7.88 | 11.66 | 17.87 | 0.898 [0.880, 0.914] | 0.956 (204) |
| `spread_x0.5` | 31003 | 408 | 8.41 | 13.65 | 20.12 | 0.903 [0.887, 0.918] | 0.923 (209) |
| `noise_x3` | 31001 | 433 | 14.24 | 21.13 | 26.59 | 0.903 [0.892, 0.913] | 0.911 (213) |
| `noise_x3` | 31002 | 411 | 13.94 | 19.57 | 23.92 | 0.899 [0.886, 0.911] | 0.941 (204) |
| `noise_x3` | 31003 | 408 | 15.21 | 22.27 | 25.99 | 0.903 [0.892, 0.913] | 0.900 (210) |
| `intensity_x0.3` | 31001 | 433 | 10.16 | 18.64 | 25.65 | 0.907 [0.885, 0.928] | 0.902 (235) |
| `intensity_x0.3` | 31002 | 411 | 10.14 | 15.98 | 22.68 | 0.904 [0.884, 0.924] | 0.962 (186) |
| `intensity_x0.3` | 31003 | 408 | 10.13 | 20.07 | 23.98 | 0.906 [0.882, 0.930] | 0.916 (214) |
| `intensity_x3` | 31001 | 433 | 6.58 | 9.08 | 22.37 | 0.908 [0.898, 0.917] | 0.916 (155) |
| `intensity_x3` | 31002 | 411 | 6.75 | 9.44 | 21.07 | 0.903 [0.889, 0.914] | 0.907 (140) |
| `intensity_x3` | 31003 | 408 | 6.77 | 9.85 | 21.78 | 0.900 [0.892, 0.907] | 0.881 (135) |
| `unseen_sectors_low_ratings` | 31001 | 433 | 8.15 | 16.59 | 28.55 | 0.902 [0.882, 0.919] | 0.931 (233) |
| `unseen_sectors_low_ratings` | 31002 | 411 | 8.68 | 15.41 | 27.44 | 0.907 [0.888, 0.924] | 0.938 (210) |
| `unseen_sectors_low_ratings` | 31003 | 408 | 8.67 | 16.72 | 27.45 | 0.902 [0.886, 0.917] | 0.918 (195) |
| `short_history` | 31001 | 433 | 7.25 | 7.77 | 18.26 | 0.876 [0.845, 0.906] | 0.947 (38) |
| `short_history` | 31002 | 411 | 7.17 | 8.29 | 13.37 | 0.890 [0.860, 0.922] | 1.000 (30) |
| `short_history` | 31003 | 408 | 7.81 | 9.40 | 14.04 | 0.903 [0.882, 0.926] | 0.969 (32) |
| `short_history_control` | 31001 | 433 | 7.15 | 7.62 | 18.16 | 0.899 [0.875, 0.924] | 0.964 (28) |
| `short_history_control` | 31002 | 411 | 7.29 | 8.30 | 13.45 | 0.893 [0.869, 0.918] | 0.909 (22) |
| `short_history_control` | 31003 | 408 | 7.83 | 8.88 | 14.06 | 0.889 [0.867, 0.909] | 0.947 (19) |
| `universe_4000` | 31001 | 4089 | 6.89 | 12.16 | 23.61 | 0.903 [0.893, 0.911] | 0.900 (2026) |
| `universe_4000` | 31002 | 4005 | 6.91 | 12.09 | 24.22 | 0.903 [0.891, 0.913] | 0.901 (1991) |
| `universe_4000` | 31003 | 3987 | 6.96 | 12.52 | 25.62 | 0.901 [0.890, 0.911] | 0.907 (1919) |
| `curve_inverted` | 31001 | 433 | 8.00 | 12.51 | 23.06 | 0.907 [0.896, 0.918] | 0.896 (212) |
| `curve_inverted` | 31002 | 411 | 7.90 | 11.85 | 21.06 | 0.899 [0.885, 0.912] | 0.936 (204) |
| `curve_inverted` | 31003 | 408 | 8.47 | 14.03 | 22.70 | 0.907 [0.890, 0.922] | 0.909 (209) |
| `curve_level_4pct` | 31001 | 433 | 7.97 | 12.47 | 23.03 | 0.906 [0.894, 0.917] | 0.896 (212) |
| `curve_level_4pct` | 31002 | 411 | 7.89 | 11.82 | 21.06 | 0.899 [0.885, 0.912] | 0.946 (204) |
| `curve_level_4pct` | 31003 | 408 | 8.58 | 13.97 | 22.68 | 0.904 [0.889, 0.919] | 0.904 (209) |
| `curve_level_10pct` | 31001 | 433 | 8.02 | 12.53 | 23.05 | 0.906 [0.895, 0.918] | 0.892 (212) |
| `curve_level_10pct` | 31002 | 411 | 7.90 | 11.88 | 21.08 | 0.901 [0.887, 0.914] | 0.941 (203) |
| `curve_level_10pct` | 31003 | 408 | 8.43 | 14.02 | 22.69 | 0.905 [0.890, 0.919] | 0.909 (209) |
| `semiannual_30360` | 31001 | 433 | 8.06 | 12.57 | 23.06 | 0.906 [0.894, 0.918] | 0.887 (212) |
| `semiannual_30360` | 31002 | 411 | 7.99 | 11.92 | 21.08 | 0.899 [0.885, 0.912] | 0.941 (204) |
| `semiannual_30360` | 31003 | 408 | 8.50 | 14.08 | 22.72 | 0.905 [0.889, 0.920] | 0.904 (209) |
| `issuer_repricing` | 31001 | 433 | 8.98 | 8.53 | 20.61 | 0.907 [0.897, 0.918] | 0.910 (212) |
| `issuer_repricing` | 31002 | 411 | 9.28 | 8.63 | 15.22 | 0.899 [0.888, 0.909] | 0.905 (211) |
| `issuer_repricing` | 31003 | 408 | 9.82 | 9.11 | 20.66 | 0.909 [0.898, 0.920] | 0.897 (194) |
<!-- END GENERATED: per_seed -->
