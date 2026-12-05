# Validation results

Walk-forward backtest, statistical tests and benchmarks for the engine. Definitions are in
docs/methodology.md sections 6.1 (level index and rating bands), 13.3 (calibration ladder), 13.5
(volatility filter), 14 (backtest) and 15 (benchmarks). Every number below comes from

    uv run ivengine backtest --jobs 6 --out out/backtest

run on the commit that added this file, with the laptop on AC power and nothing else running.
The "Step 05b" columns come from the same command run on the Step 05b code (commit 1a8e663),
re-run for this comparison; it reproduced the published Step 05b figures exactly. The output is
deterministic: the same commit gives byte-identical metrics.json and CSV files for any `--jobs`.
The benchmark tables at the end are from the Step 05b bench run; Step 06b did not change the
performance-relevant code paths except the extended calibration window.

CI note: from Step 06 until commit efa6f58 the combined-coverage gate (95%) could not fail, because
its output went through `tee` without `pipefail`. Combined coverage was 97% on every merged commit
of Steps 06 and 07 and is 96% since efa6f58; it was below 95% (93%) only on two intermediate Step
07b commits, which were never merged, so no result above changes.

## Acceptance checks (Step 06b)

The criteria were set before the evaluation runs. No parameter was tuned on evaluation days.

| check | criterion | result |
| --- | --- | --- |
| every staleness group, 90%, baseline and calm, 5 seeds (60 checks, merged illiquid group included) | within 3 points of 0.90, or the day-bootstrap interval contains 0.90 | 57 of 60 met. The 3 failures are over-coverage of never-traded bonds in calm (0.955, 0.950, 0.970, n 89 to 101); no group under-covers. Not met in full; accepted as a conservative known limitation (finding 2). |
| overall coverage per level | no regression | baseline 90% 0.898 -> 0.900, calm 0.901 -> 0.902; every level in every scenario within 0.012 of its Step 05b value: met |
| hold-out MAE | no regression beyond noise | baseline -0.04 bp (paired DM p 0.78), credit_stress 7.79 -> 7.57 bp; but calm +0.12 bp (p < 0.001), liquidity_drought +0.39 bp (p < 0.001), downgrade_wave +0.16 bp (p < 0.001): not met; accepted as the documented trade-off of the band indices, kappa_band = 5 kept (finding 4) |

## Findings

1. **The illiquid groups are now calibrated.**
   - Baseline 90% coverage: >60 days 0.819 -> 0.932 and never traded 0.841 -> 0.915; merged
     illiquid group 0.828 -> 0.925.
   - Across 5 seeds the stale groups range 0.879 to 0.932 (>60) and 0.856 to 0.970 (never),
     against 0.800 to 0.879 and 0.841 to 0.920 before.
   - The calibration ladder (methodology 13.3) gives these bonds their own scores: in baseline
     110 of 117 >60-day hold-outs used ">60:extended" and 56 of 82 never-traded hold-outs used
     "never:extended". The pooled set is no longer used for them at 90%.
2. **Never-traded intervals are conservative in calm (3 of 5 seeds).**
   - The 250-day extended window reaches the start of the data. There every bond counts as
     never traded until its first print, and the fits use little history. Those scores are
     larger: the 90% score quantile of the never group is 2.56 on days 30 to 69 and 1.4 to 1.8
     later (calm, seed 20261206).
   - The result is over-coverage (0.95 to 0.97), never under-coverage. Censoring the start of
     the data for this group is listed as future work; it was not applied, because choosing it
     after these results would be tuning.
3. **Rating bands fixed most of the low-rating over-reaction.**
   - Fan chart 1's bond (11-year BBB) over the 60 days after the baseline credit jump: mean
     absolute price error 4.71 -> 1.63 points, mean spread error +86 -> +29 bp.
   - Fair MAE for BBB+ and below: baseline 32.6 -> 20.5 bp, credit_stress 42.6 -> 34.4 bp.
   - Hold-out MAE for BBB+ and below in credit_stress: 15.4 -> 12.4 bp.
   - On the 3x credit jump day, hold-out MAE is 49 bp (74 bp in Step 05b) and coverage 0.15
     (0.00).
4. **The band indices cost a little accuracy where every rating moves alike.**
   - In calm, liquidity_drought and downgrade_wave (no common jump), hold-out MAE rises by
     0.12, 0.39 and 0.16 bp (2%, 5% and 2.5%). Paired day-block bootstrap intervals exclude 0.
   - Each band index is estimated from a third of the day's prints, so it is noisier than the
     global index. kappa_band = kappa = 5 shrinks it toward the global return only partly, and
     the extra noise reaches every rolled observation.
   - liquidity_drought is hit hardest because its days have the fewest prints.
   - A stronger shrinkage (a larger kappa_band) or a band index applied only on days with a
     significant common move would reduce this cost, but either would be chosen after seeing
     these results, so neither was applied.
5. **Interval widths grew where coverage was too low.** The stale groups now use their own,
   wider quantiles: live 90% yield width in baseline 35.7 -> 36.9 bp and in calm 31.4 -> 34.1 bp.
   Hold-out widths for fresh bonds barely move (<=5 days: 24.6 -> 24.4 bp).
6. **Unchanged from Step 05b.**
   - Calibration at every report level in every scenario is within 0.012 of Step 05b.
   - hier beats last_spread significantly in all 7 scenarios.
   - The level index is the largest accuracy component (hold-out MAE 6.76 -> 8.65 bp without
     it). Without the volatility filter the full-horizon coverage is similar. Mondrian groups
     matter for fair-value coverage (0.913 without, 0.949 with).

## Step 05b vs Step 06b

### Step 05b vs Step 06b: 90% hold-out coverage by staleness group (hier, seed 20261206)

| scenario | group | n | Step 05b coverage [Wilson] | Step 06b coverage | Wilson 95% | day-bootstrap 95% | spread width bp, mean | calib_source counts (90%) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | <=5 | 3252 | 0.898 [0.888, 0.908] | 0.897 | [0.886, 0.907] | [0.885, 0.908] | 24.4 | <=5:3252 |
| baseline | 6-20 | 1111 | 0.903 [0.884, 0.919] | 0.901 | [0.882, 0.917] | [0.881, 0.919] | 34.0 | 6-20:1111 |
| baseline | 21-60 | 420 | 0.911 [0.880, 0.935] | 0.905 | [0.873, 0.929] | [0.874, 0.932] | 39.4 | 21-60:420 |
| baseline | >60 | 117 | 0.819 [0.739, 0.878] | 0.932 | [0.871, 0.965] | [0.882, 0.973] | 45.1 | >60:extended:110, illiquid:7 |
| baseline | never | 82 | 0.841 [0.747, 0.905] | 0.915 | [0.834, 0.958] | [0.852, 0.966] | 46.4 | never:26, never:extended:56 |
| baseline | illiquid (>60 and never) | 199 | 0.828 | 0.925 | [0.879, 0.954] | [0.886, 0.958] | 45.6 | >60:extended:110, illiquid:7, never:26, never:extended:56 |
| calm | <=5 | 3240 | 0.901 [0.890, 0.910] | 0.901 | [0.890, 0.910] | [0.890, 0.911] | 23.7 | <=5:3240 |
| calm | 6-20 | 1048 | 0.902 [0.882, 0.918] | 0.903 | [0.883, 0.919] | [0.884, 0.920] | 32.2 | 6-20:1048 |
| calm | 21-60 | 423 | 0.910 [0.879, 0.934] | 0.905 | [0.874, 0.930] | [0.876, 0.931] | 37.6 | 21-60:423 |
| calm | >60 | 125 | 0.872 [0.802, 0.920] | 0.896 | [0.830, 0.938] | [0.837, 0.946] | 39.1 | >60:2, >60:extended:115, illiquid:8 |
| calm | never | 89 | 0.888 [0.805, 0.938] | 0.955 | [0.890, 0.982] | [0.911, 0.989] | 41.2 | never:22, never:extended:67 |
| calm | illiquid (>60 and never) | 214 | 0.879 | 0.921 | [0.876, 0.950] | [0.883, 0.954] | 40.0 | >60:2, >60:extended:115, illiquid:8, never:22, never:extended:67 |
| credit_stress | <=5 | 3240 | 0.898 [0.887, 0.908] | 0.899 | [0.889, 0.909] | [0.878, 0.921] | 30.1 | <=5:3240 |
| credit_stress | 6-20 | 1046 | 0.904 [0.884, 0.920] | 0.904 | [0.885, 0.921] | [0.880, 0.928] | 42.3 | 6-20:1046 |
| credit_stress | 21-60 | 423 | 0.924 [0.895, 0.946] | 0.913 | [0.882, 0.936] | [0.880, 0.942] | 50.5 | 21-60:423 |
| credit_stress | >60 | 123 | 0.887 [0.819, 0.932] | 0.935 | [0.877, 0.967] | [0.896, 0.970] | 48.6 | >60:2, >60:extended:113, illiquid:8 |
| credit_stress | never | 89 | 0.910 [0.833, 0.954] | 0.955 | [0.890, 0.982] | [0.902, 1.000] | 49.1 | never:22, never:extended:67 |
| credit_stress | illiquid (>60 and never) | 212 | 0.897 | 0.943 | [0.904, 0.967] | [0.907, 0.975] | 48.8 | >60:2, >60:extended:113, illiquid:8, never:22, never:extended:67 |

### Step 05b vs Step 06b: 5 seeds, 90% coverage per staleness group (05b / 06b [06b day-bootstrap]; FAIL = more than 3 points from 0.90 and the interval excludes 0.90)

