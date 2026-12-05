# Validation results

Walk-forward backtest, statistical tests and benchmarks for the engine. Definitions are in
docs/methodology.md sections 6.1 (level index and rating bands), 13.3 (calibration ladder), 13.5
(volatility filter), 14 (backtest) and 15 (benchmarks). Every number below comes from

    uv run ivengine backtest --jobs 6 --out out/backtest
    uv run ivengine bench --out out/bench

run on the Step 07c code with the laptop on mains power and nothing else running, and is written
into the tables by `uv run python tools/render_docs.py` (README, "Regenerating the numbers"). The
output is deterministic: the same commit gives byte-identical metrics.json and CSV files for any
`--jobs`. The sections "Acceptance checks (Step 06b)", "Findings (Step 06b)" and "Step 05b vs
Step 06b" are kept as the record of that step; their numbers come from the Step 06b run and are
not re-rendered.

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

## Step 07c: fixes from the independent review

Step 07c changed the engine in two ways that can move these numbers: stage (b) outlier
corroboration (methodology section 4) and the hold-out residual dynamics taken from the last
observation day (no effect on the backtest, which values every observation day in order; the new
code with corroboration switched off reproduces the Step 07b predictions exactly). It also added
the issuer_repricing scenario. The issuer_repricing scenario on seed 20261206 and the review's
reproduction were used to develop the corroboration rules, so the issuer_repricing row below is
development data; the evidence for the rules is the generalization study on unseen seeds
(docs/generalization.md).

- 90% coverage moved by +0.002 to +0.004 in six scenarios and by -0.001 in liquidity_drought;
  every day-bootstrap interval still contains 0.90. Fair-value coverage rose in every scenario.
- Hold-out MAE changed by less than noise in calm, rate_shock, credit_stress and
  liquidity_drought (paired p 0.15 to 0.78), improved slightly in baseline and downgrade_wave
  (-0.03 and -0.04 bp a day, p 0.006 and 0.005), and got worse in dirty_data (+0.20 bp a day,
  p 0.043; fair MAE 7.36 to 7.90 bp). dirty_data has ten times the error rate: there two pairs of
  same-direction errors on single bonds confirmed each other and entered the fit as repricings
  (methodology section 4, limits). This is the measured cost of accepting corroborated prints.
- Fair-value MAE fell in liquidity_drought (13.00 to 11.57 bp), where rejected real prints were
  most costly.
- hier still beats last_spread in all 8 scenarios.

Main (Step 07b code) / Step 07c, seed 20261206, hier; the paired column is the mean over the 190
evaluation days of the Step 07c daily hold-out MAE minus the Step 07b one, with its
Diebold-Mariano p-value. issuer_repricing is new in Step 07c.

<!-- BEGIN GENERATED: before_after -->
| scenario | hold-out MAE bp | fair MAE bp | 90% cov | 90% day-bootstrap | fair 90% cov | MAE minus last_spread bp | hold-outs | paired daily MAE change bp | DM p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 6.76 / 6.73 | 7.89 / 7.71 | 0.900 / 0.904 | [0.888, 0.910] / [0.892, 0.914] | 0.949 / 0.954 | -3.77 / -3.81 | 4982 / 4981 | -0.031 | 0.006 |
| calm | 6.46 / 6.46 | 7.09 / 7.11 | 0.902 / 0.905 | [0.894, 0.910] / [0.896, 0.913] | 0.945 / 0.949 | -1.37 / -1.45 | 4925 / 4925 | +0.003 | 0.782 |
| rate_shock | 6.47 / 6.47 | 7.09 / 7.11 | 0.903 / 0.905 | [0.894, 0.910] / [0.896, 0.913] | 0.945 / 0.949 | -1.37 / -1.45 | 4925 / 4925 | +0.004 | 0.717 |
| credit_stress | 7.57 / 7.77 | 10.17 / 10.05 | 0.903 / 0.906 | [0.883, 0.923] / [0.885, 0.926] | 0.944 / 0.949 | -10.82 / -10.74 | 4921 / 4922 | +0.160 | 0.145 |
| liquidity_drought | 8.70 / 8.64 | 13.00 / 11.57 | 0.903 / 0.902 | [0.884, 0.921] / [0.882, 0.921] | 0.909 / 0.918 | -1.52 / -1.92 | 1341 / 1342 | -0.060 | 0.335 |
| dirty_data | 7.15 / 7.32 | 7.36 / 7.90 | 0.900 / 0.903 | [0.892, 0.909] / [0.893, 0.913] | 0.938 / 0.945 | -1.29 / -1.21 | 4860 / 4860 | +0.196 | 0.043 |
| downgrade_wave | 6.61 / 6.57 | 7.88 / 7.85 | 0.901 / 0.904 | [0.890, 0.912] / [0.892, 0.916] | 0.929 / 0.932 | -1.72 / -1.76 | 4927 / 4926 | -0.043 | 0.005 |
| issuer_repricing | - / 6.88 | - / 7.76 | - / 0.904 | - / [0.894, 0.913] | - / 0.952 | - / -1.34 | - / 4922 | - | - |
<!-- END GENERATED: before_after -->

## Findings (Step 06b)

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

## Tables (Step 07c)


### Scenarios (seed 20261206, hier, evaluation days 70-259)

<!-- BEGIN GENERATED: scenarios -->
| scenario | hold-out MAE bp | fair MAE bp | n | 90% cov | Wilson 95% | day-bootstrap 95% | Kupiec p | day-clustered p | hold-out 90% spread width bp, mean / median | live 90% yield width bp, mean / median | fair 90% cov |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 6.73 | 7.71 | 4981 | 0.904 | [0.895, 0.912] | [0.892, 0.914] | 0.390 | 0.526 | 28.7 / 25.7 | 38.0 / 36.7 | 0.954 |
| calm | 6.46 | 7.11 | 4925 | 0.905 | [0.896, 0.912] | [0.896, 0.913] | 0.282 | 0.284 | 27.6 / 25.1 | 34.9 / 34.7 | 0.949 |
| rate_shock | 6.47 | 7.11 | 4925 | 0.905 | [0.896, 0.913] | [0.896, 0.913] | 0.241 | 0.235 | 27.7 / 25.1 | 34.8 / 34.7 | 0.949 |
| credit_stress | 7.77 | 10.05 | 4922 | 0.906 | [0.897, 0.913] | [0.885, 0.926] | 0.193 | 0.574 | 36.7 / 27.1 | 47.5 / 38.0 | 0.949 |
| liquidity_drought | 8.64 | 11.57 | 1342 | 0.902 | [0.885, 0.916] | [0.882, 0.921] | 0.841 | 0.867 | 37.5 / 34.2 | 49.7 / 48.2 | 0.918 |
| dirty_data | 7.32 | 7.90 | 4860 | 0.903 | [0.895, 0.911] | [0.893, 0.913] | 0.442 | 0.494 | 30.9 / 27.4 | 38.9 / 35.9 | 0.945 |
| downgrade_wave | 6.57 | 7.85 | 4926 | 0.904 | [0.895, 0.912] | [0.892, 0.916] | 0.374 | 0.521 | 28.1 / 26.1 | 36.6 / 35.2 | 0.932 |
| issuer_repricing | 6.88 | 7.76 | 4922 | 0.904 | [0.896, 0.912] | [0.894, 0.913] | 0.334 | 0.397 | 30.0 / 26.3 | 38.9 / 37.1 | 0.952 |
<!-- END GENERATED: scenarios -->

### Without the level index and without the volatility filter (hier)

<!-- BEGIN GENERATED: filters -->
| scenario | MAE bp: full / no level index | 90% cov: full / no level index | live 90% yield width mean bp: full / no level index | 90% cov / Kupiec p, no vol filter |
| --- | --- | --- | --- | --- |
| baseline | 6.73 / 8.71 | 0.904 / 0.906 | 38.0 / 66.4 | 0.899 / 0.854 |
| rate_shock | 6.47 / 6.88 | 0.905 / 0.905 | 34.8 / 38.2 | 0.898 / 0.722 |
| credit_stress | 7.77 / 17.77 | 0.906 / 0.917 | 47.5 / 231.5 | 0.910 / 0.020 |
<!-- END GENERATED: filters -->

### Hold-out coverage per level (hier)

