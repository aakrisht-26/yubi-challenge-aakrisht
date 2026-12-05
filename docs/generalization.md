# Generalization study

Does the engine, unchanged and with its default configuration, work on markets it was never
developed on? Every variant below starts from the baseline simulator preset and changes one aspect
of the market. None of these variants and none of these seeds (31001, 31002, 31003) were used during
development, and nothing in `EngineConfig` was changed for or after these runs.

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

Sector names in `unseen_sectors_low_ratings`: Agribusiness, Hotels, Media, Pharmaceuticals, Retail,
Shipping, Specialty Chemicals, Water Utilities.

## Accuracy on hold-outs

MAE in bp of the predicted spread against the traded spread; DM p is the two-sided Diebold-Mariano
p-value of hier against that baseline on daily MAE (Newey-West). The last column is hier's MAE
against the simulator's fair spread over every live bond-day.

| variant | hold-outs | hier | last_spread | DM p | matrix | DM p | hier vs fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `reference` | 12,122 | 7.93 | 12.70 | 1e-04 | 22.10 | 8e-09 | 11.06 |
| `spread_x2` | 12,097 | 8.05 | 13.23 | 4e-05 | 30.64 | 7e-26 | 12.78 |
| `spread_x0.5` | 12,126 | 7.89 | 12.34 | 3e-04 | 18.64 | 3e-05 | 10.02 |
| `noise_x3` | 12,135 | 14.18 | 20.91 | 1e-09 | 25.39 | 9e-07 | 11.67 |
| `intensity_x0.3` | 4,108 | 9.81 | 17.71 | 2e-05 | 23.45 | 8e-10 | 14.29 |
| `intensity_x3` | 28,560 | 6.56 | 9.39 | 0.002 | 21.62 | 3e-09 | 8.14 |
| `unseen_sectors_low_ratings` | 10,216 | 8.52 | 16.31 | 7e-05 | 27.83 | 1e-07 | 9.74 |
| `short_history` | 1,399 | 7.19 | 8.14 | 2e-07 | 15.17 | < 1e-300 | 11.93 |
| `short_history_control` | 1,407 | 7.38 | 8.22 | 0.004 | 15.40 | 7e-147 | 9.30 |
| `universe_4000` | 124,675 | 6.87 | 12.23 | 2e-05 | 24.43 | 5e-15 | 8.21 |
| `curve_inverted` | 12,121 | 7.91 | 12.70 | 1e-04 | 22.10 | 8e-09 | 11.02 |
| `curve_level_4pct` | 12,122 | 7.88 | 12.67 | 2e-04 | 22.09 | 8e-09 | 11.02 |
| `curve_level_10pct` | 12,122 | 7.95 | 12.73 | 1e-04 | 22.11 | 8e-09 | 10.68 |
| `semiannual_30360` | 12,121 | 7.97 | 12.76 | 1e-04 | 22.11 | 9e-09 | 11.06 |

## Coverage and width at 90%

Hold-out coverage of the traded spread with its day-block bootstrap 95% interval, overall and for
the illiquid group (bonds untraded for more than 60 business days or never traded). Widths are mean
90% spread widths in bp, over hold-outs and over every live bond-day. The last column is the
coverage of the fair spread (reported, not guaranteed).