| scenario | seed | all 05b / 06b | <=5 | 6-20 | 21-60 | >60 | never | illiquid |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20261206 | 0.898 / 0.900 | 0.898 / 0.897 [0.885, 0.908] | 0.903 / 0.901 [0.881, 0.919] | 0.911 / 0.905 [0.874, 0.932] | 0.819 / 0.932 [0.882, 0.973] | 0.841 / 0.915 [0.852, 0.966] | 0.828 / 0.925 [0.886, 0.958] |
| baseline | 20261207 | 0.903 / 0.904 | 0.905 / 0.904 [0.887, 0.919] | 0.894 / 0.894 [0.866, 0.920] | 0.927 / 0.917 [0.881, 0.950] | 0.828 / 0.894 [0.811, 0.961] | 0.891 / 0.941 [0.894, 0.980] | 0.861 / 0.918 [0.868, 0.962] |
| baseline | 20261208 | 0.898 / 0.901 | 0.900 / 0.900 [0.876, 0.922] | 0.898 / 0.905 [0.876, 0.930] | 0.902 / 0.897 [0.863, 0.930] | 0.855 / 0.879 [0.827, 0.926] | 0.888 / 0.929 [0.876, 0.978] | 0.869 / 0.900 [0.866, 0.933] |
| baseline | 20261209 | 0.906 / 0.908 | 0.906 / 0.908 [0.892, 0.921] | 0.909 / 0.909 [0.890, 0.928] | 0.933 / 0.916 [0.889, 0.941] | 0.802 / 0.913 [0.853, 0.964] | 0.848 / 0.856 [0.792, 0.919] | 0.824 / 0.886 [0.842, 0.929] |
| baseline | 20261210 | 0.911 / 0.907 | 0.913 / 0.909 [0.893, 0.923] | 0.913 / 0.905 [0.881, 0.925] | 0.908 / 0.910 [0.882, 0.934] | 0.879 / 0.925 [0.875, 0.972] | 0.883 / 0.864 [0.798, 0.923] | 0.881 / 0.895 [0.851, 0.937] |
| calm | 20261206 | 0.901 / 0.902 | 0.901 / 0.901 [0.890, 0.911] | 0.902 / 0.903 [0.884, 0.920] | 0.910 / 0.905 [0.876, 0.931] | 0.872 / 0.896 [0.837, 0.946] | 0.888 / 0.955 [0.911, 0.989] FAIL | 0.879 / 0.921 [0.883, 0.954] |
| calm | 20261207 | 0.901 / 0.907 | 0.902 / 0.903 [0.890, 0.914] | 0.905 / 0.914 [0.893, 0.933] | 0.919 / 0.919 [0.889, 0.946] | 0.800 / 0.896 [0.835, 0.948] | 0.887 / 0.928 [0.876, 0.972] | 0.840 / 0.910 [0.870, 0.946] |
| calm | 20261208 | 0.898 / 0.902 | 0.905 / 0.904 [0.893, 0.915] | 0.896 / 0.897 [0.877, 0.915] | 0.888 / 0.890 [0.855, 0.922] | 0.843 / 0.917 [0.863, 0.969] | 0.871 / 0.950 [0.905, 0.989] FAIL | 0.856 / 0.933 [0.898, 0.965] |
| calm | 20261209 | 0.906 / 0.902 | 0.908 / 0.903 [0.890, 0.915] | 0.901 / 0.901 [0.882, 0.920] | 0.917 / 0.906 [0.878, 0.934] | 0.853 / 0.890 [0.833, 0.941] | 0.903 / 0.892 [0.815, 0.963] | 0.876 / 0.891 [0.841, 0.935] |
| calm | 20261210 | 0.902 / 0.908 | 0.906 / 0.910 [0.898, 0.921] | 0.894 / 0.902 [0.881, 0.921] | 0.908 / 0.901 [0.877, 0.924] | 0.856 / 0.897 [0.826, 0.962] | 0.920 / 0.970 [0.932, 1.000] FAIL | 0.888 / 0.934 [0.892, 0.970] |

### Step 05b vs Step 06b: overall coverage per level and MAE per scenario (hier, seed 20261206)

| scenario | hold-out MAE bp 05b / 06b | fair MAE bp 05b / 06b | 50% 05b / 06b | 80% 05b / 06b | 90% 05b / 06b | 95% 05b / 06b | 99% 05b / 06b | Kupiec p 90 05b / 06b | live 90% yield width mean bp 05b / 06b |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 6.77 / 6.76 | 8.87 / 7.89 | 0.505 / 0.502 | 0.798 / 0.799 | 0.898 / 0.900 | 0.951 / 0.952 | 0.988 / 0.991 | 0.588 / 0.932 | 35.7 / 36.9 |
| calm | 6.34 / 6.46 | 6.99 / 7.09 | 0.500 / 0.500 | 0.802 / 0.804 | 0.901 / 0.902 | 0.951 / 0.953 | 0.990 / 0.991 | 0.868 / 0.584 | 31.4 / 34.1 |
| rate_shock | 6.35 / 6.47 | 6.99 / 7.09 | 0.501 / 0.500 | 0.802 / 0.804 | 0.901 / 0.903 | 0.951 / 0.953 | 0.990 / 0.991 | 0.868 / 0.551 | 31.3 / 34.1 |
| credit_stress | 7.79 / 7.57 | 10.96 / 10.17 | 0.515 / 0.511 | 0.804 / 0.807 | 0.901 / 0.903 | 0.953 / 0.953 | 0.988 / 0.990 | 0.768 / 0.414 | 47.7 / 45.2 |
| liquidity_drought | 8.30 / 8.70 | 12.49 / 13.00 | 0.474 / 0.486 | 0.790 / 0.797 | 0.899 / 0.903 | 0.943 / 0.949 | 0.990 / 0.987 | 0.935 / 0.708 | 43.1 / 48.8 |
| dirty_data | 7.01 / 7.15 | 7.30 / 7.36 | 0.499 / 0.498 | 0.800 / 0.800 | 0.899 / 0.900 | 0.950 / 0.952 | 0.991 / 0.993 | 0.811 / 0.962 | 32.8 / 34.8 |
| downgrade_wave | 6.44 / 6.61 | 7.84 / 7.88 | 0.505 / 0.504 | 0.799 / 0.799 | 0.899 / 0.901 | 0.951 / 0.951 | 0.990 / 0.990 | 0.762 / 0.823 | 33.1 / 35.9 |

### Step 05b vs Step 06b: MAE by rating band (hier, seed 20261206)

| target | scenario | band | n | MAE bp 05b | MAE bp 06b |
| --- | --- | --- | --- | --- | --- |
| hold-out | credit_stress | AAA to AA- | 4168 | 7.37 | 7.30 |
| hold-out | credit_stress | A+ to A- | 621 | 9.10 | 8.30 |
| hold-out | credit_stress | BBB+ and below | 132 | 15.43 | 12.41 |
| hold-out | baseline | AAA to AA- | 4209 | 6.51 | 6.55 |
| hold-out | baseline | A+ to A- | 617 | 7.59 | 7.22 |
| hold-out | baseline | BBB+ and below | 156 | 10.73 | 10.84 |
| fair | credit_stress | AAA to AA- | 53874 | 8.00 | 7.95 |
| fair | credit_stress | A+ to A- | 9523 | 9.94 | 9.11 |
| fair | credit_stress | BBB+ and below | 5359 | 42.58 | 34.36 |
| fair | baseline | AAA to AA- | 53591 | 6.64 | 6.66 |
| fair | baseline | A+ to A- | 9806 | 8.10 | 7.71 |
| fair | baseline | BBB+ and below | 5359 | 32.58 | 20.53 |

### Paired accuracy test, Step 06b minus Step 05b code (hier, seed 20261206; day-block bootstrap 95% and Diebold-Mariano on daily MAE)

| scenario | target | n | difference bp [bootstrap 95%] | DM stat | DM p |
| --- | --- | --- | --- | --- | --- |
| calm | hold-out | 4925 | +0.123 [+0.066, +0.180] | +4.20 | 0.000 |
| calm | fair | 68756 | +0.103 [+0.036, +0.182] | +2.99 | 0.003 |
| liquidity_drought | hold-out | 1341 | +0.394 [+0.215, +0.565] | +4.52 | 0.000 |
| liquidity_drought | fair | 68756 | +0.512 [+0.350, +0.694] | +5.88 | 0.000 |
| downgrade_wave | hold-out | 4926 | +0.161 [+0.109, +0.221] | +5.54 | 0.000 |
| downgrade_wave | fair | 68756 | +0.039 [-0.044, +0.125] | +0.93 | 0.350 |
| baseline | hold-out | 4975 | -0.041 [-0.195, +0.084] | -0.28 | 0.781 |
| baseline | fair | 68756 | -0.975 [-1.413, -0.574] | -4.78 | 0.000 |

## Tables (Step 06b)

### Scenarios (seed 20261206, hier, evaluation days 70-259)

| scenario | hold-out MAE bp | fair MAE bp | n | 90% cov | Wilson 95% | day-bootstrap 95% | Kupiec p | day-clustered p | hold-out 90% spread width bp, mean / median | live 90% yield width bp, mean / median | fair 90% cov |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 6.76 | 7.89 | 4982 | 0.900 | [0.891, 0.908] | [0.888, 0.910] | 0.932 | 0.950 | 28.6 / 25.7 | 36.9 / 36.7 | 0.949 |
| calm | 6.46 | 7.09 | 4925 | 0.902 | [0.894, 0.910] | [0.894, 0.910] | 0.584 | 0.568 | 27.4 / 25.0 | 34.1 / 34.1 | 0.945 |
| rate_shock | 6.47 | 7.09 | 4925 | 0.903 | [0.894, 0.911] | [0.894, 0.910] | 0.551 | 0.544 | 27.4 / 25.0 | 34.1 / 34.0 | 0.945 |
| credit_stress | 7.57 | 10.17 | 4921 | 0.903 | [0.895, 0.911] | [0.883, 0.923] | 0.414 | 0.718 | 35.2 / 26.2 | 45.2 / 36.5 | 0.944 |
| liquidity_drought | 8.70 | 13.00 | 1341 | 0.903 | [0.886, 0.918] | [0.884, 0.921] | 0.708 | 0.747 | 36.8 / 34.4 | 48.8 / 46.5 | 0.909 |
| dirty_data | 7.15 | 7.36 | 4860 | 0.900 | [0.891, 0.908] | [0.892, 0.909] | 0.962 | 0.963 | 29.4 / 27.3 | 34.8 / 33.5 | 0.938 |
| downgrade_wave | 6.61 | 7.88 | 4927 | 0.901 | [0.892, 0.909] | [0.890, 0.912] | 0.823 | 0.860 | 28.0 / 25.9 | 35.9 / 35.4 | 0.929 |

### Without the level index and without the volatility filter (hier)

| scenario | MAE bp: full / no level index | 90% cov: full / no level index | live 90% yield width mean bp: full / no level index | 90% cov / Kupiec p, no vol filter |
| --- | --- | --- | --- | --- |
| baseline | 6.76 / 8.65 | 0.900 / 0.905 | 36.9 / 66.4 | 0.899 / 0.821 |
| rate_shock | 6.47 / 6.89 | 0.903 / 0.903 | 34.1 / 38.0 | 0.899 / 0.906 |
| credit_stress | 7.57 / 16.89 | 0.903 / 0.915 | 45.2 / 234.6 | 0.906 / 0.149 |

### Hold-out coverage per level (hier)