<!-- BEGIN GENERATED: coverage_levels -->
| scenario | level | n | coverage | Wilson 95% | day-bootstrap 95% | day-clustered p | spread width bp, mean / median | Winkler bp, mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 0.50 | 4981 | 0.505 | [0.491, 0.519] | [0.487, 0.523] | 0.603 | 10.6 / 9.8 | 21.9 |
| baseline | 0.80 | 4981 | 0.801 | [0.789, 0.812] | [0.786, 0.814] | 0.929 | 21.5 / 19.2 | 31.8 |
| baseline | 0.90 | 4981 | 0.904 | [0.895, 0.912] | [0.892, 0.914] | 0.526 | 28.7 / 25.7 | 39.1 |
| baseline | 0.95 | 4981 | 0.955 | [0.948, 0.960] | [0.947, 0.961] | 0.218 | 36.1 / 31.8 | 46.8 |
| baseline | 0.99 | 4981 | 0.991 | [0.988, 0.993] | [0.988, 0.994] | 0.519 | 55.8 / 48.7 | 70.5 |
| calm | 0.50 | 4925 | 0.504 | [0.490, 0.518] | [0.489, 0.519] | 0.606 | 10.5 / 9.6 | 21.0 |
| calm | 0.80 | 4925 | 0.805 | [0.793, 0.816] | [0.795, 0.815] | 0.357 | 20.8 / 18.8 | 30.1 |
| calm | 0.90 | 4925 | 0.905 | [0.896, 0.912] | [0.896, 0.913] | 0.284 | 27.6 / 25.1 | 36.7 |
| calm | 0.95 | 4925 | 0.954 | [0.948, 0.960] | [0.947, 0.961] | 0.237 | 34.9 / 31.6 | 43.8 |
| calm | 0.99 | 4925 | 0.991 | [0.988, 0.994] | [0.988, 0.994] | 0.414 | 51.0 / 44.9 | 66.3 |
| rate_shock | 0.50 | 4925 | 0.504 | [0.490, 0.518] | [0.490, 0.519] | 0.586 | 10.5 / 9.6 | 21.0 |
| rate_shock | 0.80 | 4925 | 0.806 | [0.794, 0.816] | [0.796, 0.815] | 0.252 | 20.8 / 18.8 | 30.2 |
| rate_shock | 0.90 | 4925 | 0.905 | [0.896, 0.913] | [0.896, 0.913] | 0.235 | 27.7 / 25.1 | 36.8 |
| rate_shock | 0.95 | 4925 | 0.954 | [0.948, 0.960] | [0.947, 0.961] | 0.200 | 34.9 / 31.5 | 43.9 |
| rate_shock | 0.99 | 4925 | 0.991 | [0.988, 0.994] | [0.988, 0.994] | 0.435 | 51.0 / 44.9 | 66.9 |
| credit_stress | 0.50 | 4922 | 0.519 | [0.505, 0.533] | [0.480, 0.558] | 0.308 | 13.0 / 10.0 | 25.7 |
| credit_stress | 0.80 | 4922 | 0.811 | [0.799, 0.821] | [0.780, 0.841] | 0.472 | 26.6 / 19.6 | 39.9 |
| credit_stress | 0.90 | 4922 | 0.906 | [0.897, 0.913] | [0.885, 0.926] | 0.574 | 36.7 / 27.1 | 52.2 |
| credit_stress | 0.95 | 4922 | 0.955 | [0.949, 0.961] | [0.942, 0.966] | 0.410 | 47.9 / 35.9 | 67.3 |
| credit_stress | 0.99 | 4922 | 0.990 | [0.987, 0.992] | [0.981, 0.996] | 0.991 | 107.6 / 57.9 | 154.8 |
| liquidity_drought | 0.50 | 1342 | 0.484 | [0.458, 0.511] | [0.455, 0.515] | 0.308 | 13.9 / 13.4 | 27.8 |
| liquidity_drought | 0.80 | 1342 | 0.795 | [0.773, 0.816] | [0.769, 0.820] | 0.703 | 26.9 / 25.5 | 39.9 |
| liquidity_drought | 0.90 | 1342 | 0.902 | [0.885, 0.916] | [0.882, 0.921] | 0.867 | 37.5 / 34.2 | 48.7 |
| liquidity_drought | 0.95 | 1342 | 0.949 | [0.936, 0.960] | [0.936, 0.962] | 0.919 | 47.4 / 42.6 | 58.4 |
| liquidity_drought | 0.99 | 1189 | 0.986 | [0.977, 0.991] | [0.978, 0.992] | 0.231 | 63.3 / 56.1 | 79.5 |
| dirty_data | 0.50 | 4860 | 0.503 | [0.489, 0.517] | [0.483, 0.524] | 0.761 | 11.4 / 10.3 | 24.0 |
| dirty_data | 0.80 | 4860 | 0.806 | [0.795, 0.817] | [0.791, 0.822] | 0.406 | 22.7 / 20.6 | 35.8 |
| dirty_data | 0.90 | 4860 | 0.903 | [0.895, 0.911] | [0.893, 0.913] | 0.494 | 30.9 / 27.4 | 45.9 |
| dirty_data | 0.95 | 4860 | 0.953 | [0.947, 0.959] | [0.946, 0.960] | 0.388 | 40.6 / 35.3 | 58.4 |
| dirty_data | 0.99 | 4860 | 0.992 | [0.989, 0.994] | [0.988, 0.995] | 0.315 | 87.3 / 75.6 | 113.5 |
| downgrade_wave | 0.50 | 4926 | 0.506 | [0.493, 0.520] | [0.493, 0.521] | 0.361 | 10.8 / 9.7 | 21.3 |
| downgrade_wave | 0.80 | 4926 | 0.802 | [0.791, 0.813] | [0.790, 0.815] | 0.702 | 20.7 / 19.0 | 30.6 |
| downgrade_wave | 0.90 | 4926 | 0.904 | [0.895, 0.912] | [0.892, 0.916] | 0.521 | 28.1 / 26.1 | 37.6 |
| downgrade_wave | 0.95 | 4926 | 0.952 | [0.946, 0.958] | [0.944, 0.960] | 0.662 | 34.6 / 32.1 | 44.8 |
| downgrade_wave | 0.99 | 4926 | 0.990 | [0.987, 0.993] | [0.986, 0.994] | 0.816 | 54.2 / 52.7 | 64.6 |
| issuer_repricing | 0.50 | 4922 | 0.503 | [0.489, 0.517] | [0.488, 0.517] | 0.717 | 11.0 / 10.0 | 22.4 |
| issuer_repricing | 0.80 | 4922 | 0.804 | [0.793, 0.815] | [0.792, 0.816] | 0.512 | 22.0 / 19.9 | 32.7 |
| issuer_repricing | 0.90 | 4922 | 0.904 | [0.896, 0.912] | [0.894, 0.913] | 0.397 | 30.0 / 26.3 | 40.9 |
| issuer_repricing | 0.95 | 4922 | 0.957 | [0.951, 0.962] | [0.950, 0.963] | 0.042 | 37.8 / 33.1 | 50.9 |
| issuer_repricing | 0.99 | 4922 | 0.991 | [0.988, 0.994] | [0.989, 0.994] | 0.311 | 72.6 / 45.8 | 102.5 |
<!-- END GENERATED: coverage_levels -->

### Flag counts (hier, live bond-days)

<!-- BEGIN GENERATED: flags -->
| scenario | flag: count |
| --- | --- |
| baseline | RATING_EXTRAPOLATED:292, NEVER_TRADED:18205, STALE:19139, SPARSE_BUCKET:1642, OUTLIER_PENDING:400, GROUP_POOLED:4712 |
| calm | RATING_EXTRAPOLATED:190, NEVER_TRADED:18627, STALE:19501, SPARSE_BUCKET:781, OUTLIER_PENDING:213, GROUP_POOLED:4754, ALPHA_CLIPPED:59 |
| rate_shock | RATING_EXTRAPOLATED:190, NEVER_TRADED:18627, STALE:19501, SPARSE_BUCKET:781, OUTLIER_PENDING:213, GROUP_POOLED:4754, ALPHA_CLIPPED:59 |
| credit_stress | RATING_EXTRAPOLATED:190, NEVER_TRADED:18642, STALE:19536, SPARSE_BUCKET:790, OUTLIER_PENDING:366, REPRICING_ABSORBED:18, GROUP_POOLED:4754, ALPHA_CLIPPED:59 |
| liquidity_drought | RATING_EXTRAPOLATED:724, NEVER_TRADED:33181, STALE:22235, SPARSE_BUCKET:5678, OUTLIER_PENDING:1260, REPRICING_ABSORBED:30, GROUP_POOLED:3096, INSUFFICIENT_CALIBRATION:8558 |
| dirty_data | RATING_EXTRAPOLATED:190, NEVER_TRADED:18661, STALE:19648, SPARSE_BUCKET:817, OUTLIER_PENDING:1919, REPRICING_ABSORBED:18, GROUP_POOLED:178 |
| downgrade_wave | RATING_EXTRAPOLATED:190, NEVER_TRADED:18489, STALE:19347, SPARSE_BUCKET:1558, OUTLIER_PENDING:210, GROUP_POOLED:1033 |
| issuer_repricing | RATING_EXTRAPOLATED:190, NEVER_TRADED:18631, STALE:19502, SPARSE_BUCKET:781, OUTLIER_PENDING:249, REPRICING_ABSORBED:74, GROUP_POOLED:7216, ALPHA_CLIPPED:59 |
<!-- END GENERATED: flags -->

### Accuracy tests: hier minus baseline (negative favours hier; Newey-West, 190 days)