| variant | coverage [95%] | illiquid coverage [95%] | illiquid n | hold-out width | live width | fair coverage |
| --- | --- | --- | --- | --- | --- | --- |
| `reference` | 0.903 [0.892, 0.914] | 0.913 [0.890, 0.935] | 623 | 33.3 | 43.2 | 0.925 |
| `spread_x2` | 0.904 [0.894, 0.914] | 0.920 [0.895, 0.943] | 622 | 34.4 | 47.4 | 0.920 |
| `spread_x0.5` | 0.901 [0.888, 0.913] | 0.917 [0.896, 0.937] | 623 | 33.3 | 42.0 | 0.930 |
| `noise_x3` | 0.900 [0.892, 0.907] | 0.904 [0.879, 0.928] | 627 | 60.6 | 67.3 | 0.972 |
| `intensity_x0.3` | 0.903 [0.887, 0.918] | 0.932 [0.909, 0.953] | 630 | 44.5 | 62.5 | 0.930 |
| `intensity_x3` | 0.904 [0.895, 0.911] | 0.910 [0.880, 0.937] | 433 | 27.5 | 35.6 | 0.940 |
| `unseen_sectors_low_ratings` | 0.905 [0.890, 0.917] | 0.931 [0.912, 0.949] | 638 | 36.3 | 47.4 | 0.932 |
| `short_history` | 0.897 [0.881, 0.916] | 0.990 [0.968, 1.000] | 98 | 30.9 | 42.1 | 0.925 |
| `short_history_control` | 0.892 [0.878, 0.907] | 0.926 [0.871, 0.974] | 68 | 29.5 | 36.9 | 0.917 |
| `universe_4000` | 0.902 [0.892, 0.911] | 0.902 [0.889, 0.913] | 5,935 | 28.8 | 36.2 | 0.933 |
| `curve_inverted` | 0.904 [0.893, 0.914] | 0.910 [0.887, 0.933] | 623 | 33.4 | 43.5 | 0.926 |
| `curve_level_4pct` | 0.903 [0.892, 0.913] | 0.912 [0.888, 0.933] | 623 | 33.1 | 43.1 | 0.925 |
| `curve_level_10pct` | 0.903 [0.892, 0.913] | 0.913 [0.888, 0.936] | 623 | 33.4 | 43.2 | 0.925 |
| `semiannual_30360` | 0.903 [0.892, 0.913] | 0.910 [0.887, 0.932] | 623 | 33.5 | 43.5 | 0.926 |

## Calibration sets used

Share of hier hold-outs by the rung of the calibration ladder used at 90% (methodology.md 13.3).

| variant | `<=5` | `6-20` | `21-60` | `21-60:extended` | `>60` | `>60:extended` | `never` | `never:extended` | `illiquid` | `illiquid:extended` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `reference` | 0.594 | 0.260 | 0.095 | 0.000 | 0.000 | 0.027 | 0.010 | 0.013 | 0.002 | 0.000 |
| `spread_x2` | 0.595 | 0.259 | 0.094 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `spread_x0.5` | 0.594 | 0.260 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `noise_x3` | 0.593 | 0.260 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `intensity_x0.3` | 0.365 | 0.303 | 0.176 | 0.002 | 0.007 | 0.067 | 0.032 | 0.041 | 0.006 | 0.000 |
| `intensity_x3` | 0.772 | 0.171 | 0.042 | 0.000 | 0.000 | 0.007 | 0.002 | 0.005 | 0.001 | 0.000 |
| `unseen_sectors_low_ratings` | 0.555 | 0.274 | 0.109 | 0.000 | 0.006 | 0.027 | 0.008 | 0.018 | 0.003 | 0.000 |
| `short_history` | 0.600 | 0.268 | 0.000 | 0.062 | 0.000 | 0.000 | 0.070 | 0.000 | 0.000 | 0.000 |
| `short_history_control` | 0.599 | 0.268 | 0.085 | 0.000 | 0.000 | 0.008 | 0.036 | 0.001 | 0.004 | 0.000 |
| `universe_4000` | 0.613 | 0.246 | 0.093 | 0.000 | 0.025 | 0.001 | 0.021 | 0.000 | 0.000 | 0.000 |
| `curve_inverted` | 0.594 | 0.260 | 0.095 | 0.000 | 0.000 | 0.027 | 0.010 | 0.013 | 0.002 | 0.000 |
| `curve_level_4pct` | 0.594 | 0.260 | 0.095 | 0.000 | 0.000 | 0.027 | 0.010 | 0.013 | 0.002 | 0.000 |
| `curve_level_10pct` | 0.594 | 0.260 | 0.095 | 0.000 | 0.000 | 0.027 | 0.009 | 0.013 | 0.002 | 0.000 |
| `semiannual_30360` | 0.594 | 0.260 | 0.095 | 0.000 | 0.000 | 0.027 | 0.010 | 0.013 | 0.002 | 0.000 |

## Flags on live valuations

Flags per 1,000 live hier valuations (bond-days). Flags not listed did not occur.