| scenario | level | n | coverage | Wilson 95% | day-bootstrap 95% | day-clustered p | spread width bp, mean / median | Winkler bp, mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 0.50 | 4982 | 0.502 | [0.489, 0.516] | [0.484, 0.521] | 0.801 | 10.6 / 9.7 | 22.0 |
| baseline | 0.80 | 4982 | 0.799 | [0.788, 0.810] | [0.785, 0.813] | 0.943 | 21.4 / 19.2 | 31.9 |
| baseline | 0.90 | 4982 | 0.900 | [0.891, 0.908] | [0.888, 0.910] | 0.950 | 28.6 / 25.7 | 39.2 |
| baseline | 0.95 | 4982 | 0.952 | [0.946, 0.958] | [0.944, 0.960] | 0.544 | 36.0 / 31.8 | 47.0 |
| baseline | 0.99 | 4982 | 0.991 | [0.988, 0.993] | [0.988, 0.993] | 0.548 | 55.0 / 48.8 | 69.5 |
| calm | 0.50 | 4925 | 0.500 | [0.486, 0.514] | [0.486, 0.516] | 0.967 | 10.4 / 9.5 | 21.0 |
| calm | 0.80 | 4925 | 0.804 | [0.793, 0.815] | [0.794, 0.814] | 0.409 | 20.6 / 18.6 | 30.1 |
| calm | 0.90 | 4925 | 0.902 | [0.894, 0.910] | [0.894, 0.910] | 0.568 | 27.4 / 25.0 | 36.8 |
| calm | 0.95 | 4925 | 0.953 | [0.947, 0.958] | [0.947, 0.959] | 0.355 | 34.6 / 31.3 | 43.8 |
| calm | 0.99 | 4925 | 0.991 | [0.988, 0.993] | [0.987, 0.994] | 0.681 | 49.2 / 44.4 | 64.7 |
| rate_shock | 0.50 | 4925 | 0.500 | [0.486, 0.514] | [0.485, 0.515] | 0.989 | 10.4 / 9.5 | 21.0 |
| rate_shock | 0.80 | 4925 | 0.804 | [0.793, 0.815] | [0.794, 0.814] | 0.402 | 20.6 / 18.6 | 30.1 |
| rate_shock | 0.90 | 4925 | 0.903 | [0.894, 0.911] | [0.894, 0.910] | 0.544 | 27.4 / 25.0 | 36.9 |
| rate_shock | 0.95 | 4925 | 0.953 | [0.947, 0.958] | [0.947, 0.959] | 0.355 | 34.7 / 31.3 | 43.9 |
| rate_shock | 0.99 | 4925 | 0.991 | [0.988, 0.993] | [0.988, 0.993] | 0.673 | 49.3 / 44.4 | 65.4 |
| credit_stress | 0.50 | 4921 | 0.511 | [0.497, 0.525] | [0.475, 0.549] | 0.523 | 12.6 / 9.6 | 24.9 |
| credit_stress | 0.80 | 4921 | 0.807 | [0.796, 0.818] | [0.778, 0.837] | 0.604 | 25.7 / 18.9 | 38.2 |
| credit_stress | 0.90 | 4921 | 0.903 | [0.895, 0.911] | [0.883, 0.923] | 0.718 | 35.2 / 26.2 | 49.3 |
| credit_stress | 0.95 | 4921 | 0.953 | [0.947, 0.959] | [0.941, 0.964] | 0.557 | 46.0 / 34.3 | 62.6 |
| credit_stress | 0.99 | 4921 | 0.990 | [0.986, 0.992] | [0.980, 0.996] | 0.929 | 99.8 / 56.0 | 139.2 |
| liquidity_drought | 0.50 | 1341 | 0.486 | [0.460, 0.513] | [0.458, 0.515] | 0.362 | 14.2 / 13.9 | 27.8 |
| liquidity_drought | 0.80 | 1341 | 0.797 | [0.775, 0.818] | [0.771, 0.822] | 0.825 | 27.3 / 26.1 | 39.7 |
| liquidity_drought | 0.90 | 1341 | 0.903 | [0.886, 0.918] | [0.884, 0.921] | 0.747 | 36.8 / 34.4 | 47.8 |
| liquidity_drought | 0.95 | 1341 | 0.949 | [0.935, 0.959] | [0.936, 0.960] | 0.812 | 46.9 / 43.9 | 56.5 |
| liquidity_drought | 0.99 | 1341 | 0.987 | [0.980, 0.992] | [0.980, 0.993] | 0.417 | 63.4 / 60.8 | 72.3 |
| dirty_data | 0.50 | 4860 | 0.498 | [0.484, 0.512] | [0.483, 0.513] | 0.759 | 11.2 / 10.3 | 23.5 |
| dirty_data | 0.80 | 4860 | 0.800 | [0.788, 0.811] | [0.788, 0.811] | 0.944 | 21.9 / 20.3 | 34.7 |
| dirty_data | 0.90 | 4860 | 0.900 | [0.891, 0.908] | [0.892, 0.909] | 0.963 | 29.4 / 27.3 | 44.5 |
| dirty_data | 0.95 | 4860 | 0.952 | [0.946, 0.958] | [0.945, 0.959] | 0.510 | 38.4 / 35.4 | 56.4 |
| dirty_data | 0.99 | 4860 | 0.993 | [0.990, 0.995] | [0.990, 0.995] | 0.062 | 82.0 / 79.3 | 108.6 |
| downgrade_wave | 0.50 | 4927 | 0.504 | [0.490, 0.518] | [0.491, 0.519] | 0.528 | 10.8 / 9.7 | 21.5 |
| downgrade_wave | 0.80 | 4927 | 0.799 | [0.788, 0.810] | [0.788, 0.812] | 0.905 | 20.7 / 18.6 | 30.8 |
| downgrade_wave | 0.90 | 4927 | 0.901 | [0.892, 0.909] | [0.890, 0.912] | 0.860 | 28.0 / 25.9 | 37.8 |
| downgrade_wave | 0.95 | 4927 | 0.951 | [0.945, 0.957] | [0.943, 0.959] | 0.748 | 34.6 / 31.8 | 44.9 |
| downgrade_wave | 0.99 | 4927 | 0.990 | [0.987, 0.993] | [0.986, 0.994] | 0.895 | 52.6 / 50.1 | 64.3 |

### Flag counts (hier, live bond-days)

| scenario | flag: count |
| --- | --- |
| baseline | RATING_EXTRAPOLATED:202, NEVER_TRADED:18205, STALE:19118, SPARSE_BUCKET:1642, GROUP_POOLED:2302 |
| calm | RATING_EXTRAPOLATED:190, NEVER_TRADED:18506, STALE:19622, SPARSE_BUCKET:781, GROUP_POOLED:3218 |
| rate_shock | RATING_EXTRAPOLATED:190, NEVER_TRADED:18506, STALE:19622, SPARSE_BUCKET:781, GROUP_POOLED:3218 |
| credit_stress | RATING_EXTRAPOLATED:307, NEVER_TRADED:18506, STALE:19699, SPARSE_BUCKET:796, GROUP_POOLED:3218 |
| liquidity_drought | RATING_EXTRAPOLATED:985, NEVER_TRADED:33474, STALE:21963, SPARSE_BUCKET:5678, GROUP_POOLED:7360 |
| dirty_data | RATING_EXTRAPOLATED:190, NEVER_TRADED:18540, STALE:19778, SPARSE_BUCKET:817, GROUP_POOLED:1654 |
| downgrade_wave | RATING_EXTRAPOLATED:190, NEVER_TRADED:18489, STALE:19337, SPARSE_BUCKET:1558, GROUP_POOLED:1033 |

### Accuracy tests: hier minus baseline (negative favours hier; Newey-West, 190 days)

| scenario | target | baseline | MAE hier bp | MAE baseline bp | diff bp | day-block bootstrap 95% | DM stat | DM p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | holdout | matrix | 6.76 | 20.45 | -13.68 | [-17.83, -10.65] | -8.32 | 8.9e-17 |
| baseline | holdout | last_spread | 6.76 | 10.54 | -3.77 | [-6.09, -1.91] | -3.75 | 1.8e-04 |
| baseline | holdout | last_price | 6.76 | 14.47 | -7.70 | [-9.86, -5.80] | -7.80 | 6.2e-15 |
| baseline | fair | matrix | 7.89 | 27.99 | -20.10 | [-23.44, -17.57] | -13.91 | 5.1e-44 |
| baseline | fair | last_spread | 7.89 | 21.86 | -13.97 | [-17.45, -10.79] | -8.37 | 5.5e-17 |
| baseline | fair | last_price | 7.89 | 29.15 | -21.26 | [-24.95, -18.04] | -12.64 | 1.3e-36 |
| calm | holdout | matrix | 6.46 | 16.13 | -9.67 | [-10.35, -9.04] | -29.61 | 1.3e-192 |
| calm | holdout | last_spread | 6.46 | 7.83 | -1.37 | [-1.68, -1.09] | -9.09 | 9.8e-20 |
| calm | holdout | last_price | 6.46 | 11.21 | -4.74 | [-5.42, -4.12] | -14.11 | 3.2e-45 |
| calm | fair | matrix | 7.09 | 24.20 | -17.10 | [-17.49, -16.69] | -92.20 | 0.0e+00 |
| calm | fair | last_spread | 7.09 | 15.16 | -8.07 | [-8.54, -7.64] | -37.62 | 1.1e-309 |
| calm | fair | last_price | 7.09 | 22.09 | -14.99 | [-16.47, -13.68] | -21.81 | 2.0e-105 |
| rate_shock | holdout | matrix | 6.47 | 16.13 | -9.67 | [-10.35, -9.03] | -29.61 | 1.1e-192 |
| rate_shock | holdout | last_spread | 6.47 | 7.84 | -1.37 | [-1.68, -1.09] | -9.08 | 1.1e-19 |
| rate_shock | holdout | last_price | 6.47 | 18.19 | -11.72 | [-16.56, -7.53] | -5.20 | 2.0e-07 |
| rate_shock | fair | matrix | 7.09 | 24.20 | -17.10 | [-17.49, -16.69] | -91.96 | 0.0e+00 |
| rate_shock | fair | last_spread | 7.09 | 15.17 | -8.07 | [-8.54, -7.64] | -37.58 | 4.0e-309 |
| rate_shock | fair | last_price | 7.09 | 37.15 | -30.06 | [-36.24, -24.40] | -10.79 | 3.9e-27 |
| credit_stress | holdout | matrix | 7.57 | 33.62 | -26.05 | [-43.41, -12.88] | -3.63 | 2.8e-04 |
| credit_stress | holdout | last_spread | 7.57 | 18.39 | -10.82 | [-17.75, -5.20] | -3.61 | 3.0e-04 |
| credit_stress | holdout | last_price | 7.57 | 20.89 | -13.32 | [-19.49, -8.29] | -4.93 | 8.0e-07 |
| credit_stress | fair | matrix | 10.17 | 45.15 | -34.98 | [-50.91, -22.00] | -4.92 | 8.5e-07 |
| credit_stress | fair | last_spread | 10.17 | 43.47 | -33.30 | [-47.52, -20.42] | -4.93 | 8.3e-07 |
| credit_stress | fair | last_price | 10.17 | 46.54 | -36.37 | [-49.81, -24.45] | -5.90 | 3.6e-09 |
| liquidity_drought | holdout | matrix | 8.70 | 15.53 | -6.83 | [-7.89, -5.82] | -13.81 | 2.3e-43 |
| liquidity_drought | holdout | last_spread | 8.70 | 10.22 | -1.52 | [-2.31, -0.77] | -4.31 | 1.6e-05 |
| liquidity_drought | holdout | last_price | 8.70 | 16.61 | -7.91 | [-11.48, -5.42] | -4.96 | 7.1e-07 |
| liquidity_drought | fair | matrix | 13.00 | 29.28 | -16.28 | [-17.17, -15.40] | -37.93 | 0.0e+00 |
| liquidity_drought | fair | last_spread | 13.00 | 24.34 | -11.35 | [-12.47, -10.34] | -22.12 | 1.9e-108 |
| liquidity_drought | fair | last_price | 13.00 | 31.77 | -18.77 | [-20.45, -17.28] | -24.66 | 2.6e-134 |
| dirty_data | holdout | matrix | 7.15 | 16.48 | -9.33 | [-10.04, -8.70] | -27.54 | 5.5e-167 |
| dirty_data | holdout | last_spread | 7.15 | 8.45 | -1.29 | [-1.62, -1.01] | -8.72 | 2.8e-18 |
| dirty_data | holdout | last_price | 7.15 | 11.86 | -4.70 | [-5.41, -4.06] | -13.55 | 7.6e-42 |
| dirty_data | fair | matrix | 7.36 | 24.32 | -16.97 | [-17.38, -16.56] | -87.98 | 0.0e+00 |
| dirty_data | fair | last_spread | 7.36 | 15.49 | -8.13 | [-8.57, -7.73] | -41.21 | 0.0e+00 |
| dirty_data | fair | last_price | 7.36 | 22.32 | -14.97 | [-16.44, -13.65] | -21.82 | 1.5e-105 |
| downgrade_wave | holdout | matrix | 6.61 | 16.43 | -9.81 | [-10.48, -9.14] | -29.89 | 2.7e-196 |
| downgrade_wave | holdout | last_spread | 6.61 | 8.34 | -1.72 | [-2.07, -1.39] | -10.13 | 4.2e-24 |
| downgrade_wave | holdout | last_price | 6.61 | 12.18 | -5.57 | [-7.74, -4.15] | -6.81 | 9.6e-12 |
| downgrade_wave | fair | matrix | 7.88 | 24.43 | -16.56 | [-17.22, -15.91] | -51.38 | 0.0e+00 |
| downgrade_wave | fair | last_spread | 7.88 | 17.00 | -9.13 | [-9.84, -8.44] | -27.60 | 1.2e-167 |
| downgrade_wave | fair | last_price | 7.88 | 22.13 | -14.25 | [-15.51, -13.08] | -24.05 | 7.6e-128 |