<!-- BEGIN GENERATED: accuracy_tests -->
| scenario | target | baseline | MAE hier bp | MAE baseline bp | diff bp | day-block bootstrap 95% | DM stat | DM p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | holdout | matrix | 6.73 | 20.35 | -13.61 | [-17.75, -10.58] | -8.27 | 1.3e-16 |
| baseline | holdout | last_spread | 6.73 | 10.54 | -3.81 | [-6.12, -1.96] | -3.79 | 1.5e-04 |
| baseline | holdout | last_price | 6.73 | 14.47 | -7.74 | [-9.91, -5.85] | -7.87 | 3.5e-15 |
| baseline | fair | matrix | 7.71 | 28.37 | -20.67 | [-24.13, -18.00] | -13.91 | 5.2e-44 |
| baseline | fair | last_spread | 7.71 | 21.89 | -14.19 | [-17.73, -10.91] | -8.37 | 5.8e-17 |
| baseline | fair | last_price | 7.71 | 29.21 | -21.50 | [-25.28, -18.26] | -12.63 | 1.4e-36 |
| calm | holdout | matrix | 6.46 | 16.13 | -9.67 | [-10.34, -9.04] | -29.94 | 5.3e-197 |
| calm | holdout | last_spread | 6.46 | 7.91 | -1.45 | [-1.87, -1.10] | -7.69 | 1.5e-14 |
| calm | holdout | last_price | 6.46 | 11.29 | -4.82 | [-5.57, -4.16] | -13.59 | 4.5e-42 |
| calm | fair | matrix | 7.11 | 24.20 | -17.08 | [-17.47, -16.67] | -91.82 | 0.0e+00 |
| calm | fair | last_spread | 7.11 | 15.95 | -8.84 | [-9.23, -8.48] | -49.34 | 0.0e+00 |
| calm | fair | last_price | 7.11 | 22.88 | -15.76 | [-17.11, -14.55] | -24.66 | 3.3e-134 |
| rate_shock | holdout | matrix | 6.47 | 16.13 | -9.66 | [-10.33, -9.04] | -29.97 | 2.2e-197 |
| rate_shock | holdout | last_spread | 6.47 | 7.92 | -1.45 | [-1.87, -1.11] | -7.69 | 1.4e-14 |
| rate_shock | holdout | last_price | 6.47 | 18.27 | -11.80 | [-16.68, -7.58] | -5.23 | 1.7e-07 |
| rate_shock | fair | matrix | 7.11 | 24.20 | -17.08 | [-17.47, -16.67] | -91.77 | 0.0e+00 |
| rate_shock | fair | last_spread | 7.11 | 15.96 | -8.84 | [-9.24, -8.48] | -49.30 | 0.0e+00 |
| rate_shock | fair | last_price | 7.11 | 37.84 | -30.73 | [-36.93, -25.14] | -11.10 | 1.3e-28 |
| credit_stress | holdout | matrix | 7.77 | 33.73 | -25.96 | [-43.26, -12.78] | -3.62 | 2.9e-04 |
| credit_stress | holdout | last_spread | 7.77 | 18.51 | -10.74 | [-17.68, -5.10] | -3.59 | 3.3e-04 |
| credit_stress | holdout | last_price | 7.77 | 21.00 | -13.24 | [-19.38, -8.20] | -4.92 | 8.9e-07 |
| credit_stress | fair | matrix | 10.05 | 44.51 | -34.47 | [-50.43, -21.45] | -4.84 | 1.3e-06 |
| credit_stress | fair | last_spread | 10.05 | 43.80 | -33.76 | [-47.75, -21.03] | -5.03 | 5.0e-07 |
| credit_stress | fair | last_price | 10.05 | 46.91 | -36.86 | [-50.27, -25.09] | -6.02 | 1.8e-09 |
| liquidity_drought | holdout | matrix | 8.64 | 15.86 | -7.22 | [-8.40, -6.12] | -13.09 | 3.9e-39 |
| liquidity_drought | holdout | last_spread | 8.64 | 10.56 | -1.92 | [-3.17, -0.88] | -3.81 | 1.4e-04 |
| liquidity_drought | holdout | last_price | 8.64 | 16.94 | -8.30 | [-11.86, -5.70] | -5.13 | 2.9e-07 |
| liquidity_drought | fair | matrix | 11.57 | 29.01 | -17.44 | [-18.21, -16.64] | -47.01 | 0.0e+00 |
| liquidity_drought | fair | last_spread | 11.57 | 22.56 | -10.99 | [-11.86, -10.21] | -27.80 | 4.8e-170 |
| liquidity_drought | fair | last_price | 11.57 | 30.00 | -18.43 | [-19.96, -17.06] | -26.80 | 3.1e-158 |
| dirty_data | holdout | matrix | 7.32 | 16.48 | -9.17 | [-9.92, -8.43] | -24.31 | 1.4e-130 |
| dirty_data | holdout | last_spread | 7.32 | 8.53 | -1.21 | [-1.68, -0.76] | -5.24 | 1.6e-07 |
| dirty_data | holdout | last_price | 7.32 | 11.93 | -4.61 | [-5.40, -3.85] | -12.00 | 3.4e-33 |
| dirty_data | fair | matrix | 7.90 | 24.32 | -16.42 | [-16.90, -15.96] | -75.42 | 0.0e+00 |
| dirty_data | fair | last_spread | 7.90 | 16.29 | -8.39 | [-8.86, -7.88] | -34.76 | 8.5e-265 |
| dirty_data | fair | last_price | 7.90 | 23.12 | -15.22 | [-16.71, -13.80] | -21.25 | 3.3e-100 |
| downgrade_wave | holdout | matrix | 6.57 | 16.42 | -9.85 | [-10.54, -9.17] | -29.50 | 3.0e-191 |
| downgrade_wave | holdout | last_spread | 6.57 | 8.32 | -1.76 | [-2.11, -1.42] | -10.27 | 1.0e-24 |
| downgrade_wave | holdout | last_price | 6.57 | 12.17 | -5.60 | [-7.80, -4.17] | -6.81 | 1.0e-11 |
| downgrade_wave | fair | matrix | 7.85 | 24.46 | -16.61 | [-17.25, -15.95] | -52.06 | 0.0e+00 |
| downgrade_wave | fair | last_spread | 7.85 | 17.01 | -9.16 | [-9.85, -8.51] | -28.70 | 4.0e-181 |
| downgrade_wave | fair | last_price | 7.85 | 22.13 | -14.29 | [-15.56, -13.11] | -24.12 | 1.5e-128 |
| issuer_repricing | holdout | matrix | 6.88 | 18.39 | -11.51 | [-12.43, -10.60] | -24.92 | 4.9e-137 |
| issuer_repricing | holdout | last_spread | 6.88 | 8.22 | -1.34 | [-1.76, -0.97] | -6.68 | 2.4e-11 |
| issuer_repricing | holdout | last_price | 6.88 | 11.59 | -4.72 | [-5.45, -4.07] | -13.12 | 2.7e-39 |
| issuer_repricing | fair | matrix | 7.76 | 28.61 | -20.85 | [-21.34, -20.43] | -95.12 | 0.0e+00 |
| issuer_repricing | fair | last_spread | 7.76 | 17.46 | -9.70 | [-10.05, -9.37] | -61.70 | 0.0e+00 |
| issuer_repricing | fair | last_price | 7.76 | 24.76 | -17.00 | [-18.44, -15.73] | -25.16 | 1.1e-139 |
<!-- END GENERATED: accuracy_tests -->

### Interval tests (hier, hold-outs)