| variant | live valuations | NEVER_TRADED | STALE | SPARSE_BUCKET | RATING_EXTRAPOLATED | GROUP_POOLED | ALPHA_CLIPPED |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `reference` | 201,812 | 280.8 | 293.5 | 30.6 | 9.9 | 42.6 | 0.4 |
| `spread_x2` | 201,812 | 286.7 | 289.7 | 33.9 | 12.6 | 24.1 | 0.0 |
| `spread_x0.5` | 201,812 | 280.2 | 293.9 | 30.2 | 8.0 | 9.5 | 0.0 |
| `noise_x3` | 201,812 | 280.2 | 293.3 | 30.0 | 6.7 | 8.0 | 0.0 |
| `intensity_x0.3` | 201,812 | 444.1 | 325.9 | 61.2 | 13.7 | 41.3 | 0.0 |
| `intensity_x3` | 201,812 | 198.2 | 188.4 | 15.8 | 1.2 | 33.0 | 0.5 |
| `unseen_sectors_low_ratings` | 201,812 | 308.2 | 299.0 | 12.7 | 1.2 | 13.4 | 0.0 |
| `short_history` | 23,029 | 466.2 | 112.7 | 36.0 | 20.8 | 112.7 | 0.0 |
| `short_history_control` | 23,029 | 349.4 | 226.0 | 27.2 | 8.0 | 69.2 | 0.0 |
| `universe_4000` | 1,960,539 | 271.7 | 293.8 | 2.9 | 0.3 | 0.0 | 0.0 |
| `curve_inverted` | 201,812 | 280.8 | 293.5 | 30.6 | 9.9 | 30.9 | 0.0 |
| `curve_level_4pct` | 201,812 | 280.8 | 293.5 | 30.6 | 9.9 | 38.7 | 0.4 |
| `curve_level_10pct` | 201,812 | 281.6 | 292.6 | 30.6 | 8.1 | 35.5 | 0.0 |
| `semiannual_30360` | 201,812 | 280.8 | 293.5 | 30.6 | 9.9 | 30.9 | 0.0 |

## Findings

1. **Overall coverage held in every variant.** Pooled 90% hold-out coverage lies between 0.892
   (`short_history_control`) and 0.905 (`unseen_sectors_low_ratings`) in all 14 runs, and every
   day-block bootstrap interval contains 0.90. No variant under-covers overall, and no illiquid
   group under-covers either (no illiquid interval lies below 0.90).
2. **hier beat both baselines in every variant**: Diebold-Mariano p at most 0.004 against
   last_spread and at most 4e-05 against matrix.
3. **Curve regime and instrument conventions are absorbed.** With an inverted curve, a curve
   level near 4% or near 10%, or 75% semiannual and 71% 30/360-family bonds, hold-out MAE differs
   from the reference by at most 0.05 bp and coverage by at most 0.001. The spread is measured
   over the curve on an effective-annual basis, so neither the curve level nor the compounding
   convention leaks into it. These variants share the reference's seeds and spread paths, so
   the comparison isolates the curve and the conventions.
4. **Noisier trades give wider intervals, not lower coverage.** With 3x trade noise, hier MAE
   rises from 7.93 to 14.18 bp and the mean hold-out 90% width from 33.3 to 60.6 bp, while
   coverage stays at 0.900. Because the intervals target the noisy next trade, they cover the
   fair spread with a wide margin (0.972).
5. **Unseen sector names and a riskier rating mix need no special handling.** Sector effects
   are estimated from the data under whatever names it uses, so no UNSEEN_SECTOR flag appears
   once a sector trades. With initial ratings shifted to A and BBB, hier MAE is 8.52 bp against
   16.31 (last_spread) and 27.83 (matrix), and coverage is 0.905.
6. **Short history degrades honestly.** With only 40 business days of trades and quotes before
   each as-of date, overall coverage is 0.897 [0.881, 0.916] and hold-out MAE 7.19 bp (7.38 with
   the full history on the same dates). Every interval stays finite, no
   INSUFFICIENT_CALIBRATION occurs, and the lack of history shows up as wider intervals and
   flags, never as narrower ones: GROUP_POOLED on 112.7 per 1,000 live valuations (69.2 with
   full history) and a mean live 90% width of 42.1 bp against 36.9 bp. The bonds that did not
   trade inside the window are over-covered: 0.990 [0.968, 1.000] against 0.926 with the full
   history. This is the warm-up effect of methodology.md 13.3, amplified: at the start of a cut
   window every bond counts as never traded, so the never-traded scores come from a period with
   little data.