### Interval tests (hier, hold-outs)

| scenario | variant | level | n | misses | miss rate | Kupiec p | day-clustered stat | day-clustered p | Christoffersen ind LR | ind p | cc p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | full | 0.5 | 4982 | 2479 | 0.4976 | 0.734 | 0.25 | 0.801 | 0.37 | 0.543 | 0.785 |
| baseline | full | 0.8 | 4982 | 999 | 0.2005 | 0.927 | -0.07 | 0.943 | 1.88 | 0.170 | 0.388 |
| baseline | full | 0.9 | 4982 | 500 | 0.1004 | 0.932 | -0.06 | 0.950 | 3.80 | 0.051 | 0.149 |
| baseline | full | 0.95 | 4982 | 237 | 0.0476 | 0.428 | 0.61 | 0.544 | 1.95 | 0.162 | 0.275 |
| baseline | full | 0.99 | 4982 | 46 | 0.0092 | 0.582 | 0.60 | 0.548 | 0.86 | 0.354 | 0.560 |
| calm | full | 0.5 | 4925 | 2461 | 0.4997 | 0.966 | 0.04 | 0.967 | 1.57 | 0.210 | 0.455 |
| calm | full | 0.8 | 4925 | 965 | 0.1959 | 0.475 | 0.82 | 0.409 | 0.38 | 0.535 | 0.639 |
| calm | full | 0.9 | 4925 | 481 | 0.0977 | 0.584 | 0.57 | 0.568 | 0.03 | 0.873 | 0.850 |
| calm | full | 0.95 | 4925 | 232 | 0.0471 | 0.347 | 0.93 | 0.355 | 0.11 | 0.738 | 0.608 |
| calm | full | 0.99 | 4925 | 46 | 0.0093 | 0.638 | 0.41 | 0.681 | 0.87 | 0.352 | 0.580 |
| rate_shock | full | 0.5 | 4925 | 2462 | 0.4999 | 0.989 | 0.01 | 0.989 | 1.30 | 0.254 | 0.522 |
| rate_shock | full | 0.8 | 4925 | 965 | 0.1959 | 0.475 | 0.84 | 0.402 | 0.28 | 0.596 | 0.673 |
| rate_shock | full | 0.9 | 4925 | 480 | 0.0975 | 0.551 | 0.61 | 0.544 | 0.09 | 0.771 | 0.802 |
| rate_shock | full | 0.95 | 4925 | 232 | 0.0471 | 0.347 | 0.93 | 0.355 | 0.11 | 0.738 | 0.608 |
| rate_shock | full | 0.99 | 4925 | 46 | 0.0093 | 0.638 | 0.42 | 0.673 | 0.87 | 0.352 | 0.580 |
| credit_stress | full | 0.5 | 4921 | 2406 | 0.4889 | 0.120 | 0.64 | 0.523 | 17.08 | 3.6e-05 | 5.9e-05 |
| credit_stress | full | 0.8 | 4921 | 948 | 0.1926 | 0.195 | 0.52 | 0.604 | 10.71 | 0.001 | 0.002 |
| credit_stress | full | 0.9 | 4921 | 475 | 0.0965 | 0.414 | 0.36 | 0.718 | 16.10 | 6.0e-05 | 2.3e-04 |
| credit_stress | full | 0.95 | 4921 | 229 | 0.0465 | 0.259 | 0.59 | 0.557 | 20.08 | 7.4e-06 | 2.3e-05 |
| credit_stress | full | 0.99 | 4921 | 51 | 0.0104 | 0.799 | -0.09 | 0.929 | 80.69 | 2.6e-19 | 2.9e-18 |
| liquidity_drought | full | 0.5 | 1341 | 689 | 0.5138 | 0.312 | -0.91 | 0.362 | 2.43 | 0.119 | 0.178 |
| liquidity_drought | full | 0.8 | 1341 | 272 | 0.2028 | 0.796 | -0.22 | 0.825 | 0.11 | 0.737 | 0.914 |
| liquidity_drought | full | 0.9 | 1341 | 130 | 0.0969 | 0.708 | 0.32 | 0.747 | 0.18 | 0.670 | 0.851 |
| liquidity_drought | full | 0.95 | 1341 | 69 | 0.0515 | 0.808 | -0.24 | 0.812 | 2.77 | 0.096 | 0.243 |
| liquidity_drought | full | 0.99 | 1341 | 17 | 0.0127 | 0.344 | -0.81 | 0.417 | 0.44 | 0.509 | 0.514 |
| dirty_data | full | 0.5 | 4860 | 2441 | 0.5023 | 0.752 | -0.31 | 0.759 | 1.28 | 0.258 | 0.501 |
| dirty_data | full | 0.8 | 4860 | 974 | 0.2004 | 0.943 | -0.07 | 0.944 | 0.92 | 0.338 | 0.630 |
| dirty_data | full | 0.9 | 4860 | 485 | 0.0998 | 0.962 | 0.05 | 0.963 | 0.51 | 0.476 | 0.775 |
| dirty_data | full | 0.95 | 4860 | 232 | 0.0477 | 0.466 | 0.66 | 0.510 | 0.35 | 0.554 | 0.643 |
| dirty_data | full | 0.99 | 4860 | 36 | 0.0074 | 0.057 | 1.87 | 0.062 | 0.54 | 0.463 | 0.125 |
| downgrade_wave | full | 0.5 | 4927 | 2442 | 0.4956 | 0.540 | 0.63 | 0.528 | 1.97 | 0.161 | 0.310 |
| downgrade_wave | full | 0.8 | 4927 | 989 | 0.2007 | 0.898 | -0.12 | 0.905 | 0.00 | 0.960 | 0.991 |
| downgrade_wave | full | 0.9 | 4927 | 488 | 0.0990 | 0.823 | 0.18 | 0.860 | 0.79 | 0.374 | 0.657 |
| downgrade_wave | full | 0.95 | 4927 | 240 | 0.0487 | 0.677 | 0.32 | 0.748 | 0.01 | 0.925 | 0.913 |
| downgrade_wave | full | 0.99 | 4927 | 48 | 0.0097 | 0.855 | 0.13 | 0.895 | 0.94 | 0.331 | 0.613 |
| baseline | no_level_index | 0.5 | 4972 | 2346 | 0.4718 | 7.1e-05 | 0.98 | 0.327 | 86.04 | 1.8e-20 | 7.8e-23 |
| baseline | no_level_index | 0.8 | 4972 | 931 | 0.1872 | 0.023 | 0.63 | 0.527 | 81.11 | 2.1e-19 | 1.9e-19 |
| baseline | no_level_index | 0.9 | 4972 | 472 | 0.0949 | 0.230 | 0.38 | 0.703 | 66.11 | 4.3e-16 | 2.1e-15 |
| baseline | no_level_index | 0.95 | 4972 | 254 | 0.0511 | 0.726 | -0.12 | 0.908 | 63.59 | 1.5e-15 | 1.5e-14 |
| baseline | no_level_index | 0.99 | 4972 | 66 | 0.0133 | 0.027 | -0.63 | 0.530 | 123.26 | 1.2e-28 | 1.5e-28 |
| baseline | no_issuer | 0.5 | 4982 | 2470 | 0.4958 | 0.552 | 0.45 | 0.649 | 0.03 | 0.858 | 0.824 |
| baseline | no_issuer | 0.8 | 4982 | 963 | 0.1933 | 0.235 | 0.86 | 0.390 | 0.79 | 0.375 | 0.333 |
| baseline | no_issuer | 0.9 | 4982 | 460 | 0.0923 | 0.068 | 1.39 | 0.165 | 0.07 | 0.798 | 0.183 |
| baseline | no_issuer | 0.95 | 4982 | 225 | 0.0452 | 0.111 | 1.30 | 0.195 | 1.44 | 0.231 | 0.137 |
| baseline | no_issuer | 0.99 | 4982 | 49 | 0.0098 | 0.907 | 0.09 | 0.927 | 0.97 | 0.324 | 0.610 |
| baseline | no_residual | 0.5 | 4982 | 2468 | 0.4954 | 0.515 | 0.51 | 0.609 | 2.64 | 0.104 | 0.216 |
| baseline | no_residual | 0.8 | 4982 | 986 | 0.1979 | 0.712 | 0.29 | 0.773 | 3.07 | 0.080 | 0.201 |
| baseline | no_residual | 0.9 | 4982 | 477 | 0.0957 | 0.314 | 0.80 | 0.421 | 1.77 | 0.183 | 0.248 |
| baseline | no_residual | 0.95 | 4982 | 234 | 0.0470 | 0.322 | 0.82 | 0.412 | 1.46 | 0.227 | 0.295 |
| baseline | no_residual | 0.99 | 4982 | 41 | 0.0082 | 0.195 | 1.39 | 0.163 | 0.68 | 0.409 | 0.307 |
| baseline | no_vol_filter | 0.5 | 4982 | 2474 | 0.4966 | 0.630 | 0.40 | 0.692 | 0.52 | 0.472 | 0.687 |
| baseline | no_vol_filter | 0.8 | 4982 | 998 | 0.2003 | 0.955 | -0.05 | 0.961 | 0.50 | 0.479 | 0.777 |
| baseline | no_vol_filter | 0.9 | 4982 | 503 | 0.1010 | 0.821 | -0.16 | 0.870 | 1.22 | 0.269 | 0.529 |
| baseline | no_vol_filter | 0.95 | 4982 | 234 | 0.0470 | 0.322 | 0.72 | 0.474 | 0.84 | 0.359 | 0.402 |
| baseline | no_vol_filter | 0.99 | 4982 | 43 | 0.0086 | 0.320 | 1.19 | 0.235 | 0.75 | 0.387 | 0.419 |
| baseline | no_mondrian | 0.5 | 4982 | 2459 | 0.4936 | 0.365 | 0.69 | 0.489 | 0.29 | 0.588 | 0.573 |
| baseline | no_mondrian | 0.8 | 4982 | 986 | 0.1979 | 0.712 | 0.29 | 0.770 | 1.73 | 0.189 | 0.394 |
| baseline | no_mondrian | 0.9 | 4982 | 481 | 0.0965 | 0.414 | 0.59 | 0.552 | 2.29 | 0.130 | 0.228 |
| baseline | no_mondrian | 0.95 | 4982 | 243 | 0.0488 | 0.691 | 0.32 | 0.746 | 0.00 | 0.965 | 0.923 |
| baseline | no_mondrian | 0.99 | 4982 | 48 | 0.0096 | 0.794 | 0.25 | 0.803 | 0.48 | 0.489 | 0.761 |
| baseline | no_aci | 0.5 | 4982 | 2466 | 0.4950 | 0.479 | 0.53 | 0.594 | 0.60 | 0.440 | 0.577 |
| baseline | no_aci | 0.8 | 4982 | 1005 | 0.2017 | 0.761 | -0.24 | 0.808 | 1.55 | 0.214 | 0.441 |
| baseline | no_aci | 0.9 | 4982 | 503 | 0.1010 | 0.821 | -0.17 | 0.868 | 3.99 | 0.046 | 0.132 |
| baseline | no_aci | 0.95 | 4982 | 248 | 0.0498 | 0.943 | 0.05 | 0.957 | 1.10 | 0.293 | 0.574 |
| baseline | no_aci | 0.99 | 4982 | 48 | 0.0096 | 0.794 | 0.27 | 0.790 | 0.93 | 0.334 | 0.606 |
| rate_shock | no_vol_filter | 0.5 | 4925 | 2480 | 0.5036 | 0.618 | -0.47 | 0.640 | 1.17 | 0.280 | 0.493 |
| rate_shock | no_vol_filter | 0.8 | 4925 | 994 | 0.2018 | 0.749 | -0.37 | 0.708 | 0.42 | 0.517 | 0.770 |
| rate_shock | no_vol_filter | 0.9 | 4925 | 495 | 0.1005 | 0.906 | -0.13 | 0.898 | 0.00 | 0.970 | 0.992 |
| rate_shock | no_vol_filter | 0.95 | 4925 | 251 | 0.0510 | 0.757 | -0.28 | 0.777 | 0.00 | 0.952 | 0.951 |
| rate_shock | no_vol_filter | 0.99 | 4925 | 47 | 0.0095 | 0.745 | 0.27 | 0.784 | 0.91 | 0.341 | 0.603 |
| rate_shock | no_level_index | 0.5 | 4924 | 2456 | 0.4988 | 0.864 | 0.12 | 0.902 | 1.47 | 0.226 | 0.473 |
| rate_shock | no_level_index | 0.8 | 4924 | 972 | 0.1974 | 0.648 | 0.29 | 0.770 | 6.66 | 0.010 | 0.032 |
| rate_shock | no_level_index | 0.9 | 4924 | 478 | 0.0971 | 0.492 | 0.56 | 0.579 | 4.55 | 0.033 | 0.081 |
| rate_shock | no_level_index | 0.95 | 4924 | 235 | 0.0477 | 0.461 | 0.59 | 0.554 | 2.01 | 0.156 | 0.279 |
| rate_shock | no_level_index | 0.99 | 4924 | 43 | 0.0087 | 0.361 | 0.90 | 0.366 | 3.57 | 0.059 | 0.111 |
| credit_stress | no_vol_filter | 0.5 | 4921 | 2405 | 0.4887 | 0.114 | 0.83 | 0.409 | 7.01 | 0.008 | 0.009 |
| credit_stress | no_vol_filter | 0.8 | 4921 | 931 | 0.1892 | 0.056 | 0.79 | 0.430 | 17.33 | 3.1e-05 | 2.8e-05 |
| credit_stress | no_vol_filter | 0.9 | 4921 | 462 | 0.0939 | 0.149 | 0.51 | 0.608 | 21.25 | 4.0e-06 | 8.6e-06 |
| credit_stress | no_vol_filter | 0.95 | 4921 | 234 | 0.0476 | 0.427 | 0.25 | 0.802 | 46.51 | 9.1e-12 | 5.8e-11 |
| credit_stress | no_vol_filter | 0.99 | 4921 | 54 | 0.0110 | 0.499 | -0.21 | 0.836 | 76.75 | 1.9e-18 | 1.7e-17 |
| credit_stress | no_level_index | 0.5 | 4879 | 2284 | 0.4681 | 8.4e-06 | 0.84 | 0.398 | 274.77 | 1.0e-61 | 1.1e-64 |
| credit_stress | no_level_index | 0.8 | 4879 | 897 | 0.1838 | 0.004 | 0.75 | 0.456 | 91.45 | 1.1e-21 | 2.4e-22 |
| credit_stress | no_level_index | 0.9 | 4879 | 415 | 0.0851 | 3.7e-04 | 1.19 | 0.234 | 59.87 | 1.0e-14 | 1.8e-16 |
| credit_stress | no_level_index | 0.95 | 4879 | 208 | 0.0426 | 0.016 | 0.87 | 0.386 | 80.58 | 2.8e-19 | 1.7e-19 |
| credit_stress | no_level_index | 0.99 | 4879 | 54 | 0.0111 | 0.461 | -0.19 | 0.851 | 174.80 | 6.6e-40 | 8.4e-39 |