<!-- BEGIN GENERATED: interval_tests -->
| scenario | variant | level | n | misses | miss rate | Kupiec p | day-clustered stat | day-clustered p | Christoffersen ind LR | ind p | cc p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | full | 0.5 | 4981 | 2466 | 0.4951 | 0.487 | 0.52 | 0.603 | 0.58 | 0.448 | 0.589 |
| baseline | full | 0.8 | 4981 | 993 | 0.1994 | 0.910 | 0.09 | 0.929 | 1.99 | 0.159 | 0.368 |
| baseline | full | 0.9 | 4981 | 480 | 0.0964 | 0.390 | 0.63 | 0.526 | 4.02 | 0.045 | 0.093 |
| baseline | full | 0.95 | 4981 | 226 | 0.0454 | 0.128 | 1.23 | 0.218 | 2.13 | 0.144 | 0.108 |
| baseline | full | 0.99 | 4981 | 45 | 0.0090 | 0.486 | 0.64 | 0.519 | 0.82 | 0.365 | 0.521 |
| calm | full | 0.5 | 4925 | 2444 | 0.4962 | 0.598 | 0.52 | 0.606 | 0.83 | 0.364 | 0.576 |
| calm | full | 0.8 | 4925 | 962 | 0.1953 | 0.411 | 0.92 | 0.357 | 0.53 | 0.467 | 0.548 |
| calm | full | 0.9 | 4925 | 470 | 0.0954 | 0.282 | 1.07 | 0.284 | 0.04 | 0.851 | 0.551 |
| calm | full | 0.95 | 4925 | 226 | 0.0459 | 0.180 | 1.18 | 0.237 | 0.04 | 0.840 | 0.398 |
| calm | full | 0.99 | 4925 | 43 | 0.0087 | 0.360 | 0.82 | 0.414 | 0.76 | 0.384 | 0.451 |
| rate_shock | full | 0.5 | 4925 | 2443 | 0.4960 | 0.578 | 0.54 | 0.586 | 0.82 | 0.364 | 0.567 |
| rate_shock | full | 0.8 | 4925 | 957 | 0.1943 | 0.317 | 1.15 | 0.252 | 0.40 | 0.525 | 0.495 |
| rate_shock | full | 0.9 | 4925 | 468 | 0.0950 | 0.241 | 1.19 | 0.235 | 0.01 | 0.936 | 0.501 |
| rate_shock | full | 0.95 | 4925 | 225 | 0.0457 | 0.159 | 1.28 | 0.200 | 0.01 | 0.926 | 0.369 |
| rate_shock | full | 0.99 | 4925 | 43 | 0.0087 | 0.360 | 0.78 | 0.435 | 0.76 | 0.384 | 0.451 |
| credit_stress | full | 0.5 | 4922 | 2369 | 0.4813 | 0.009 | 1.02 | 0.308 | 23.88 | 1.0e-06 | 2.1e-07 |
| credit_stress | full | 0.8 | 4922 | 932 | 0.1894 | 0.060 | 0.72 | 0.472 | 19.33 | 1.1e-05 | 1.1e-05 |
| credit_stress | full | 0.9 | 4922 | 465 | 0.0945 | 0.193 | 0.56 | 0.574 | 16.54 | 4.8e-05 | 1.1e-04 |
| credit_stress | full | 0.95 | 4922 | 221 | 0.0449 | 0.095 | 0.82 | 0.410 | 25.19 | 5.2e-07 | 8.4e-07 |
| credit_stress | full | 0.99 | 4922 | 49 | 0.0100 | 0.975 | 0.01 | 0.991 | 83.50 | 6.4e-20 | 7.4e-19 |
| liquidity_drought | full | 0.5 | 1342 | 692 | 0.5156 | 0.252 | -1.02 | 0.308 | 6.01 | 0.014 | 0.026 |
| liquidity_drought | full | 0.8 | 1342 | 275 | 0.2049 | 0.653 | -0.38 | 0.703 | 0.64 | 0.423 | 0.656 |
| liquidity_drought | full | 0.9 | 1342 | 132 | 0.0984 | 0.841 | 0.17 | 0.867 | 0.10 | 0.757 | 0.934 |
| liquidity_drought | full | 0.95 | 1342 | 68 | 0.0507 | 0.910 | -0.10 | 0.919 | 2.61 | 0.106 | 0.270 |
| liquidity_drought | full | 0.99 | 1189 | 17 | 0.0143 | 0.162 | -1.20 | 0.231 | 0.49 | 0.482 | 0.294 |
| dirty_data | full | 0.5 | 4860 | 2415 | 0.4969 | 0.667 | 0.30 | 0.761 | 1.41 | 0.235 | 0.450 |
| dirty_data | full | 0.8 | 4860 | 942 | 0.1938 | 0.280 | 0.83 | 0.406 | 0.11 | 0.739 | 0.528 |
| dirty_data | full | 0.9 | 4860 | 470 | 0.0967 | 0.442 | 0.68 | 0.494 | 0.33 | 0.565 | 0.631 |
| dirty_data | full | 0.95 | 4860 | 228 | 0.0469 | 0.319 | 0.86 | 0.388 | 0.05 | 0.821 | 0.593 |
| dirty_data | full | 0.99 | 4860 | 41 | 0.0084 | 0.260 | 1.00 | 0.315 | 0.70 | 0.404 | 0.374 |
| downgrade_wave | full | 0.5 | 4926 | 2431 | 0.4935 | 0.362 | 0.91 | 0.361 | 2.19 | 0.139 | 0.221 |
| downgrade_wave | full | 0.8 | 4926 | 973 | 0.1975 | 0.663 | 0.38 | 0.702 | 0.37 | 0.544 | 0.757 |
| downgrade_wave | full | 0.9 | 4926 | 474 | 0.0962 | 0.374 | 0.64 | 0.521 | 1.80 | 0.180 | 0.274 |
| downgrade_wave | full | 0.95 | 4926 | 237 | 0.0481 | 0.541 | 0.44 | 0.662 | 0.03 | 0.854 | 0.816 |
| downgrade_wave | full | 0.99 | 4926 | 47 | 0.0095 | 0.744 | 0.23 | 0.816 | 0.51 | 0.473 | 0.733 |
| issuer_repricing | full | 0.5 | 4922 | 2448 | 0.4974 | 0.711 | 0.36 | 0.717 | 0.62 | 0.432 | 0.686 |
| issuer_repricing | full | 0.8 | 4922 | 965 | 0.1961 | 0.488 | 0.66 | 0.512 | 0.62 | 0.430 | 0.576 |
| issuer_repricing | full | 0.9 | 4922 | 472 | 0.0959 | 0.334 | 0.85 | 0.397 | 0.00 | 0.964 | 0.627 |
| issuer_repricing | full | 0.95 | 4922 | 212 | 0.0431 | 0.022 | 2.03 | 0.042 | 1.32 | 0.250 | 0.038 |
| issuer_repricing | full | 0.99 | 4922 | 42 | 0.0085 | 0.289 | 1.01 | 0.311 | 0.72 | 0.395 | 0.397 |
| baseline | no_level_index | 0.5 | 4978 | 2339 | 0.4699 | 2.1e-05 | 1.06 | 0.291 | 67.93 | 1.7e-16 | 2.1e-19 |
| baseline | no_level_index | 0.8 | 4978 | 917 | 0.1842 | 0.005 | 0.78 | 0.438 | 85.02 | 3.0e-20 | 6.6e-21 |
| baseline | no_level_index | 0.9 | 4978 | 467 | 0.0938 | 0.142 | 0.46 | 0.648 | 62.75 | 2.4e-15 | 8.1e-15 |
| baseline | no_level_index | 0.95 | 4978 | 251 | 0.0504 | 0.892 | -0.04 | 0.965 | 65.63 | 5.4e-16 | 5.6e-15 |
| baseline | no_level_index | 0.99 | 4978 | 63 | 0.0127 | 0.071 | -0.52 | 0.606 | 128.51 | 8.7e-30 | 2.4e-29 |
| baseline | no_issuer | 0.5 | 4983 | 2458 | 0.4933 | 0.343 | 0.71 | 0.475 | 0.22 | 0.639 | 0.571 |
| baseline | no_issuer | 0.8 | 4983 | 963 | 0.1933 | 0.232 | 0.85 | 0.394 | 0.51 | 0.477 | 0.380 |
| baseline | no_issuer | 0.9 | 4983 | 460 | 0.0923 | 0.067 | 1.40 | 0.163 | 0.07 | 0.797 | 0.181 |
| baseline | no_issuer | 0.95 | 4983 | 224 | 0.0450 | 0.097 | 1.34 | 0.180 | 0.09 | 0.762 | 0.240 |
| baseline | no_issuer | 0.99 | 4983 | 48 | 0.0096 | 0.793 | 0.21 | 0.831 | 0.93 | 0.334 | 0.606 |
| baseline | no_residual | 0.5 | 4981 | 2449 | 0.4917 | 0.240 | 0.91 | 0.363 | 3.12 | 0.077 | 0.105 |
| baseline | no_residual | 0.8 | 4981 | 967 | 0.1941 | 0.299 | 0.79 | 0.428 | 3.62 | 0.057 | 0.095 |
| baseline | no_residual | 0.9 | 4981 | 459 | 0.0922 | 0.062 | 1.55 | 0.121 | 2.06 | 0.151 | 0.062 |
| baseline | no_residual | 0.95 | 4981 | 232 | 0.0466 | 0.262 | 0.91 | 0.363 | 2.42 | 0.120 | 0.159 |
| baseline | no_residual | 0.99 | 4981 | 41 | 0.0082 | 0.196 | 1.32 | 0.186 | 0.68 | 0.409 | 0.308 |
| baseline | no_vol_filter | 0.5 | 4981 | 2488 | 0.4995 | 0.944 | 0.06 | 0.955 | 0.35 | 0.552 | 0.836 |
| baseline | no_vol_filter | 0.8 | 4981 | 1003 | 0.2014 | 0.810 | -0.20 | 0.839 | 1.14 | 0.285 | 0.549 |
| baseline | no_vol_filter | 0.9 | 4981 | 502 | 0.1008 | 0.854 | -0.13 | 0.896 | 2.06 | 0.151 | 0.351 |
| baseline | no_vol_filter | 0.95 | 4981 | 239 | 0.0480 | 0.511 | 0.45 | 0.650 | 1.10 | 0.294 | 0.464 |
| baseline | no_vol_filter | 0.99 | 4981 | 47 | 0.0094 | 0.686 | 0.43 | 0.669 | 0.90 | 0.344 | 0.589 |
| baseline | no_mondrian | 0.5 | 4981 | 2446 | 0.4911 | 0.207 | 0.96 | 0.337 | 0.83 | 0.361 | 0.298 |
| baseline | no_mondrian | 0.8 | 4981 | 957 | 0.1921 | 0.163 | 1.06 | 0.287 | 2.98 | 0.084 | 0.085 |
| baseline | no_mondrian | 0.9 | 4981 | 473 | 0.0950 | 0.232 | 0.90 | 0.367 | 3.71 | 0.054 | 0.077 |
| baseline | no_mondrian | 0.95 | 4981 | 234 | 0.0470 | 0.323 | 0.83 | 0.405 | 0.38 | 0.536 | 0.507 |
| baseline | no_mondrian | 0.99 | 4981 | 49 | 0.0098 | 0.908 | 0.11 | 0.916 | 2.75 | 0.097 | 0.251 |
| baseline | no_aci | 0.5 | 4981 | 2455 | 0.4929 | 0.314 | 0.76 | 0.447 | 0.65 | 0.419 | 0.435 |
| baseline | no_aci | 0.8 | 4981 | 986 | 0.1980 | 0.718 | 0.28 | 0.776 | 1.95 | 0.162 | 0.353 |
| baseline | no_aci | 0.9 | 4981 | 480 | 0.0964 | 0.390 | 0.65 | 0.515 | 3.43 | 0.064 | 0.125 |
| baseline | no_aci | 0.95 | 4981 | 230 | 0.0462 | 0.210 | 0.96 | 0.335 | 1.78 | 0.182 | 0.187 |
| baseline | no_aci | 0.99 | 4981 | 45 | 0.0090 | 0.486 | 0.71 | 0.477 | 0.82 | 0.365 | 0.521 |
| rate_shock | no_vol_filter | 0.5 | 4925 | 2489 | 0.5054 | 0.450 | -0.72 | 0.473 | 1.04 | 0.309 | 0.448 |
| rate_shock | no_vol_filter | 0.8 | 4925 | 999 | 0.2028 | 0.619 | -0.56 | 0.573 | 0.41 | 0.520 | 0.719 |
| rate_shock | no_vol_filter | 0.9 | 4925 | 500 | 0.1015 | 0.722 | -0.35 | 0.725 | 0.00 | 0.972 | 0.938 |
| rate_shock | no_vol_filter | 0.95 | 4925 | 257 | 0.0522 | 0.485 | -0.61 | 0.543 | 0.17 | 0.679 | 0.719 |
| rate_shock | no_vol_filter | 0.99 | 4925 | 49 | 0.0099 | 0.971 | 0.03 | 0.976 | 0.99 | 0.321 | 0.611 |
| rate_shock | no_level_index | 0.5 | 4924 | 2446 | 0.4968 | 0.648 | 0.33 | 0.740 | 1.60 | 0.206 | 0.405 |
| rate_shock | no_level_index | 0.8 | 4924 | 954 | 0.1937 | 0.271 | 0.73 | 0.464 | 7.83 | 0.005 | 0.011 |
| rate_shock | no_level_index | 0.9 | 4924 | 468 | 0.0950 | 0.243 | 0.93 | 0.353 | 5.35 | 0.021 | 0.035 |
| rate_shock | no_level_index | 0.95 | 4924 | 228 | 0.0463 | 0.228 | 0.95 | 0.340 | 1.84 | 0.175 | 0.193 |
| rate_shock | no_level_index | 0.99 | 4924 | 40 | 0.0081 | 0.171 | 1.39 | 0.163 | 4.06 | 0.044 | 0.051 |
| credit_stress | no_vol_filter | 0.5 | 4922 | 2398 | 0.4872 | 0.072 | 0.86 | 0.389 | 7.65 | 0.006 | 0.004 |
| credit_stress | no_vol_filter | 0.8 | 4922 | 912 | 0.1853 | 0.009 | 0.98 | 0.326 | 21.98 | 2.8e-06 | 5.7e-07 |
| credit_stress | no_vol_filter | 0.9 | 4922 | 444 | 0.0902 | 0.020 | 0.80 | 0.425 | 27.52 | 1.6e-07 | 7.1e-08 |
| credit_stress | no_vol_filter | 0.95 | 4922 | 235 | 0.0477 | 0.465 | 0.23 | 0.819 | 45.98 | 1.2e-11 | 7.9e-11 |
| credit_stress | no_vol_filter | 0.99 | 4922 | 56 | 0.0114 | 0.342 | -0.29 | 0.775 | 74.27 | 6.8e-18 | 4.7e-17 |
| credit_stress | no_level_index | 0.5 | 4911 | 2309 | 0.4702 | 2.9e-05 | 0.79 | 0.431 | 287.45 | 1.8e-64 | 6.1e-67 |
| credit_stress | no_level_index | 0.8 | 4911 | 891 | 0.1814 | 9.9e-04 | 0.85 | 0.395 | 92.93 | 5.4e-22 | 2.9e-23 |
| credit_stress | no_level_index | 0.9 | 4911 | 410 | 0.0835 | 7.5e-05 | 1.36 | 0.175 | 65.97 | 4.6e-16 | 1.9e-18 |
| credit_stress | no_level_index | 0.95 | 4911 | 202 | 0.0411 | 0.003 | 1.03 | 0.303 | 81.83 | 1.5e-19 | 2.3e-20 |
| credit_stress | no_level_index | 0.99 | 4911 | 54 | 0.0110 | 0.490 | -0.18 | 0.861 | 175.14 | 5.6e-40 | 7.3e-39 |
<!-- END GENERATED: interval_tests -->