7. **A 4,000-bond universe** (4,027 bonds, about 71,700 trades per seed) is calibrated as well
   as the reference: coverage 0.902, illiquid coverage 0.902 [0.889, 0.913], hold-out MAE
   6.87 bp.

**Limitations found** (all on the conservative side; no setting was changed in response):

- Illiquid intervals over-cover when trading is sparse or history is short: the illiquid
  bootstrap interval lies entirely above 0.90 in `intensity_x0.3` (0.932 [0.909, 0.953]),
  `unseen_sectors_low_ratings` (0.931 [0.912, 0.949]) and `short_history` (0.990 [0.968, 1.000]).
  Censoring the warm-up period (methodology.md section 16) is the planned remedy.
- Accuracy depends on trade noise: 3x noise almost doubles the hold-out MAE. The intervals widen
  accordingly, but the point estimate cannot be better than the prints it learns from.
- Every variant comes from the same simulator family the engine was developed on. The study
  shows robustness to shifts in its parameters, not to a different data-generating process; the
  engine has still not been run on real Indian OTC prints.

## Per seed

Each seed evaluated on its own.

| variant | seed | bonds | hier MAE | last_spread MAE | matrix MAE | coverage [95%] | illiquid coverage (n) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `reference` | 31001 | 433 | 7.95 | 12.77 | 23.05 | 0.905 [0.894, 0.916] | 0.887 (212) |
| `reference` | 31002 | 411 | 7.73 | 11.69 | 20.85 | 0.899 [0.883, 0.914] | 0.946 (204) |
| `reference` | 31003 | 408 | 8.10 | 13.66 | 22.32 | 0.906 [0.891, 0.921] | 0.908 (207) |
| `spread_x2` | 31001 | 433 | 8.02 | 12.75 | 33.57 | 0.906 [0.895, 0.917] | 0.914 (209) |
| `spread_x2` | 31002 | 411 | 7.88 | 12.64 | 29.31 | 0.900 [0.885, 0.913] | 0.938 (208) |
| `spread_x2` | 31003 | 408 | 8.24 | 14.36 | 28.81 | 0.907 [0.891, 0.921] | 0.907 (205) |
| `spread_x0.5` | 31001 | 433 | 7.98 | 12.21 | 18.49 | 0.901 [0.888, 0.914] | 0.882 (211) |
| `spread_x0.5` | 31002 | 411 | 7.65 | 11.48 | 17.66 | 0.897 [0.880, 0.913] | 0.951 (204) |
| `spread_x0.5` | 31003 | 408 | 8.05 | 13.35 | 19.81 | 0.906 [0.890, 0.920] | 0.918 (208) |
| `noise_x3` | 31001 | 433 | 14.21 | 21.28 | 26.59 | 0.898 [0.889, 0.908] | 0.893 (214) |
| `noise_x3` | 31002 | 411 | 13.66 | 19.41 | 23.74 | 0.901 [0.888, 0.914] | 0.931 (204) |
| `noise_x3` | 31003 | 408 | 14.66 | 22.03 | 25.75 | 0.899 [0.888, 0.910] | 0.890 (209) |
| `intensity_x0.3` | 31001 | 433 | 9.45 | 17.57 | 24.15 | 0.898 [0.876, 0.919] | 0.909 (231) |
| `intensity_x0.3` | 31002 | 411 | 9.96 | 15.81 | 22.40 | 0.906 [0.887, 0.924] | 0.973 (185) |
| `intensity_x0.3` | 31003 | 408 | 10.03 | 19.91 | 23.83 | 0.905 [0.880, 0.929] | 0.921 (214) |
| `intensity_x3` | 31001 | 433 | 6.49 | 9.08 | 22.31 | 0.908 [0.898, 0.916] | 0.923 (156) |
| `intensity_x3` | 31002 | 411 | 6.67 | 9.43 | 20.91 | 0.903 [0.889, 0.915] | 0.915 (141) |
| `intensity_x3` | 31003 | 408 | 6.54 | 9.71 | 21.55 | 0.902 [0.894, 0.909] | 0.890 (136) |
| `unseen_sectors_low_ratings` | 31001 | 433 | 8.14 | 16.64 | 28.54 | 0.903 [0.883, 0.920] | 0.931 (233) |
| `unseen_sectors_low_ratings` | 31002 | 411 | 8.68 | 15.48 | 27.44 | 0.909 [0.889, 0.926] | 0.943 (210) |
| `unseen_sectors_low_ratings` | 31003 | 408 | 8.75 | 16.78 | 27.48 | 0.905 [0.888, 0.920] | 0.918 (195) |
| `short_history` | 31001 | 433 | 7.11 | 7.80 | 18.34 | 0.894 [0.872, 0.917] | 0.974 (38) |
| `short_history` | 31002 | 411 | 7.07 | 8.28 | 13.47 | 0.898 [0.867, 0.932] | 1.000 (30) |
| `short_history` | 31003 | 408 | 7.43 | 8.39 | 13.12 | 0.899 [0.873, 0.925] | 1.000 (30) |
| `short_history_control` | 31001 | 433 | 7.17 | 7.62 | 18.18 | 0.898 [0.871, 0.927] | 0.963 (27) |
| `short_history_control` | 31002 | 411 | 7.29 | 8.30 | 13.45 | 0.893 [0.869, 0.918] | 0.909 (22) |
| `short_history_control` | 31003 | 408 | 7.72 | 8.86 | 14.10 | 0.883 [0.865, 0.903] | 0.895 (19) |
| `universe_4000` | 31001 | 4089 | 6.87 | 12.13 | 23.60 | 0.903 [0.893, 0.910] | 0.899 (2026) |
| `universe_4000` | 31002 | 4005 | 6.87 | 12.07 | 24.17 | 0.903 [0.891, 0.913] | 0.901 (1987) |
| `universe_4000` | 31003 | 3987 | 6.88 | 12.50 | 25.52 | 0.902 [0.890, 0.911] | 0.905 (1922) |
| `curve_inverted` | 31001 | 433 | 7.95 | 12.77 | 23.06 | 0.905 [0.894, 0.916] | 0.882 (212) |
| `curve_inverted` | 31002 | 411 | 7.65 | 11.67 | 20.84 | 0.900 [0.886, 0.914] | 0.946 (204) |
| `curve_inverted` | 31003 | 408 | 8.12 | 13.67 | 22.32 | 0.907 [0.892, 0.921] | 0.903 (207) |
| `curve_level_4pct` | 31001 | 433 | 7.92 | 12.73 | 23.03 | 0.904 [0.893, 0.916] | 0.882 (212) |
| `curve_level_4pct` | 31002 | 411 | 7.66 | 11.64 | 20.83 | 0.898 [0.882, 0.913] | 0.946 (204) |
| `curve_level_4pct` | 31003 | 408 | 8.07 | 13.64 | 22.32 | 0.906 [0.890, 0.921] | 0.908 (207) |
| `curve_level_10pct` | 31001 | 433 | 7.98 | 12.80 | 23.06 | 0.905 [0.893, 0.916] | 0.887 (212) |
| `curve_level_10pct` | 31002 | 411 | 7.71 | 11.71 | 20.86 | 0.899 [0.884, 0.913] | 0.951 (203) |
| `curve_level_10pct` | 31003 | 408 | 8.15 | 13.69 | 22.35 | 0.906 [0.890, 0.921] | 0.904 (208) |
| `semiannual_30360` | 31001 | 433 | 8.02 | 12.84 | 23.07 | 0.905 [0.893, 0.916] | 0.877 (212) |
| `semiannual_30360` | 31002 | 411 | 7.73 | 11.74 | 20.86 | 0.898 [0.883, 0.912] | 0.946 (204) |
| `semiannual_30360` | 31003 | 408 | 8.15 | 13.72 | 22.34 | 0.905 [0.890, 0.920] | 0.908 (207) |