### Robustness: 5 seeds (20261206 to 20261210)

| scenario | metric | mean | sd | min | max |
| --- | --- | --- | --- | --- | --- |
| baseline | mae_holdout_bp | 7.6682 | 0.5980 | 6.7647 | 8.3878 |
| baseline | mae_fair_bp | 8.6811 | 0.8714 | 7.8922 | 9.7871 |
| baseline | cov50 | 0.5065 | 0.0074 | 0.4953 | 0.5121 |
| baseline | cov80 | 0.8061 | 0.0060 | 0.7995 | 0.8130 |
| baseline | cov90 | 0.9040 | 0.0036 | 0.8996 | 0.9081 |
| baseline | cov90_dk_p | 0.5982 | 0.3397 | 0.1907 | 0.9496 |
| baseline | holdout_width90_spread_bp_mean | 32.9348 | 2.8055 | 28.6318 | 36.2515 |
| baseline | winkler90_bp_mean | 44.1697 | 3.2271 | 39.2237 | 48.0615 |
| baseline | cov95 | 0.9525 | 0.0039 | 0.9464 | 0.9569 |
| baseline | cov99 | 0.9914 | 0.0010 | 0.9901 | 0.9925 |
| baseline | fair_cov90 | 0.9422 | 0.0077 | 0.9304 | 0.9493 |
| baseline | live_width90_yield_bp_mean | 41.2506 | 3.5087 | 36.9499 | 44.6639 |
| baseline | live_width90_yield_bp_median | 39.2447 | 2.0476 | 36.7030 | 41.7422 |
| baseline | kupiec_p90 | 0.4668 | 0.3854 | 0.0639 | 0.9323 |
| baseline | mae_diff_vs_last_spread_bp | -4.5036 | 0.6934 | -5.3902 | -3.7714 |
| baseline | mae_diff_vs_matrix_bp | -15.0126 | 1.1570 | -16.7562 | -13.6842 |
| calm | mae_holdout_bp | 7.2299 | 0.5698 | 6.4604 | 7.9845 |
| calm | mae_fair_bp | 7.8577 | 0.5381 | 7.0948 | 8.4096 |
| calm | cov50 | 0.5048 | 0.0070 | 0.4956 | 0.5127 |
| calm | cov80 | 0.8052 | 0.0028 | 0.8013 | 0.8082 |
| calm | cov90 | 0.9043 | 0.0028 | 0.9022 | 0.9077 |
| calm | cov90_dk_p | 0.4359 | 0.2494 | 0.1369 | 0.6457 |
| calm | holdout_width90_spread_bp_mean | 30.6770 | 2.5201 | 27.3964 | 34.1535 |
| calm | winkler90_bp_mean | 40.9964 | 3.0804 | 36.7576 | 45.1335 |
| calm | cov95 | 0.9526 | 0.0019 | 0.9510 | 0.9557 |
| calm | cov99 | 0.9913 | 0.0006 | 0.9907 | 0.9918 |
| calm | fair_cov90 | 0.9421 | 0.0085 | 0.9294 | 0.9496 |
| calm | live_width90_yield_bp_mean | 37.6943 | 3.0422 | 34.0912 | 40.2946 |
| calm | live_width90_yield_bp_median | 36.8624 | 2.7123 | 33.9191 | 39.9188 |
| calm | kupiec_p90 | 0.4139 | 0.2718 | 0.0993 | 0.6436 |
| calm | mae_diff_vs_last_spread_bp | -1.0244 | 0.2116 | -1.3657 | -0.8763 |
| calm | mae_diff_vs_matrix_bp | -9.9085 | 0.7106 | -11.1439 | -9.3261 |

### Per seed (hier)