### Robustness: 5 seeds (20261206 to 20261210)

<!-- BEGIN GENERATED: seeds_summary -->
| scenario | metric | mean | sd | min | max |
| --- | --- | --- | --- | --- | --- |
| baseline | mae_holdout_bp | 7.7314 | 0.6503 | 6.7328 | 8.3878 |
| baseline | mae_fair_bp | 8.5042 | 0.7233 | 7.7052 | 9.3818 |
| baseline | cov50 | 0.5076 | 0.0066 | 0.4972 | 0.5128 |
| baseline | cov80 | 0.8077 | 0.0054 | 0.8006 | 0.8130 |
| baseline | cov90 | 0.9052 | 0.0025 | 0.9021 | 0.9083 |
| baseline | cov90_dk_p | 0.4742 | 0.2517 | 0.1674 | 0.8305 |
| baseline | holdout_width90_spread_bp_mean | 33.0391 | 2.8522 | 28.6660 | 36.2515 |
| baseline | winkler90_bp_mean | 45.3577 | 4.1881 | 39.0513 | 49.7279 |
| baseline | cov95 | 0.9537 | 0.0028 | 0.9495 | 0.9569 |
| baseline | cov99 | 0.9911 | 0.0012 | 0.9893 | 0.9925 |
| baseline | fair_cov90 | 0.9453 | 0.0077 | 0.9334 | 0.9538 |
| baseline | live_width90_yield_bp_mean | 41.7017 | 3.3738 | 38.0238 | 45.7319 |
| baseline | live_width90_yield_bp_median | 39.4778 | 1.9892 | 36.6780 | 41.6163 |
| baseline | kupiec_p90 | 0.3046 | 0.2387 | 0.0570 | 0.6657 |
| baseline | mae_diff_vs_last_spread_bp | -4.4682 | 0.6173 | -5.1836 | -3.8054 |
| baseline | mae_diff_vs_matrix_bp | -14.9596 | 1.1130 | -16.5788 | -13.6130 |
| calm | mae_holdout_bp | 7.2341 | 0.5739 | 6.4642 | 7.9845 |
| calm | mae_fair_bp | 7.8555 | 0.5168 | 7.1130 | 8.3438 |
| calm | cov50 | 0.5057 | 0.0055 | 0.4978 | 0.5118 |
| calm | cov80 | 0.8051 | 0.0039 | 0.8002 | 0.8101 |
| calm | cov90 | 0.9047 | 0.0026 | 0.9010 | 0.9077 |
| calm | cov90_dk_p | 0.3803 | 0.2726 | 0.1369 | 0.8295 |
| calm | holdout_width90_spread_bp_mean | 30.7996 | 2.4484 | 27.6350 | 34.1535 |
| calm | winkler90_bp_mean | 41.2388 | 3.1638 | 36.7474 | 45.1335 |
| calm | cov95 | 0.9533 | 0.0020 | 0.9505 | 0.9557 |
| calm | cov99 | 0.9913 | 0.0004 | 0.9906 | 0.9916 |
| calm | fair_cov90 | 0.9435 | 0.0088 | 0.9298 | 0.9508 |
| calm | live_width90_yield_bp_mean | 38.2018 | 3.0473 | 34.8701 | 41.1797 |
| calm | live_width90_yield_bp_median | 37.4146 | 2.8066 | 34.3660 | 40.9439 |
| calm | kupiec_p90 | 0.3540 | 0.2897 | 0.0993 | 0.8323 |
| calm | mae_diff_vs_last_spread_bp | -1.0049 | 0.2472 | -1.4466 | -0.8815 |
| calm | mae_diff_vs_matrix_bp | -9.8730 | 0.6275 | -10.9546 | -9.3307 |
<!-- END GENERATED: seeds_summary -->

### Per seed (hier)

<!-- BEGIN GENERATED: per_seed -->
| scenario | seed | hold-out MAE bp | 90% cov | Wilson 95% | day-bootstrap 95% | Kupiec p | day-clustered p | live 90% yield width mean bp |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20261206 | 6.73 | 0.904 | [0.895, 0.912] | [0.892, 0.914] | 0.390 | 0.526 | 38.0 |
| baseline | 20261207 | 7.69 | 0.905 | [0.896, 0.914] | [0.887, 0.921] | 0.273 | 0.534 | 43.8 |
| baseline | 20261208 | 8.23 | 0.902 | [0.892, 0.911] | [0.880, 0.921] | 0.666 | 0.831 | 45.7 |
| baseline | 20261209 | 7.61 | 0.908 | [0.900, 0.916] | [0.896, 0.919] | 0.057 | 0.167 | 38.4 |
| baseline | 20261210 | 8.39 | 0.907 | [0.898, 0.916] | [0.891, 0.919] | 0.138 | 0.313 | 42.5 |
| calm | 20261206 | 6.46 | 0.905 | [0.896, 0.912] | [0.896, 0.913] | 0.282 | 0.284 | 34.9 |
| calm | 20261207 | 6.98 | 0.906 | [0.897, 0.915] | [0.896, 0.916] | 0.165 | 0.223 | 40.3 |
| calm | 20261208 | 7.54 | 0.901 | [0.891, 0.910] | [0.892, 0.910] | 0.832 | 0.830 | 41.2 |
| calm | 20261209 | 7.20 | 0.904 | [0.895, 0.912] | [0.894, 0.912] | 0.391 | 0.428 | 35.0 |
| calm | 20261210 | 7.98 | 0.908 | [0.898, 0.916] | [0.897, 0.917] | 0.099 | 0.137 | 39.7 |
<!-- END GENERATED: per_seed -->

### Ablations (baseline, seed 20261206, hier)

<!-- BEGIN GENERATED: ablations -->
| variant | hold-out MAE bp | fair MAE bp | 50% | 80% | 90% | 95% | 99% | 90% day-bootstrap | Kupiec p 90 | hold-out 90% spread width mean bp | live 90% yield width mean bp | Winkler 90 mean bp | fair 90% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| full | 6.73 | 7.71 | 0.505 | 0.801 | 0.904 | 0.955 | 0.991 | [0.892, 0.914] | 0.390 | 28.7 | 38.0 | 39.1 | 0.954 |
| no_level_index | 8.71 | 11.31 | 0.530 | 0.816 | 0.906 | 0.950 | 0.987 | [0.877, 0.932] | 0.142 | 46.4 | 66.4 | 62.5 | 0.949 |
| no_issuer | 7.50 | 9.09 | 0.507 | 0.807 | 0.908 | 0.955 | 0.990 | [0.896, 0.917] | 0.067 | 32.6 | 42.9 | 43.6 | 0.943 |
| no_residual | 7.80 | 8.40 | 0.508 | 0.806 | 0.908 | 0.953 | 0.992 | [0.897, 0.917] | 0.062 | 34.2 | 40.8 | 44.6 | 0.946 |
| no_vol_filter | 6.73 | 7.71 | 0.501 | 0.799 | 0.899 | 0.952 | 0.991 | [0.887, 0.910] | 0.854 | 28.4 | 36.5 | 38.9 | 0.947 |
| no_mondrian | 6.73 | 7.71 | 0.509 | 0.808 | 0.905 | 0.953 | 0.990 | [0.894, 0.915] | 0.232 | 29.1 | 32.1 | 39.5 | 0.916 |
| no_aci | 6.73 | 7.71 | 0.507 | 0.802 | 0.904 | 0.954 | 0.991 | [0.892, 0.914] | 0.390 | 28.8 | 37.6 | 39.0 | 0.954 |
<!-- END GENERATED: ablations -->

<!-- BEGIN GENERATED: calibration -->
### Calibration curve, baseline (hold-out coverage; n = 4981)

| nominal | hier | hier Wilson | hier day-bootstrap | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.054 | [0.048, 0.060] | [0.047, 0.060] | 0.055 | 0.050 | 0.056 | 0.060 |
| 0.10 | 0.103 | [0.095, 0.112] | [0.095, 0.112] | 0.109 | 0.102 | 0.107 | 0.118 |
| 0.15 | 0.156 | [0.147, 0.167] | [0.146, 0.167] | 0.162 | 0.151 | 0.158 | 0.175 |
| 0.20 | 0.207 | [0.196, 0.218] | [0.194, 0.219] | 0.216 | 0.202 | 0.214 | 0.236 |
| 0.25 | 0.257 | [0.245, 0.269] | [0.243, 0.272] | 0.269 | 0.255 | 0.268 | 0.292 |
| 0.30 | 0.307 | [0.294, 0.320] | [0.290, 0.324] | 0.320 | 0.306 | 0.323 | 0.350 |
| 0.35 | 0.357 | [0.344, 0.370] | [0.338, 0.375] | 0.372 | 0.355 | 0.378 | 0.402 |
| 0.40 | 0.406 | [0.392, 0.419] | [0.387, 0.423] | 0.422 | 0.404 | 0.426 | 0.453 |
| 0.45 | 0.456 | [0.443, 0.470] | [0.438, 0.474] | 0.472 | 0.454 | 0.477 | 0.502 |
| 0.50 | 0.505 | [0.491, 0.519] | [0.487, 0.523] | 0.519 | 0.507 | 0.527 | 0.556 |
| 0.55 | 0.554 | [0.540, 0.568] | [0.535, 0.572] | 0.567 | 0.560 | 0.579 | 0.617 |
| 0.60 | 0.606 | [0.592, 0.619] | [0.588, 0.624] | 0.611 | 0.612 | 0.626 | 0.672 |
| 0.65 | 0.657 | [0.643, 0.670] | [0.639, 0.674] | 0.659 | 0.660 | 0.680 | 0.732 |
| 0.70 | 0.707 | [0.694, 0.719] | [0.690, 0.724] | 0.708 | 0.710 | 0.727 | 0.779 |
| 0.75 | 0.752 | [0.740, 0.764] | [0.737, 0.767] | 0.754 | 0.759 | 0.776 | 0.830 |
| 0.80 | 0.801 | [0.789, 0.812] | [0.786, 0.814] | 0.804 | 0.811 | 0.825 | 0.878 |
| 0.85 | 0.854 | [0.844, 0.864] | [0.841, 0.867] | 0.854 | 0.854 | 0.877 | 0.920 |
| 0.90 | 0.904 | [0.895, 0.912] | [0.892, 0.914] | 0.903 | 0.900 | 0.921 | 0.954 |
| 0.95 | 0.955 | [0.948, 0.960] | [0.947, 0.961] | 0.952 | 0.952 | 0.962 | 0.982 |
| 0.99 | 0.991 | [0.988, 0.993] | [0.988, 0.994] | 0.987 | 0.988 | 0.992 | 0.998 |