| scenario | seed | hold-out MAE bp | 90% cov | Wilson 95% | day-bootstrap 95% | Kupiec p | day-clustered p | live 90% yield width mean bp |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20261206 | 6.76 | 0.900 | [0.891, 0.908] | [0.888, 0.910] | 0.932 | 0.950 | 36.9 |
| baseline | 20261207 | 7.62 | 0.904 | [0.894, 0.913] | [0.887, 0.920] | 0.412 | 0.642 | 44.0 |
| baseline | 20261208 | 7.97 | 0.901 | [0.891, 0.910] | [0.879, 0.921] | 0.789 | 0.896 | 44.7 |
| baseline | 20261209 | 7.60 | 0.908 | [0.899, 0.916] | [0.896, 0.919] | 0.064 | 0.191 | 38.1 |
| baseline | 20261210 | 8.39 | 0.907 | [0.898, 0.916] | [0.891, 0.919] | 0.138 | 0.313 | 42.5 |
| calm | 20261206 | 6.46 | 0.902 | [0.894, 0.910] | [0.894, 0.910] | 0.584 | 0.568 | 34.1 |
| calm | 20261207 | 6.99 | 0.907 | [0.898, 0.915] | [0.896, 0.916] | 0.136 | 0.194 | 39.7 |
| calm | 20261208 | 7.51 | 0.902 | [0.892, 0.911] | [0.893, 0.912] | 0.644 | 0.635 | 40.3 |
| calm | 20261209 | 7.20 | 0.902 | [0.893, 0.910] | [0.892, 0.911] | 0.608 | 0.646 | 34.7 |
| calm | 20261210 | 7.98 | 0.908 | [0.898, 0.916] | [0.897, 0.917] | 0.099 | 0.137 | 39.7 |

### Ablations (baseline, seed 20261206, hier)

| variant | hold-out MAE bp | fair MAE bp | 50% | 80% | 90% | 95% | 99% | 90% day-bootstrap | Kupiec p 90 | hold-out 90% spread width mean bp | live 90% yield width mean bp | Winkler 90 mean bp | fair 90% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| full | 6.76 | 7.89 | 0.502 | 0.799 | 0.900 | 0.952 | 0.991 | [0.888, 0.910] | 0.932 | 28.6 | 36.9 | 39.2 | 0.949 |
| no_level_index | 8.65 | 11.99 | 0.528 | 0.813 | 0.905 | 0.949 | 0.987 | [0.877, 0.930] | 0.230 | 46.0 | 66.4 | 61.7 | 0.948 |
| no_issuer | 7.48 | 9.15 | 0.504 | 0.807 | 0.908 | 0.955 | 0.990 | [0.896, 0.917] | 0.068 | 32.6 | 42.8 | 43.3 | 0.942 |
| no_residual | 7.81 | 8.56 | 0.505 | 0.802 | 0.904 | 0.953 | 0.992 | [0.893, 0.914] | 0.314 | 33.8 | 40.2 | 44.6 | 0.943 |
| no_vol_filter | 6.76 | 7.89 | 0.503 | 0.800 | 0.899 | 0.953 | 0.991 | [0.887, 0.909] | 0.821 | 28.5 | 36.7 | 39.1 | 0.948 |
| no_mondrian | 6.76 | 7.89 | 0.506 | 0.802 | 0.903 | 0.951 | 0.990 | [0.891, 0.914] | 0.414 | 28.9 | 31.6 | 39.7 | 0.913 |
| no_aci | 6.76 | 7.89 | 0.505 | 0.798 | 0.899 | 0.950 | 0.990 | [0.888, 0.910] | 0.821 | 28.6 | 36.5 | 39.2 | 0.948 |

### Calibration curve, baseline (hold-out coverage; n = 4982)

| nominal | hier | hier Wilson | hier day-bootstrap | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.053 | [0.047, 0.060] | [0.047, 0.060] | 0.055 | 0.050 | 0.056 | 0.060 |
| 0.10 | 0.105 | [0.097, 0.114] | [0.097, 0.112] | 0.108 | 0.100 | 0.106 | 0.115 |
| 0.15 | 0.154 | [0.144, 0.164] | [0.144, 0.165] | 0.161 | 0.151 | 0.157 | 0.170 |
| 0.20 | 0.203 | [0.192, 0.215] | [0.191, 0.215] | 0.215 | 0.201 | 0.213 | 0.236 |
| 0.25 | 0.253 | [0.241, 0.265] | [0.239, 0.267] | 0.269 | 0.253 | 0.268 | 0.292 |
| 0.30 | 0.302 | [0.290, 0.315] | [0.285, 0.320] | 0.318 | 0.304 | 0.322 | 0.344 |
| 0.35 | 0.353 | [0.340, 0.366] | [0.335, 0.370] | 0.369 | 0.353 | 0.375 | 0.401 |
| 0.40 | 0.405 | [0.392, 0.419] | [0.388, 0.422] | 0.420 | 0.402 | 0.423 | 0.451 |
| 0.45 | 0.456 | [0.442, 0.470] | [0.438, 0.473] | 0.470 | 0.453 | 0.475 | 0.499 |
| 0.50 | 0.502 | [0.489, 0.516] | [0.484, 0.521] | 0.517 | 0.505 | 0.525 | 0.554 |
| 0.55 | 0.551 | [0.537, 0.565] | [0.533, 0.569] | 0.565 | 0.558 | 0.577 | 0.614 |
| 0.60 | 0.601 | [0.587, 0.615] | [0.584, 0.618] | 0.609 | 0.612 | 0.624 | 0.669 |
| 0.65 | 0.652 | [0.639, 0.665] | [0.635, 0.669] | 0.656 | 0.658 | 0.676 | 0.723 |
| 0.70 | 0.702 | [0.689, 0.714] | [0.685, 0.717] | 0.705 | 0.707 | 0.724 | 0.770 |
| 0.75 | 0.749 | [0.736, 0.761] | [0.734, 0.763] | 0.752 | 0.755 | 0.775 | 0.825 |
| 0.80 | 0.799 | [0.788, 0.810] | [0.785, 0.813] | 0.801 | 0.809 | 0.822 | 0.871 |
| 0.85 | 0.849 | [0.839, 0.859] | [0.836, 0.862] | 0.851 | 0.852 | 0.875 | 0.916 |
| 0.90 | 0.900 | [0.891, 0.908] | [0.888, 0.910] | 0.902 | 0.898 | 0.920 | 0.949 |
| 0.95 | 0.952 | [0.946, 0.958] | [0.944, 0.960] | 0.950 | 0.951 | 0.961 | 0.979 |
| 0.99 | 0.991 | [0.988, 0.993] | [0.988, 0.993] | 0.987 | 0.988 | 0.992 | 0.995 |

### Calibration curve, calm (hold-out coverage; n = 4925)

| nominal | hier | hier Wilson | hier day-bootstrap | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.051 | [0.045, 0.057] | [0.045, 0.057] | 0.053 | 0.051 | 0.054 | 0.055 |
| 0.10 | 0.103 | [0.095, 0.112] | [0.093, 0.112] | 0.100 | 0.101 | 0.104 | 0.110 |
| 0.15 | 0.151 | [0.141, 0.161] | [0.141, 0.159] | 0.149 | 0.150 | 0.153 | 0.167 |
| 0.20 | 0.202 | [0.191, 0.213] | [0.192, 0.211] | 0.197 | 0.202 | 0.201 | 0.221 |
| 0.25 | 0.250 | [0.238, 0.263] | [0.238, 0.262] | 0.248 | 0.251 | 0.255 | 0.277 |
| 0.30 | 0.302 | [0.289, 0.315] | [0.290, 0.314] | 0.299 | 0.300 | 0.304 | 0.335 |
| 0.35 | 0.348 | [0.335, 0.362] | [0.336, 0.361] | 0.351 | 0.352 | 0.351 | 0.388 |
| 0.40 | 0.399 | [0.385, 0.413] | [0.386, 0.412] | 0.404 | 0.402 | 0.401 | 0.439 |
| 0.45 | 0.451 | [0.437, 0.465] | [0.437, 0.465] | 0.453 | 0.452 | 0.449 | 0.490 |
| 0.50 | 0.500 | [0.486, 0.514] | [0.486, 0.516] | 0.508 | 0.502 | 0.498 | 0.546 |
| 0.55 | 0.551 | [0.537, 0.565] | [0.537, 0.565] | 0.558 | 0.555 | 0.544 | 0.603 |
| 0.60 | 0.598 | [0.585, 0.612] | [0.584, 0.613] | 0.609 | 0.607 | 0.595 | 0.658 |
| 0.65 | 0.652 | [0.639, 0.666] | [0.637, 0.667] | 0.662 | 0.655 | 0.641 | 0.715 |
| 0.70 | 0.703 | [0.690, 0.715] | [0.690, 0.716] | 0.708 | 0.704 | 0.694 | 0.763 |
| 0.75 | 0.751 | [0.739, 0.763] | [0.739, 0.763] | 0.759 | 0.755 | 0.745 | 0.805 |
| 0.80 | 0.804 | [0.793, 0.815] | [0.794, 0.814] | 0.809 | 0.808 | 0.797 | 0.854 |
| 0.85 | 0.853 | [0.843, 0.863] | [0.844, 0.862] | 0.858 | 0.854 | 0.851 | 0.899 |
| 0.90 | 0.902 | [0.894, 0.910] | [0.894, 0.910] | 0.905 | 0.901 | 0.902 | 0.945 |
| 0.95 | 0.953 | [0.947, 0.958] | [0.947, 0.959] | 0.954 | 0.952 | 0.952 | 0.978 |
| 0.99 | 0.991 | [0.988, 0.993] | [0.987, 0.994] | 0.992 | 0.991 | 0.991 | 0.997 |

### Calibration curve, credit_stress (hold-out coverage; n = 4921)