### Calibration curve, calm (hold-out coverage; n = 4925)

| nominal | hier | hier Wilson | hier day-bootstrap | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.052 | [0.046, 0.058] | [0.045, 0.058] | 0.053 | 0.051 | 0.055 | 0.055 |
| 0.10 | 0.104 | [0.096, 0.113] | [0.095, 0.113] | 0.101 | 0.102 | 0.106 | 0.110 |
| 0.15 | 0.154 | [0.144, 0.164] | [0.144, 0.162] | 0.150 | 0.151 | 0.154 | 0.167 |
| 0.20 | 0.205 | [0.194, 0.216] | [0.193, 0.216] | 0.199 | 0.203 | 0.201 | 0.227 |
| 0.25 | 0.251 | [0.239, 0.263] | [0.239, 0.262] | 0.249 | 0.253 | 0.255 | 0.279 |
| 0.30 | 0.303 | [0.290, 0.316] | [0.290, 0.315] | 0.301 | 0.302 | 0.306 | 0.337 |
| 0.35 | 0.349 | [0.336, 0.363] | [0.335, 0.364] | 0.354 | 0.354 | 0.355 | 0.393 |
| 0.40 | 0.402 | [0.388, 0.416] | [0.389, 0.417] | 0.406 | 0.404 | 0.403 | 0.443 |
| 0.45 | 0.454 | [0.440, 0.468] | [0.440, 0.469] | 0.455 | 0.454 | 0.451 | 0.498 |
| 0.50 | 0.504 | [0.490, 0.518] | [0.489, 0.519] | 0.510 | 0.505 | 0.499 | 0.557 |
| 0.55 | 0.554 | [0.540, 0.568] | [0.539, 0.570] | 0.559 | 0.556 | 0.546 | 0.612 |
| 0.60 | 0.601 | [0.587, 0.615] | [0.586, 0.617] | 0.611 | 0.608 | 0.597 | 0.663 |
| 0.65 | 0.656 | [0.643, 0.669] | [0.642, 0.670] | 0.665 | 0.656 | 0.643 | 0.720 |
| 0.70 | 0.707 | [0.694, 0.719] | [0.693, 0.720] | 0.712 | 0.708 | 0.695 | 0.768 |
| 0.75 | 0.755 | [0.743, 0.767] | [0.744, 0.766] | 0.761 | 0.757 | 0.746 | 0.811 |
| 0.80 | 0.805 | [0.793, 0.816] | [0.795, 0.815] | 0.812 | 0.810 | 0.799 | 0.858 |
| 0.85 | 0.857 | [0.847, 0.866] | [0.847, 0.865] | 0.860 | 0.855 | 0.853 | 0.909 |
| 0.90 | 0.905 | [0.896, 0.912] | [0.896, 0.913] | 0.905 | 0.902 | 0.903 | 0.949 |
| 0.95 | 0.954 | [0.948, 0.960] | [0.947, 0.961] | 0.956 | 0.952 | 0.953 | 0.979 |
| 0.99 | 0.991 | [0.988, 0.994] | [0.988, 0.994] | 0.992 | 0.991 | 0.991 | 0.997 |

### Calibration curve, credit_stress (hold-out coverage; n = 4922)

| nominal | hier | hier Wilson | hier day-bootstrap | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.052 | [0.046, 0.058] | [0.044, 0.059] | 0.057 | 0.059 | 0.063 | 0.061 |
| 0.10 | 0.110 | [0.101, 0.119] | [0.097, 0.123] | 0.114 | 0.112 | 0.120 | 0.119 |
| 0.15 | 0.164 | [0.153, 0.174] | [0.148, 0.179] | 0.171 | 0.171 | 0.173 | 0.180 |
| 0.20 | 0.213 | [0.201, 0.224] | [0.194, 0.233] | 0.224 | 0.225 | 0.222 | 0.244 |
| 0.25 | 0.261 | [0.249, 0.274] | [0.238, 0.286] | 0.279 | 0.278 | 0.271 | 0.299 |
| 0.30 | 0.311 | [0.298, 0.324] | [0.286, 0.337] | 0.329 | 0.327 | 0.320 | 0.359 |
| 0.35 | 0.360 | [0.347, 0.374] | [0.330, 0.390] | 0.379 | 0.374 | 0.371 | 0.419 |
| 0.40 | 0.414 | [0.400, 0.428] | [0.383, 0.448] | 0.424 | 0.424 | 0.422 | 0.468 |
| 0.45 | 0.466 | [0.452, 0.480] | [0.431, 0.504] | 0.471 | 0.469 | 0.470 | 0.523 |
| 0.50 | 0.519 | [0.505, 0.533] | [0.480, 0.558] | 0.520 | 0.517 | 0.523 | 0.579 |
| 0.55 | 0.569 | [0.555, 0.582] | [0.530, 0.608] | 0.569 | 0.566 | 0.573 | 0.633 |
| 0.60 | 0.615 | [0.601, 0.628] | [0.576, 0.654] | 0.616 | 0.615 | 0.626 | 0.681 |
| 0.65 | 0.667 | [0.654, 0.680] | [0.629, 0.705] | 0.667 | 0.662 | 0.682 | 0.735 |
| 0.70 | 0.714 | [0.702, 0.727] | [0.677, 0.752] | 0.713 | 0.709 | 0.736 | 0.783 |
| 0.75 | 0.764 | [0.752, 0.775] | [0.729, 0.799] | 0.763 | 0.759 | 0.787 | 0.824 |
| 0.80 | 0.811 | [0.799, 0.821] | [0.780, 0.841] | 0.809 | 0.806 | 0.840 | 0.866 |
| 0.85 | 0.856 | [0.846, 0.866] | [0.830, 0.882] | 0.856 | 0.852 | 0.887 | 0.914 |
| 0.90 | 0.906 | [0.897, 0.913] | [0.885, 0.926] | 0.903 | 0.901 | 0.928 | 0.949 |
| 0.95 | 0.955 | [0.949, 0.961] | [0.942, 0.966] | 0.956 | 0.953 | 0.964 | 0.977 |
| 0.99 | 0.990 | [0.987, 0.992] | [0.981, 0.996] | 0.990 | 0.989 | 0.990 | 0.992 |

### Calibration curve, issuer_repricing (hold-out coverage; n = 4922)

| nominal | hier | hier Wilson | hier day-bootstrap | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.051 | [0.045, 0.057] | [0.045, 0.057] | 0.052 | 0.051 | 0.054 | 0.054 |
| 0.10 | 0.104 | [0.095, 0.112] | [0.096, 0.111] | 0.101 | 0.102 | 0.105 | 0.105 |
| 0.15 | 0.155 | [0.146, 0.166] | [0.146, 0.165] | 0.150 | 0.151 | 0.154 | 0.165 |
| 0.20 | 0.208 | [0.197, 0.220] | [0.198, 0.218] | 0.198 | 0.204 | 0.204 | 0.226 |
| 0.25 | 0.255 | [0.243, 0.268] | [0.245, 0.265] | 0.250 | 0.253 | 0.256 | 0.278 |
| 0.30 | 0.303 | [0.290, 0.316] | [0.290, 0.315] | 0.302 | 0.302 | 0.304 | 0.336 |
| 0.35 | 0.354 | [0.340, 0.367] | [0.340, 0.367] | 0.356 | 0.356 | 0.351 | 0.392 |
| 0.40 | 0.403 | [0.390, 0.417] | [0.388, 0.419] | 0.409 | 0.405 | 0.403 | 0.440 |
| 0.45 | 0.454 | [0.440, 0.468] | [0.438, 0.470] | 0.456 | 0.455 | 0.451 | 0.495 |
| 0.50 | 0.503 | [0.489, 0.517] | [0.488, 0.517] | 0.510 | 0.507 | 0.499 | 0.548 |
| 0.55 | 0.555 | [0.541, 0.568] | [0.540, 0.569] | 0.561 | 0.559 | 0.548 | 0.605 |
| 0.60 | 0.606 | [0.592, 0.620] | [0.591, 0.620] | 0.611 | 0.609 | 0.598 | 0.661 |
| 0.65 | 0.653 | [0.639, 0.666] | [0.638, 0.666] | 0.664 | 0.659 | 0.644 | 0.722 |
| 0.70 | 0.709 | [0.696, 0.721] | [0.694, 0.722] | 0.711 | 0.708 | 0.696 | 0.770 |
| 0.75 | 0.758 | [0.746, 0.770] | [0.746, 0.771] | 0.760 | 0.757 | 0.745 | 0.814 |
| 0.80 | 0.804 | [0.793, 0.815] | [0.792, 0.816] | 0.811 | 0.811 | 0.798 | 0.856 |
| 0.85 | 0.856 | [0.846, 0.865] | [0.845, 0.866] | 0.859 | 0.857 | 0.852 | 0.912 |
| 0.90 | 0.904 | [0.896, 0.912] | [0.894, 0.913] | 0.906 | 0.902 | 0.902 | 0.952 |
| 0.95 | 0.957 | [0.951, 0.962] | [0.950, 0.963] | 0.955 | 0.953 | 0.953 | 0.980 |
| 0.99 | 0.991 | [0.988, 0.994] | [0.989, 0.994] | 0.992 | 0.991 | 0.990 | 0.996 |
<!-- END GENERATED: calibration -->