| nominal | hier | hier Wilson | hier day-bootstrap | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.053 | [0.047, 0.059] | [0.047, 0.059] | 0.055 | 0.059 | 0.062 | 0.061 |
| 0.10 | 0.108 | [0.099, 0.117] | [0.096, 0.120] | 0.110 | 0.109 | 0.117 | 0.118 |
| 0.15 | 0.160 | [0.150, 0.171] | [0.145, 0.176] | 0.168 | 0.166 | 0.169 | 0.178 |
| 0.20 | 0.207 | [0.196, 0.219] | [0.189, 0.227] | 0.220 | 0.221 | 0.219 | 0.234 |
| 0.25 | 0.258 | [0.246, 0.270] | [0.235, 0.283] | 0.275 | 0.271 | 0.269 | 0.290 |
| 0.30 | 0.306 | [0.294, 0.319] | [0.283, 0.331] | 0.322 | 0.320 | 0.316 | 0.353 |
| 0.35 | 0.355 | [0.342, 0.369] | [0.328, 0.385] | 0.370 | 0.367 | 0.365 | 0.408 |
| 0.40 | 0.408 | [0.394, 0.422] | [0.379, 0.439] | 0.416 | 0.415 | 0.417 | 0.457 |
| 0.45 | 0.460 | [0.447, 0.474] | [0.427, 0.497] | 0.465 | 0.464 | 0.464 | 0.510 |
| 0.50 | 0.511 | [0.497, 0.525] | [0.475, 0.549] | 0.514 | 0.508 | 0.521 | 0.563 |
| 0.55 | 0.561 | [0.547, 0.575] | [0.525, 0.598] | 0.562 | 0.558 | 0.569 | 0.617 |
| 0.60 | 0.610 | [0.596, 0.624] | [0.573, 0.648] | 0.610 | 0.609 | 0.622 | 0.671 |
| 0.65 | 0.660 | [0.646, 0.673] | [0.624, 0.697] | 0.660 | 0.656 | 0.679 | 0.726 |
| 0.70 | 0.709 | [0.697, 0.722] | [0.675, 0.745] | 0.707 | 0.704 | 0.734 | 0.772 |
| 0.75 | 0.758 | [0.746, 0.770] | [0.726, 0.792] | 0.759 | 0.752 | 0.784 | 0.814 |
| 0.80 | 0.807 | [0.796, 0.818] | [0.778, 0.837] | 0.804 | 0.802 | 0.835 | 0.860 |
| 0.85 | 0.851 | [0.841, 0.861] | [0.825, 0.876] | 0.852 | 0.849 | 0.884 | 0.903 |
| 0.90 | 0.903 | [0.895, 0.911] | [0.883, 0.923] | 0.901 | 0.899 | 0.926 | 0.944 |
| 0.95 | 0.953 | [0.947, 0.959] | [0.941, 0.964] | 0.953 | 0.952 | 0.963 | 0.975 |
| 0.99 | 0.990 | [0.986, 0.992] | [0.980, 0.996] | 0.990 | 0.989 | 0.990 | 0.992 |

### 90% coverage around the credit_stress event, scenario credit_stress (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 0.722 | 0.833 | 0.778 | 0.897 | 0.934 | 0.905 | 8.0 | 6.7 | 8.0 | 0.97 |
| -1 | 0.969 | 0.812 | 0.969 | 0.903 | 0.891 | 0.911 | 5.8 | 9.8 | 5.8 | 0.97 |
| 0 | 0.154 | 0.000 | 0.154 | 0.819 | 0.791 | 0.827 | 49.1 | 231.5 | 49.1 | 0.97 |
| 1 | 0.700 | 0.903 | 0.333 | 0.793 | 0.786 | 0.758 | 35.0 | 219.8 | 35.0 | 2.23 |
| 2 | 0.864 | 1.000 | 0.591 | 0.802 | 0.803 | 0.743 | 20.3 | 141.0 | 20.3 | 2.46 |
| 3 | 0.967 | 1.000 | 0.600 | 0.807 | 0.807 | 0.707 | 21.5 | 122.1 | 21.5 | 2.45 |
| 4 | 0.963 | 1.000 | 0.667 | 0.803 | 0.811 | 0.672 | 20.9 | 116.8 | 20.9 | 2.44 |
| 5 | 0.969 | 1.000 | 0.781 | 0.828 | 0.831 | 0.678 | 17.2 | 109.6 | 17.2 | 2.42 |
| 7 | 0.950 | 1.000 | 0.800 | 0.838 | 0.849 | 0.669 | 14.4 | 88.3 | 14.4 | 2.32 |
| 10 | 1.000 | 1.000 | 0.967 | 0.934 | 0.989 | 0.747 | 10.8 | 43.0 | 10.8 | 2.20 |
| 15 | 1.000 | 1.000 | 1.000 | 0.986 | 1.000 | 0.922 | 8.0 | 24.3 | 8.0 | 1.94 |
| 20 | 1.000 | 1.000 | 0.960 | 1.000 | 1.000 | 0.970 | 7.9 | 10.3 | 7.9 | 1.75 |
| 30 | 1.000 | 1.000 | 1.000 | 0.992 | 1.000 | 0.976 | 6.1 | 13.1 | 6.1 | 1.39 |
| 40 | 0.960 | 1.000 | 0.960 | 0.969 | 1.000 | 0.976 | 6.5 | 12.7 | 6.5 | 1.16 |

### 90% coverage around the credit_stress event, scenario baseline (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 1.000 | 0.964 | 1.000 | 0.905 | 0.923 | 0.912 | 5.7 | 5.2 | 5.7 | 0.96 |
| -1 | 1.000 | 0.920 | 1.000 | 0.927 | 0.919 | 0.927 | 4.5 | 8.6 | 4.5 | 0.93 |
| 0 | 0.357 | 0.000 | 0.393 | 0.859 | 0.810 | 0.863 | 17.9 | 70.8 | 17.9 | 0.92 |
| 1 | 0.794 | 0.606 | 0.765 | 0.850 | 0.784 | 0.850 | 9.5 | 50.9 | 9.5 | 1.09 |
| 2 | 0.864 | 0.955 | 0.727 | 0.854 | 0.780 | 0.842 | 10.3 | 38.4 | 10.3 | 1.12 |
| 3 | 0.923 | 1.000 | 0.923 | 0.862 | 0.792 | 0.850 | 8.3 | 49.2 | 8.3 | 1.14 |
| 4 | 0.885 | 1.000 | 0.885 | 0.859 | 0.805 | 0.848 | 8.9 | 33.1 | 8.9 | 1.13 |
| 5 | 0.897 | 1.000 | 0.828 | 0.848 | 0.810 | 0.830 | 9.8 | 32.8 | 9.8 | 1.13 |
| 7 | 1.000 | 1.000 | 1.000 | 0.856 | 0.816 | 0.830 | 6.1 | 19.3 | 6.1 | 1.14 |
| 10 | 0.964 | 1.000 | 0.964 | 0.924 | 0.951 | 0.892 | 7.3 | 11.4 | 7.3 | 1.13 |
| 15 | 0.966 | 1.000 | 0.966 | 0.965 | 1.000 | 0.951 | 4.2 | 7.4 | 4.2 | 1.06 |
| 20 | 0.889 | 0.963 | 0.852 | 0.929 | 0.996 | 0.921 | 8.9 | 11.9 | 8.9 | 1.03 |
| 30 | 0.850 | 1.000 | 0.850 | 0.914 | 0.993 | 0.914 | 6.9 | 7.5 | 6.9 | 0.99 |
| 40 | 0.893 | 1.000 | 0.929 | 0.905 | 1.000 | 0.923 | 7.5 | 6.3 | 7.5 | 0.95 |

### 90% coverage around the rate_shock event, scenario baseline (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 1.000 | 0.885 | 1.000 | 0.878 | 0.882 | 0.882 | 6.0 | 6.8 | 6.0 | 0.96 |
| -1 | 0.920 | 0.920 | 0.920 | 0.886 | 0.864 | 0.894 | 6.2 | 5.8 | 6.2 | 0.97 |
| 0 | 0.880 | 0.880 | 0.880 | 0.892 | 0.866 | 0.899 | 7.4 | 7.3 | 7.4 | 0.98 |
| 1 | 0.818 | 0.773 | 0.818 | 0.880 | 0.853 | 0.888 | 8.2 | 7.8 | 8.2 | 0.99 |
| 2 | 0.905 | 0.952 | 0.905 | 0.888 | 0.859 | 0.888 | 4.8 | 6.0 | 4.8 | 0.98 |
| 3 | 0.967 | 0.967 | 1.000 | 0.900 | 0.873 | 0.904 | 6.1 | 6.0 | 6.1 | 0.97 |
| 4 | 0.857 | 0.857 | 0.857 | 0.897 | 0.866 | 0.900 | 7.2 | 7.4 | 7.2 | 0.98 |
| 5 | 0.957 | 0.913 | 0.957 | 0.891 | 0.868 | 0.895 | 5.8 | 6.0 | 5.8 | 0.98 |
| 7 | 0.778 | 0.889 | 0.778 | 0.887 | 0.887 | 0.891 | 8.1 | 7.0 | 8.1 | 0.98 |
| 10 | 0.885 | 0.923 | 0.885 | 0.888 | 0.903 | 0.892 | 8.3 | 6.2 | 8.3 | 0.98 |
| 15 | 0.967 | 0.933 | 0.967 | 0.902 | 0.917 | 0.906 | 4.4 | 7.3 | 4.4 | 0.98 |
| 20 | 0.957 | 1.000 | 0.957 | 0.912 | 0.916 | 0.932 | 6.0 | 6.6 | 6.0 | 1.00 |
| 30 | 0.958 | 0.917 | 0.958 | 0.890 | 0.890 | 0.882 | 5.0 | 5.2 | 5.0 | 1.02 |
| 40 | 0.875 | 0.938 | 0.875 | 0.918 | 0.903 | 0.918 | 6.5 | 6.1 | 6.5 | 0.94 |

### 90% coverage around the rate_shock event, scenario rate_shock (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 0.968 | 0.871 | 0.968 | 0.915 | 0.899 | 0.911 | 6.1 | 7.3 | 6.1 | 1.03 |
| -1 | 0.900 | 0.950 | 0.900 | 0.912 | 0.855 | 0.905 | 6.6 | 5.1 | 6.6 | 1.05 |
| 0 | 0.938 | 0.938 | 0.938 | 0.917 | 0.868 | 0.909 | 6.8 | 7.3 | 6.8 | 1.05 |
| 1 | 0.929 | 0.929 | 0.893 | 0.922 | 0.873 | 0.910 | 5.3 | 6.4 | 5.3 | 1.04 |
| 2 | 0.909 | 0.909 | 0.909 | 0.927 | 0.882 | 0.920 | 6.6 | 7.3 | 6.6 | 1.02 |
| 3 | 1.000 | 0.957 | 1.000 | 0.930 | 0.879 | 0.922 | 5.2 | 5.6 | 5.2 | 1.01 |
| 4 | 0.966 | 0.966 | 0.966 | 0.935 | 0.881 | 0.927 | 5.4 | 5.5 | 5.4 | 1.00 |
| 5 | 0.905 | 0.857 | 0.905 | 0.928 | 0.880 | 0.920 | 7.1 | 6.5 | 7.1 | 1.00 |
| 7 | 0.857 | 0.929 | 0.857 | 0.931 | 0.923 | 0.927 | 7.5 | 6.4 | 7.5 | 0.99 |
| 10 | 0.895 | 0.895 | 0.895 | 0.931 | 0.927 | 0.931 | 6.6 | 6.5 | 6.6 | 0.98 |
| 15 | 0.903 | 0.839 | 0.903 | 0.924 | 0.916 | 0.935 | 5.7 | 7.1 | 5.7 | 0.95 |
| 20 | 0.833 | 1.000 | 0.833 | 0.910 | 0.886 | 0.922 | 5.7 | 6.3 | 5.7 | 0.95 |
| 30 | 1.000 | 0.957 | 0.957 | 0.889 | 0.908 | 0.897 | 3.6 | 6.0 | 3.6 | 1.03 |
| 40 | 0.870 | 0.957 | 0.870 | 0.886 | 0.927 | 0.890 | 6.3 | 4.7 | 6.3 | 0.98 |

### Rating actions (hier hold-outs by business days since the issuer's last action)

| scenario | since action bd | n | 90% coverage | Wilson | MAE bp |
| --- | --- | --- | --- | --- | --- |
| baseline | 0-5 | 8 | 0.500 | [0.215, 0.785] | 17.78 |
| baseline | 6-20 | 22 | 0.955 | [0.782, 0.992] | 8.66 |
| baseline | 21-60 | 81 | 0.840 | [0.745, 0.904] | 8.39 |
| baseline | none within 60 | 4871 | 0.901 | [0.892, 0.909] | 6.71 |
| downgrade_wave | 0-5 | 33 | 0.424 | [0.272, 0.592] | 16.38 |
| downgrade_wave | 6-20 | 77 | 0.753 | [0.646, 0.836] | 10.42 |
| downgrade_wave | 21-60 | 262 | 0.885 | [0.841, 0.919] | 7.39 |
| downgrade_wave | none within 60 | 4555 | 0.908 | [0.899, 0.916] | 6.43 |

### Hold-out MAE (bp) by group, baseline

| group | n | hier | last_spread | last_price | matrix |
| --- | --- | --- | --- | --- | --- |
| all | 4982 | 6.76 | 10.54 | 14.47 | 20.45 |
| <=5 | 3252 | 5.88 | 6.70 | 8.76 | 17.24 |
| 6-20 | 1111 | 7.93 | 13.16 | 19.70 | 24.63 |
| 21-60 | 420 | 8.96 | 21.47 | 33.04 | 26.62 |
| >60 | 117 | 10.29 | 44.28 | 50.80 | 45.93 |
| never | 82 | 9.96 | 23.09 | 23.09 | 23.09 |
| illiquid (>60 and never) | 199 | 10.15 | 35.55 | 39.38 | 36.52 |
| AAA | 1949 | 6.00 | 8.02 | 11.50 | 17.97 |
| AA | 2260 | 7.02 | 11.03 | 14.85 | 20.52 |
| A | 617 | 7.22 | 13.21 | 16.54 | 21.08 |
| BBB | 147 | 9.76 | 23.19 | 37.18 | 36.10 |
| BB and below | 9 | 28.50 | 43.58 | 48.30 | 242.14 |
| AAA to AA- | 4209 | 6.55 | 9.63 | 13.30 | 19.34 |
| A+ to A- | 617 | 7.22 | 13.21 | 16.54 | 21.08 |
| BBB+ and below | 156 | 10.84 | 24.37 | 37.82 | 47.99 |

### Hold-out 90% coverage by group, baseline (hier)

| group | n | days | no interval | coverage | Wilson 95% | day-bootstrap 95% | spread width bp, mean / median | Winkler bp, mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all | 4982 | 190 | 0 | 0.900 | [0.891, 0.908] | [0.888, 0.910] | 28.6 / 25.7 | 39.2 |
| <=5 | 3252 | 190 | 0 | 0.897 | [0.886, 0.907] | [0.885, 0.908] | 24.4 / 24.0 | 34.3 |
| 6-20 | 1111 | 190 | 0 | 0.901 | [0.882, 0.917] | [0.881, 0.919] | 34.0 / 33.3 | 46.2 |
| 21-60 | 420 | 166 | 0 | 0.905 | [0.873, 0.929] | [0.874, 0.932] | 39.4 / 39.5 | 51.4 |
| >60 | 117 | 88 | 0 | 0.932 | [0.871, 0.965] | [0.882, 0.973] | 45.1 / 41.4 | 51.8 |
| never | 82 | 63 | 0 | 0.915 | [0.834, 0.958] | [0.852, 0.966] | 46.4 / 44.0 | 60.2 |
| illiquid (>60 and never) | 199 | 123 | 0 | 0.925 | [0.879, 0.954] | [0.886, 0.958] | 45.6 / 42.5 | 55.2 |
| AAA | 1949 | 190 | 0 | 0.918 | [0.905, 0.930] | [0.905, 0.932] | 27.0 / 24.8 | 36.0 |
| AA | 2260 | 190 | 0 | 0.893 | [0.879, 0.905] | [0.876, 0.908] | 29.1 / 26.2 | 40.4 |
| A | 617 | 190 | 0 | 0.887 | [0.859, 0.909] | [0.864, 0.908] | 29.3 / 25.7 | 39.7 |
| BBB | 147 | 116 | 0 | 0.837 | [0.769, 0.888] | [0.765, 0.902] | 37.2 / 35.1 | 54.8 |
| BB and below | 9 | 9 | 0 | 0.444 | [0.189, 0.733] | [0.125, 0.778] | 84.6 / 60.3 | 155.2 |
| AAA to AA- | 4209 | 190 | 0 | 0.905 | [0.895, 0.913] | [0.892, 0.916] | 28.1 / 25.5 | 38.4 |
| A+ to A- | 617 | 190 | 0 | 0.887 | [0.859, 0.909] | [0.864, 0.908] | 29.3 / 25.7 | 39.7 |
| BBB+ and below | 156 | 118 | 0 | 0.814 | [0.746, 0.867] | [0.742, 0.884] | 39.9 / 35.7 | 60.6 |

### Fair-value coverage and widths at 90%, baseline (all live bond-days)

| method | n | fair coverage | Wilson 95% | day-bootstrap 95% | spread width bp, mean / median | yield width bp, mean / median | price width pts, mean / median |
| --- | --- | --- | --- | --- | --- | --- | --- |
| hier | 68756 | 0.949 | [0.947, 0.951] | [0.941, 0.956] | 37.7 / 37.5 | 36.9 / 36.7 | 1.19 / 0.99 |
| matrix | 68756 | 0.918 | [0.916, 0.921] | [0.903, 0.935] | 148.0 / 111.1 | 145.2 / 109.1 | 4.74 / 3.27 |
| last_spread | 68756 | 0.908 | [0.906, 0.910] | [0.894, 0.919] | 90.0 / 63.7 | 88.2 / 62.5 | 2.77 / 1.73 |
| last_price | 68756 | 0.909 | [0.906, 0.911] | [0.891, 0.925] | 113.3 / 98.2 | 111.1 / 96.3 | 3.55 / 2.40 |

### Environment

| field | value |
| --- | --- |
| blas | scipy-openblas |
| blas_version | 0.3.34.237.2 |
| cpu_model | 12th Gen Intel(R) Core(TM) i7-12650H |
| lapack | scipy-openblas |
| lapack_version | 0.3.34.237.2 |
| logical_cores | 16 |
| machine | AMD64 |
| numpy | 2.5.5 |
| os | Windows-11-10.0.26300-SP0 |
| pandas | 3.1.2 |
| python | 3.12.13 |
| ram_gb | 15.7 |
| scipy | 1.18.1 |

### bondmath throughput

| bonds | op | p50 ms | p95 ms | p99 ms | bonds/s (p50) | scalar loop bonds/s | speedup |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1000 | clean_price | 0.302 | 0.494 | 0.689 | 3.32e+06 | 9.89e+04 | 34.0 |
| 1000 | risk | 0.411 | 0.489 | 0.537 | 2.43e+06 | 5.58e+04 | 38.0 |
| 1000 | yield | 2.420 | 2.996 | 3.020 | 4.13e+05 | 2.86e+04 | 14.8 |
| 1000 | flow build (once) | 144.2 |  |  | 6.94e+03 |  |  |
| 10000 | clean_price | 5.690 | 6.260 | 6.352 | 1.76e+06 | 9.28e+04 | 18.8 |
| 10000 | risk | 9.833 | 11.169 | 12.615 | 1.02e+06 | 5.24e+04 | 19.7 |
| 10000 | yield | 46.481 | 48.142 | 48.191 | 2.15e+05 | 2.47e+04 | 7.1 |
| 10000 | flow build (once) | 1374.4 |  |  | 7.28e+03 |  |  |
| 100000 | clean_price | 77.898 | 79.421 | 79.456 | 1.28e+06 |  |  |
| 100000 | risk | 129.393 | 137.991 | 138.886 | 7.73e+05 |  |  |
| 100000 | yield | 563.251 | 669.825 | 684.406 | 1.78e+05 |  |  |
| 100000 | flow build (once) | 14279.2 |  |  | 7e+03 |  |  |

### Engine latency, Step 05b bench run (horizon 120 business days), with Step 05 p50

| live bonds | timing | unit | n | p50 | p95 | p99 | Step 05 p50 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 390 | value cold | s | 3 | 2.05 | 2.06 | 2.07 | 3.50 |
| 390 | value cold, no intervals | s | 3 | 0.59 | 0.59 | 0.59 | 1.01 |
| 390 | value warm | ms | 20 | 9.1 | 9.9 | 10.2 | 13.9 |
| 390 | value incremental | ms | 20 | 12.9 | 14.4 | 14.5 | 22.5 |
| 390 | holdout per day | ms | 20 | 17.7 | 19.2 | 19.7 | 29.6 |
| 1767 | value cold | s | 1 | 3.83 | 3.83 | 3.83 | 5.99 |
| 1767 | value cold, no intervals | s | 1 | 1.19 | 1.19 | 1.19 | 1.81 |
| 1767 | value warm | ms | 10 | 39.8 | 43.3 | 44.0 | 55.5 |
| 1767 | value incremental | ms | 20 | 46.0 | 50.5 | 54.8 | 75.6 |
| 1767 | holdout per day | ms | 20 | 38.5 | 42.3 | 44.3 | 61.4 |
| 9259 | value cold | s | 1 | 17.09 | 17.09 | 17.09 | 25.11 |
| 9259 | value cold, no intervals | s | 1 | 5.66 | 5.66 | 5.66 | 8.82 |
| 9259 | value warm | ms | 10 | 189.5 | 319.5 | 392.1 | 246.3 |
| 9259 | value incremental | ms | 20 | 236.9 | 278.4 | 426.6 | 258.2 |
| 9259 | holdout per day | ms | 20 | 182.4 | 201.6 | 206.0 | 193.7 |

### Scaling exponent b (time ~ live bonds^b, p50)

| timing | b | Step 05 b |
| --- | --- | --- |
| holdout_per_day | 0.74 | 0.60 |
| value_cold | 0.67 | 0.63 |
| value_cold_no_intervals | 0.72 | 0.69 |
| value_incremental | 0.92 | 0.77 |
| value_warm | 0.96 | 0.91 |

### Full backtest wall time per scenario (one task, 4 methods, 190 days, sequential)

| scenario | seconds | Step 05 seconds |
| --- | --- | --- |
| baseline | 50.4 | 63.6 |
| calm | 50.3 | 65.0 |
| rate_shock | 51.4 | 63.8 |
| credit_stress | 50.6 | 66.1 |
| liquidity_drought | 43.5 | 56.2 |
| dirty_data | 51.3 | 63.7 |
| downgrade_wave | 52.5 | 67.6 |

Bench total: 516 s, mode full.

Backtest: 25 tasks, 2104 task-seconds.