<!-- BEGIN GENERATED: events -->
### 90% coverage around the credit_stress event, scenario credit_stress (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 0.722 | 0.833 | 0.778 | 0.893 | 0.930 | 0.901 | 8.0 | 6.7 | 8.0 | 0.96 |
| -1 | 0.969 | 0.812 | 0.969 | 0.899 | 0.887 | 0.915 | 5.9 | 9.8 | 5.9 | 0.95 |
| 0 | 0.154 | 0.000 | 0.154 | 0.819 | 0.787 | 0.831 | 49.1 | 231.5 | 49.1 | 0.95 |
| 1 | 0.700 | 0.935 | 0.333 | 0.793 | 0.786 | 0.762 | 35.0 | 215.7 | 35.0 | 2.20 |
| 2 | 0.864 | 1.000 | 0.636 | 0.802 | 0.803 | 0.751 | 20.1 | 142.5 | 20.1 | 2.44 |
| 3 | 0.967 | 1.000 | 0.600 | 0.807 | 0.811 | 0.714 | 21.4 | 120.8 | 21.4 | 2.42 |
| 4 | 0.963 | 1.000 | 0.667 | 0.803 | 0.815 | 0.680 | 20.8 | 114.9 | 20.8 | 2.41 |
| 5 | 0.969 | 1.000 | 0.781 | 0.828 | 0.835 | 0.685 | 17.2 | 115.5 | 17.2 | 2.39 |
| 7 | 0.950 | 1.000 | 0.800 | 0.838 | 0.853 | 0.680 | 14.4 | 86.8 | 14.4 | 2.30 |
| 10 | 1.000 | 1.000 | 0.967 | 0.934 | 0.993 | 0.754 | 10.8 | 42.4 | 10.8 | 2.17 |
| 15 | 1.000 | 1.000 | 1.000 | 0.986 | 1.000 | 0.926 | 7.9 | 23.0 | 7.9 | 1.92 |
| 20 | 1.000 | 1.000 | 1.000 | 0.996 | 1.000 | 0.970 | 8.1 | 26.3 | 8.1 | 1.73 |
| 30 | 1.000 | 1.000 | 1.000 | 0.996 | 1.000 | 0.996 | 6.1 | 13.3 | 6.1 | 1.36 |
| 40 | 0.960 | 1.000 | 1.000 | 0.972 | 0.997 | 0.986 | 6.6 | 13.8 | 6.6 | 1.11 |

### 90% coverage around the credit_stress event, scenario baseline (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 1.000 | 0.964 | 1.000 | 0.904 | 0.927 | 0.919 | 5.5 | 5.2 | 5.5 | 0.95 |
| -1 | 1.000 | 0.920 | 1.000 | 0.931 | 0.923 | 0.931 | 4.5 | 8.6 | 4.5 | 0.92 |
| 0 | 0.357 | 0.000 | 0.393 | 0.863 | 0.815 | 0.867 | 17.9 | 70.8 | 17.9 | 0.91 |
| 1 | 0.794 | 0.606 | 0.765 | 0.854 | 0.784 | 0.854 | 9.5 | 50.7 | 9.5 | 1.08 |
| 2 | 0.818 | 0.955 | 0.727 | 0.854 | 0.780 | 0.846 | 10.3 | 38.1 | 10.3 | 1.10 |
| 3 | 0.923 | 1.000 | 0.923 | 0.858 | 0.792 | 0.850 | 8.2 | 49.0 | 8.2 | 1.12 |
| 4 | 0.885 | 1.000 | 0.885 | 0.856 | 0.805 | 0.848 | 8.9 | 33.0 | 8.9 | 1.12 |
| 5 | 0.897 | 1.000 | 0.862 | 0.845 | 0.810 | 0.833 | 9.9 | 32.7 | 9.9 | 1.12 |
| 7 | 1.000 | 1.000 | 1.000 | 0.852 | 0.816 | 0.833 | 6.1 | 19.1 | 6.1 | 1.13 |
| 10 | 0.964 | 1.000 | 0.964 | 0.920 | 0.951 | 0.899 | 7.3 | 10.7 | 7.3 | 1.12 |
| 15 | 0.966 | 1.000 | 0.966 | 0.965 | 1.000 | 0.955 | 4.1 | 7.3 | 4.1 | 1.05 |
| 20 | 0.889 | 0.963 | 0.852 | 0.929 | 0.996 | 0.921 | 8.9 | 10.9 | 8.9 | 1.02 |
| 30 | 0.850 | 1.000 | 0.850 | 0.914 | 0.993 | 0.914 | 6.9 | 7.1 | 6.9 | 0.98 |
| 40 | 0.857 | 1.000 | 0.929 | 0.901 | 1.000 | 0.923 | 7.5 | 7.7 | 7.5 | 0.93 |

### 90% coverage around the rate_shock event, scenario baseline (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 1.000 | 0.885 | 1.000 | 0.894 | 0.886 | 0.882 | 6.0 | 6.7 | 6.0 | 0.93 |
| -1 | 0.920 | 0.920 | 0.920 | 0.894 | 0.867 | 0.898 | 6.2 | 5.8 | 6.2 | 0.95 |
| 0 | 0.880 | 0.920 | 0.880 | 0.896 | 0.873 | 0.899 | 7.4 | 7.3 | 7.4 | 0.95 |
| 1 | 0.818 | 0.818 | 0.818 | 0.884 | 0.865 | 0.888 | 8.2 | 7.7 | 8.2 | 0.97 |
| 2 | 0.905 | 0.952 | 0.905 | 0.884 | 0.871 | 0.888 | 5.1 | 6.0 | 5.1 | 0.97 |
| 3 | 0.967 | 0.967 | 1.000 | 0.896 | 0.884 | 0.904 | 6.1 | 6.0 | 6.1 | 0.95 |
| 4 | 0.857 | 0.857 | 0.886 | 0.893 | 0.877 | 0.904 | 7.2 | 7.4 | 7.2 | 0.96 |
| 5 | 0.957 | 0.870 | 0.957 | 0.888 | 0.876 | 0.899 | 5.7 | 6.0 | 5.7 | 0.96 |
| 7 | 0.778 | 0.889 | 0.778 | 0.887 | 0.891 | 0.895 | 8.0 | 7.0 | 8.0 | 0.97 |
| 10 | 0.885 | 0.923 | 0.885 | 0.884 | 0.903 | 0.896 | 8.3 | 6.2 | 8.3 | 0.97 |
| 15 | 0.967 | 0.933 | 0.967 | 0.898 | 0.917 | 0.906 | 4.4 | 7.3 | 4.4 | 0.97 |
| 20 | 0.957 | 1.000 | 0.957 | 0.924 | 0.920 | 0.928 | 6.0 | 6.6 | 6.0 | 0.99 |
| 30 | 0.958 | 0.917 | 0.958 | 0.882 | 0.890 | 0.882 | 5.0 | 5.2 | 5.0 | 1.00 |
| 40 | 0.875 | 0.938 | 0.875 | 0.918 | 0.903 | 0.922 | 6.4 | 6.2 | 6.4 | 0.93 |

### 90% coverage around the rate_shock event, scenario rate_shock (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 0.968 | 0.871 | 0.935 | 0.922 | 0.907 | 0.907 | 6.0 | 7.3 | 6.0 | 1.00 |
| -1 | 0.900 | 0.950 | 0.900 | 0.912 | 0.859 | 0.901 | 6.6 | 5.1 | 6.6 | 1.02 |
| 0 | 0.938 | 0.938 | 0.938 | 0.917 | 0.872 | 0.906 | 6.8 | 7.2 | 6.8 | 1.02 |
| 1 | 0.929 | 0.929 | 0.893 | 0.922 | 0.873 | 0.907 | 5.3 | 6.3 | 5.3 | 1.01 |
| 2 | 0.909 | 0.909 | 0.909 | 0.924 | 0.882 | 0.916 | 6.5 | 7.3 | 6.5 | 0.99 |
| 3 | 1.000 | 0.957 | 1.000 | 0.926 | 0.879 | 0.918 | 5.2 | 5.6 | 5.2 | 0.98 |
| 4 | 0.966 | 0.966 | 1.000 | 0.931 | 0.881 | 0.927 | 5.6 | 5.5 | 5.6 | 0.97 |
| 5 | 0.857 | 0.857 | 0.905 | 0.920 | 0.880 | 0.924 | 7.3 | 6.5 | 7.3 | 0.97 |
| 7 | 0.857 | 0.929 | 0.857 | 0.927 | 0.923 | 0.931 | 7.5 | 6.4 | 7.5 | 0.96 |
| 10 | 0.895 | 0.895 | 0.895 | 0.931 | 0.927 | 0.935 | 6.6 | 6.5 | 6.6 | 0.96 |
| 15 | 0.935 | 0.839 | 0.935 | 0.931 | 0.916 | 0.939 | 5.6 | 7.1 | 5.6 | 0.93 |
| 20 | 0.833 | 1.000 | 0.889 | 0.914 | 0.886 | 0.930 | 5.7 | 6.2 | 5.7 | 0.93 |
| 30 | 1.000 | 0.957 | 0.957 | 0.889 | 0.905 | 0.893 | 3.6 | 6.0 | 3.6 | 1.02 |
| 40 | 0.870 | 0.957 | 0.870 | 0.882 | 0.923 | 0.886 | 6.3 | 4.7 | 6.3 | 0.98 |
<!-- END GENERATED: events -->

### Rating actions (hier hold-outs by business days since the issuer's last action)

<!-- BEGIN GENERATED: rating_events -->
| scenario | since action bd | n | 90% coverage | Wilson | MAE bp |
| --- | --- | --- | --- | --- | --- |
| baseline | 0-5 | 8 | 0.500 | [0.215, 0.785] | 17.65 |
| baseline | 6-20 | 22 | 0.955 | [0.782, 0.992] | 8.59 |
| baseline | 21-60 | 81 | 0.864 | [0.773, 0.922] | 8.33 |
| baseline | none within 60 | 4870 | 0.905 | [0.896, 0.913] | 6.68 |
| downgrade_wave | 0-5 | 33 | 0.424 | [0.272, 0.592] | 16.30 |
| downgrade_wave | 6-20 | 77 | 0.779 | [0.675, 0.857] | 10.32 |
| downgrade_wave | 21-60 | 262 | 0.882 | [0.837, 0.915] | 7.35 |
| downgrade_wave | none within 60 | 4554 | 0.911 | [0.902, 0.919] | 6.39 |
<!-- END GENERATED: rating_events -->

### Hold-out MAE (bp) by group, baseline

<!-- BEGIN GENERATED: mae_groups -->
| group | n | hier | last_spread | last_price | matrix |
| --- | --- | --- | --- | --- | --- |
| all | 4981 | 6.73 | 10.54 | 14.47 | 20.35 |
| <=5 | 3252 | 5.85 | 6.70 | 8.76 | 17.24 |
| 6-20 | 1111 | 7.89 | 13.16 | 19.70 | 24.63 |
| 21-60 | 420 | 8.94 | 21.47 | 33.04 | 26.62 |
| >60 | 116 | 9.87 | 44.66 | 51.28 | 41.72 |
| never | 82 | 10.09 | 23.09 | 23.09 | 23.09 |
| illiquid (>60 and never) | 198 | 9.96 | 35.73 | 39.61 | 34.01 |
| AAA | 1949 | 5.98 | 8.02 | 11.50 | 17.97 |
| AA | 2260 | 7.00 | 11.03 | 14.85 | 20.52 |
| A | 617 | 7.23 | 13.21 | 16.54 | 21.08 |
| BBB | 147 | 9.78 | 23.19 | 37.18 | 36.10 |
| BB and below | 8 | 19.84 | 49.03 | 55.08 | 205.62 |
| AAA to AA- | 4209 | 6.53 | 9.63 | 13.30 | 19.34 |
| A+ to A- | 617 | 7.23 | 13.21 | 16.54 | 21.08 |
| BBB+ and below | 155 | 10.30 | 24.52 | 38.11 | 44.85 |
<!-- END GENERATED: mae_groups -->

### Hold-out 90% coverage by group, baseline (hier)

<!-- BEGIN GENERATED: cov_groups -->
| group | n | days | no interval | coverage | Wilson 95% | day-bootstrap 95% | spread width bp, mean / median | Winkler bp, mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all | 4981 | 190 | 0 | 0.904 | [0.895, 0.912] | [0.892, 0.914] | 28.7 / 25.7 | 39.1 |
| <=5 | 3252 | 190 | 0 | 0.901 | [0.890, 0.910] | [0.889, 0.912] | 24.5 / 24.1 | 34.2 |
| 6-20 | 1111 | 190 | 0 | 0.906 | [0.888, 0.922] | [0.889, 0.923] | 33.8 / 33.3 | 45.9 |
| 21-60 | 420 | 166 | 0 | 0.907 | [0.876, 0.931] | [0.877, 0.934] | 39.2 / 39.2 | 51.2 |
| >60 | 116 | 88 | 0 | 0.940 | [0.881, 0.970] | [0.890, 0.981] | 44.8 / 42.6 | 51.0 |
| never | 82 | 63 | 0 | 0.915 | [0.834, 0.958] | [0.852, 0.966] | 48.5 / 46.1 | 60.6 |
| illiquid (>60 and never) | 198 | 123 | 0 | 0.929 | [0.885, 0.957] | [0.890, 0.963] | 46.3 / 44.2 | 55.0 |
| AAA | 1949 | 190 | 0 | 0.920 | [0.907, 0.931] | [0.906, 0.934] | 27.0 / 24.8 | 35.9 |
| AA | 2260 | 190 | 0 | 0.898 | [0.885, 0.910] | [0.880, 0.913] | 29.2 / 26.1 | 40.3 |
| A | 617 | 190 | 0 | 0.890 | [0.863, 0.912] | [0.867, 0.913] | 29.4 / 25.7 | 39.8 |
| BBB | 147 | 116 | 0 | 0.837 | [0.769, 0.888] | [0.765, 0.902] | 37.1 / 35.2 | 55.1 |
| BB and below | 8 | 8 | 0 | 0.875 | [0.529, 0.978] | [0.556, 1.000] | 75.3 / 59.3 | 97.1 |
| AAA to AA- | 4209 | 190 | 0 | 0.908 | [0.899, 0.916] | [0.896, 0.920] | 28.2 / 25.5 | 38.3 |
| A+ to A- | 617 | 190 | 0 | 0.890 | [0.863, 0.912] | [0.867, 0.913] | 29.4 / 25.7 | 39.8 |
| BBB+ and below | 155 | 118 | 0 | 0.839 | [0.773, 0.888] | [0.772, 0.902] | 39.0 / 35.6 | 57.2 |
<!-- END GENERATED: cov_groups -->

### Fair-value coverage and widths at 90%, baseline (all live bond-days)

<!-- BEGIN GENERATED: fair -->
| method | n | fair coverage | Wilson 95% | day-bootstrap 95% | spread width bp, mean / median | yield width bp, mean / median | price width pts, mean / median |
| --- | --- | --- | --- | --- | --- | --- | --- |
| hier | 68756 | 0.954 | [0.952, 0.955] | [0.945, 0.960] | 38.8 / 37.3 | 38.0 / 36.7 | 1.21 / 1.01 |
| matrix | 68756 | 0.919 | [0.917, 0.921] | [0.902, 0.936] | 145.3 / 111.6 | 142.6 / 109.5 | 4.66 / 3.25 |
| last_spread | 68756 | 0.908 | [0.906, 0.910] | [0.895, 0.919] | 91.0 / 64.1 | 89.3 / 63.0 | 2.80 / 1.73 |
| last_price | 68756 | 0.910 | [0.908, 0.912] | [0.892, 0.926] | 115.6 / 98.7 | 113.4 / 96.6 | 3.63 / 2.40 |
<!-- END GENERATED: fair -->

## Benchmarks

From `uv run ivengine bench` (full mode) on the laptop on mains power with nothing else running; the
last column of the latency and scaling tables is the previous bench run (Step 07, same machine).

<!-- BEGIN GENERATED: bench -->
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
| 1000 | clean_price | 0.248 | 0.307 | 0.348 | 4.03e+06 | 1.14e+05 | 35.5 |
| 1000 | risk | 0.425 | 0.754 | 0.847 | 2.35e+06 | 6.69e+04 | 33.7 |
| 1000 | yield | 2.213 | 2.531 | 3.308 | 4.52e+05 | 2.09e+04 | 21.4 |
| 1000 | flow build (once) | 123.3 |  |  | 8.11e+03 |  |  |
| 10000 | clean_price | 5.784 | 8.933 | 9.019 | 1.73e+06 | 9.47e+04 | 17.9 |
| 10000 | risk | 9.336 | 11.564 | 13.954 | 1.07e+06 | 5.33e+04 | 19.3 |
| 10000 | yield | 45.991 | 50.506 | 54.729 | 2.17e+05 | 2.59e+04 | 7.5 |
| 10000 | flow build (once) | 1319.1 |  |  | 7.58e+03 |  |  |
| 100000 | clean_price | 67.510 | 71.777 | 72.310 | 1.48e+06 |  |  |
| 100000 | risk | 121.493 | 129.430 | 130.655 | 8.23e+05 |  |  |
| 100000 | yield | 539.419 | 571.752 | 576.204 | 1.85e+05 |  |  |
| 100000 | flow build (once) | 13988.8 |  |  | 7.15e+03 |  |  |

### Engine latency (horizon 120 business days)

| live bonds | timing | unit | n | p50 | p95 | p99 | previous bench p50 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 390 | value cold | s | 3 | 2.47 | 2.52 | 2.52 | 3.66 |
| 390 | value cold, no intervals | s | 3 | 0.68 | 0.78 | 0.79 | 0.91 |
| 390 | value warm | ms | 20 | 9.3 | 14.0 | 19.8 | 15.0 |
| 390 | value incremental | ms | 20 | 16.7 | 22.6 | 23.9 | 23.9 |
| 390 | holdout per day | ms | 20 | 17.5 | 28.4 | 28.7 | 32.3 |
| 390 | hold-out history in cold start (cold minus no intervals) | s |  | 1.79 |  |  | 72% of cold |
| 1767 | value cold | s | 1 | 4.78 | 4.78 | 4.78 | 5.58 |
| 1767 | value cold, no intervals | s | 1 | 1.53 | 1.53 | 1.53 | 1.55 |
| 1767 | value warm | ms | 10 | 38.2 | 44.7 | 46.8 | 44.7 |
| 1767 | value incremental | ms | 20 | 51.8 | 70.1 | 80.3 | 59.4 |
| 1767 | holdout per day | ms | 20 | 46.8 | 55.6 | 55.9 | 48.5 |
| 1767 | hold-out history in cold start (cold minus no intervals) | s |  | 3.26 |  |  | 68% of cold |
| 9259 | value cold | s | 1 | 20.33 | 20.33 | 20.33 | 21.95 |
| 9259 | value cold, no intervals | s | 1 | 6.31 | 6.31 | 6.31 | 6.74 |
| 9259 | value warm | ms | 10 | 209.5 | 363.4 | 453.7 | 225.9 |
| 9259 | value incremental | ms | 20 | 308.6 | 570.2 | 577.4 | 326.1 |
| 9259 | holdout per day | ms | 20 | 229.6 | 270.8 | 276.5 | 237.7 |
| 9259 | hold-out history in cold start (cold minus no intervals) | s |  | 14.02 |  |  | 69% of cold |

### Scaling exponent b (time ~ live bonds^b, p50)

| timing | b | previous bench b |
| --- | --- | --- |
| holdout_per_day | 0.81 | 0.64 |
| value_cold | 0.67 | 0.57 |
| value_cold_no_intervals | 0.71 | 0.64 |
| value_incremental | 0.92 | 0.83 |
| value_warm | 0.98 | 0.86 |

### Full backtest wall time per scenario (one task, 4 methods, sequential)

| scenario | seconds |
| --- | --- |
| baseline | 43.9 |
| calm | 43.4 |
| rate_shock | 43.5 |
| credit_stress | 43.8 |
| liquidity_drought | 38.6 |
| dirty_data | 44.1 |
| downgrade_wave | 46.3 |
| issuer_repricing | 45.1 |

Bench total: 532 s, mode full.
<!-- END GENERATED: bench -->
