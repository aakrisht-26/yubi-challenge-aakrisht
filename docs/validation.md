# Validation results

Walk-forward backtest, statistical tests and benchmarks for the engine. Definitions are in
docs/methodology.md sections 6.1 (level index), 13.5 (volatility filter), 14 (backtest) and 15
(benchmarks). Every number below comes from these commands, run on the commit that added this
file, with the laptop on AC power and nothing else running:

    uv run ivengine backtest --jobs 6 --out out/backtest
    uv run ivengine bench --out out/bench

The backtest output is deterministic: the same commit gives byte-identical metrics.json and CSV
files for any `--jobs`. Benchmark timings depend on the machine (environment table below).
"Step 05" columns are the previous run of this document, before the level index, the scenario
redefinition and the day-clustered intervals.

## Acceptance checks

The criteria were set before the evaluation runs. No parameter was tuned on evaluation days.

| check | criterion | result |
| --- | --- | --- |
| baseline 90%, full horizon | within 2 points of nominal | 0.898, Wilson [0.889, 0.906], day-bootstrap [0.883, 0.910], Kupiec p 0.588, day-clustered p 0.731: met |
| calm 90%, full horizon | within 2 points of nominal | 0.901, Wilson [0.892, 0.909], day-bootstrap [0.892, 0.909], Kupiec p 0.868, day-clustered p 0.869: met |
| credit_stress MAE | falls materially | hold-out 16.75 -> 7.79 bp, fair 28.08 -> 10.96 bp: met |
| credit_stress 90% width | falls materially | live yield width mean 200.6 -> 47.7 bp, hold-out spread width mean 144.9 -> 39.4 bp: met |
| hier vs last_spread | significantly better in every scenario | hold-out DM p <= 2e-4 in all 7 scenarios (credit_stress -10.58 bp [-16.93, -5.19], p 1.6e-4; it was -1.11 bp, p 0.36): met |
| 5 seeds, 90% | reported | baseline mean 0.903, sd 0.006, Kupiec p 0.025 to 0.667; calm mean 0.901, sd 0.003, Kupiec p 0.193 to 0.868; no seed rejected at 1% (one did in Step 05) |

## Findings

1. **The daily level index fixed the lag after market-wide jumps.**
   - On the 3x credit jump day, hold-out MAE is 73.8 bp (231.5 bp without the index) and on days
     +1 to +5 it is 24.9 bp (142.9 bp).
   - The jump day itself is still missed (90% coverage 0.000). The shrinkage n_eff / (n_eff +
     kappa), about 0.8 with 26 prints a day, leaves about a fifth of a +300% move for the next
     day. Coverage on days +1 to +5 pooled is 0.957.
   - The index also helps without jumps: calm hold-out MAE 6.91 -> 6.34 bp and baseline 8.65 ->
     6.77 bp. The level also drifts slowly with the common credit factor, which the 20-day
     half-life window used to smear.
2. **The post-stress over-width was mostly a symptom of the lag.**
   - baseline (1x jump): the stress factor peaks at 1.55 instead of 3.8, and 90% coverage on
     days +1 to +10 is 0.73 to 0.98, instead of 1.00 for weeks.
   - credit_stress (3x jump): coverage stays near 1.00 for about 30 days, with m_t decaying from
     3.3. The remaining jump-day error is large enough to raise the stress factor. Mean live 90%
     yield width over the horizon is 48 bp, against 209 bp without the index.
3. **Calibration is at nominal at every report level** (50, 80, 90, 95, 99%) in every scenario over the full horizon; the
   day-clustered test does not reject anywhere at 5%. The Step 05 deviations at 50% (0.525 in
   baseline) and 99% (0.986) are gone: 0.505 and 0.988. The only Kupiec rejection at 5% is
   credit_stress at 50% (0.515, p 0.030), and the day-clustered test there gives p 0.481: once
   same-day correlation is allowed for, it is not evidence of miscalibration.
4. **Why Christoffersen's independence test rejects, and what conformal guarantees.** Christoffersen tests whether a miss
   makes the next miss more likely in one time-ordered sequence. Here the sequence is every
   hold-out of every bond, ordered by date and then isin, so consecutive entries are mostly
   different bonds on the same day. On a common-shock day (the jump day of a credit stress) the
   point estimates of all bonds move together and their misses arrive in a run; the test reads
   that cross-sectional correlation as dependence. It rejects exactly in the scenarios with a
   large common shock: baseline (p 0.003 at 90%) and credit_stress (p 8e-9). It does not reject
   in calm, rate_shock, liquidity_drought, dirty_data or downgrade_wave (p 0.31 to 0.91 at 90%).
   Split conformal guarantees marginal coverage, averaged over the calibration draw, bonds and
   days, under exchangeability. It does not guarantee that misses are independent across bonds
   on the same day, and Wilson and Kupiec, which assume independent observations, are too narrow
   when they are not. The day-block bootstrap and the day-clustered test treat days as the unit
   of independent evidence: in credit_stress the 90% interval widens from Wilson [0.893, 0.909]
   to day-bootstrap [0.879, 0.923], and in calm the two agree.
5. **Scenario isolation.** Every stress preset is now calm plus one effect.
   - rate_shock is calm plus +150 bp on the curve. The engine refits the curve daily, so spread
     estimates and coverage are those of calm (6.35 vs 6.34 bp); only the last_price baseline is
     affected.
   - liquidity_drought (MAE 8.30 bp, 1,341 hold-outs) and dirty_data (7.01 bp) cost accuracy,
     not calibration.
6. **Ablations** (baseline):
   - The level index is now the largest single component (hold-out MAE 6.77 -> 8.65 bp without
     it). Then come the bond residual (7.91 bp without it) and the issuer effect (7.42 bp).
   - With the level index in place, the volatility filter changes little over the full horizon
     (coverage 0.898 vs 0.901, widths equal within 0.2 bp). It still matters around a jump: in
     credit_stress without the filter, rolling 10-day coverage falls to 0.64 against 0.81 with
     it.
   - Mondrian groups matter for fair-value coverage (0.902 without, 0.928 with).
7. **Widths: what 58.6 and 45.6 bp were.** In the Step 05 report both described the 90% interval
   in baseline, over different populations and in different units:
   - 45.6 bp was the mean 90% spread width over the 4,972 hold-outs, which are traded bonds on
     their trade days.
   - 58.6 bp was the mean 90% yield width over all 68,756 live bond-days, including stale and
     never-traded bonds, whose intervals are wider.
   - On the live population the spread-width mean was 59.8 bp, so almost all of the gap was the
     population; converting spreads to the bond's own yield compounding accounts for the last
     1.2 bp.
   - Every width column now states mean or median and comes from one function
     (`metrics.width_stats`). The same three figures in Step 05b are 28.9 (hold-out spread
     mean), 36.4 (live spread mean) and 35.7 bp (live yield mean).
8. **Benchmarks** on the idle machine are 1.3 to 1.9x faster than the Step 05 run, made right
   after a long backtest. Cold `value()` with intervals: 2.05 s at 390 live bonds (3.50 s in
   Step 05), 17.1 s at 9,259. Warm: 9.1 ms (13.9 ms) and 190 ms. On the 260-day default market a
   cold `value()` takes 5.3 to 5.7 s (9.5 s measured hot in Step 05; 4.8 s in Step 4, before the
   level index, whose per-fold recomputation adds work). Full backtest per scenario: 44 to 53 s
   (56 to 68 s).

## Tables

### Step 05 vs Step 05b: credit_stress (hier, seed 20261206)

Step 05 credit_stress was the baseline events plus a 3x credit jump; Step 05b credit_stress is calm plus the same 3x jump. The middle column (Step 05b code, level index off) separates the scenario change from the level index.

| metric | Step 05 | Step 05b, level index off | Step 05b |
| --- | --- | --- | --- |
| hold-out MAE bp | 16.75 | 16.89 | 7.79 |
| fair MAE bp | 28.08 |  | 10.96 |
| live 90% yield width bp, mean | 200.6 | 208.6 | 47.7 |
| hold-out 90% spread width bp, mean | 144.9 |  | 39.4 |
| 90% coverage | 0.908 | 0.913 | 0.901 |
| hier - last_spread bp [bootstrap 95%] | -1.11 [-3.24, 1.42] |  | -10.58 [-16.93, -5.19] |
| DM stat / p vs last_spread | -0.91 / 0.361 |  | -3.78 / 1.6e-04 |
| 90% coverage on the jump day (day 0) | 0.000 | 0.000 | 0.000 |
| 90% coverage, days +1 to +5 pooled | 0.970 | 0.979 | 0.957 |
| hold-out MAE bp on day 0 | 226.2 | 231.5 | 73.8 |
| hold-out MAE bp, days +1 to +5 | 145.8 | 142.9 | 24.9 |

### Step 05 vs Step 05b: full-horizon hold-out coverage per level (hier, seed 20261206)

| scenario | level | Step 05 coverage [Wilson] | Step 05 day-bootstrap | Step 05b coverage [Wilson] | Step 05b day-bootstrap | Step 05b day-clustered p |
| --- | --- | --- | --- | --- | --- | --- |
| baseline | 0.50 | 0.525 [0.511, 0.539] | not computed | 0.505 [0.491, 0.518] | [0.483, 0.524] | 0.654 |
| baseline | 0.80 | 0.813 [0.801, 0.823] | not computed | 0.798 [0.787, 0.809] | [0.781, 0.815] | 0.832 |
| baseline | 0.90 | 0.903 [0.895, 0.911] | not computed | 0.898 [0.889, 0.906] | [0.883, 0.910] | 0.731 |
| baseline | 0.95 | 0.948 [0.941, 0.953] | not computed | 0.951 [0.945, 0.957] | [0.940, 0.960] | 0.855 |
| baseline | 0.99 | 0.986 [0.983, 0.989] | not computed | 0.988 [0.985, 0.991] | [0.982, 0.992] | 0.438 |
| calm | 0.50 | 0.502 [0.488, 0.515] | not computed | 0.500 [0.486, 0.514] | [0.486, 0.515] | 0.968 |
| calm | 0.80 | 0.804 [0.793, 0.815] | not computed | 0.802 [0.791, 0.813] | [0.792, 0.813] | 0.677 |
| calm | 0.90 | 0.902 [0.893, 0.910] | not computed | 0.901 [0.892, 0.909] | [0.892, 0.909] | 0.869 |
| calm | 0.95 | 0.950 [0.943, 0.956] | not computed | 0.951 [0.945, 0.957] | [0.944, 0.958] | 0.672 |
| calm | 0.99 | 0.991 [0.988, 0.993] | not computed | 0.990 [0.987, 0.993] | [0.988, 0.993] | 0.715 |

### Step 05 vs Step 05b: 5 seeds (hier)

| scenario | seed | MAE bp 05 / 05b | 90% cov 05 / 05b | Kupiec p 05 / 05b | 05b day-bootstrap 95% | 05b day-clustered p | live 90% yield width mean bp 05 / 05b |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20261206 | 8.65 / 6.77 | 0.903 / 0.898 | 0.470 / 0.588 | [0.883, 0.910] | 0.731 | 58.6 / 35.7 |
| baseline | 20261207 | 10.44 / 7.29 | 0.901 / 0.903 | 0.773 / 0.528 | [0.889, 0.916] | 0.672 | 77.2 / 39.1 |
| baseline | 20261208 | 11.08 / 7.76 | 0.907 / 0.898 | 0.163 / 0.667 | [0.878, 0.917] | 0.826 | 74.3 / 38.6 |
| baseline | 20261209 | 10.59 / 7.54 | 0.903 / 0.906 | 0.524 / 0.148 | [0.890, 0.920] | 0.420 | 69.9 / 37.5 |
| baseline | 20261210 | 11.25 / 8.20 | 0.916 / 0.911 | 6.7e-04 / 0.025 | [0.896, 0.923] | 0.107 | 68.1 / 39.9 |
| calm | 20261206 | 6.91 / 6.34 | 0.902 / 0.901 | 0.651 / 0.868 | [0.892, 0.909] | 0.869 | 36.1 / 31.4 |
| calm | 20261207 | 6.95 / 6.73 | 0.898 / 0.901 | 0.665 / 0.852 | [0.890, 0.910] | 0.859 | 36.5 / 35.9 |
| calm | 20261208 | 7.10 / 7.23 | 0.891 / 0.898 | 0.062 / 0.681 | [0.885, 0.910] | 0.752 | 33.7 / 34.8 |
| calm | 20261209 | 7.07 / 6.96 | 0.901 / 0.906 | 0.903 / 0.193 | [0.896, 0.914] | 0.219 | 34.1 / 33.5 |
| calm | 20261210 | 7.65 / 7.59 | 0.906 / 0.902 | 0.168 / 0.676 | [0.889, 0.915] | 0.750 | 36.8 / 35.6 |

### Scenarios (seed 20261206, hier, evaluation days 70-259)

| scenario | hold-out MAE bp | fair MAE bp | n | 90% cov | Wilson 95% | day-bootstrap 95% | Kupiec p | day-clustered p | hold-out 90% spread width bp, mean / median | live 90% yield width bp, mean / median | fair 90% cov |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 6.77 | 8.87 | 4975 | 0.898 | [0.889, 0.906] | [0.883, 0.910] | 0.588 | 0.731 | 28.9 / 25.3 | 35.7 / 34.0 | 0.928 |
| calm | 6.34 | 6.99 | 4925 | 0.901 | [0.892, 0.909] | [0.892, 0.909] | 0.868 | 0.869 | 26.7 / 24.2 | 31.4 / 30.4 | 0.924 |
| rate_shock | 6.35 | 6.99 | 4925 | 0.901 | [0.892, 0.909] | [0.892, 0.909] | 0.868 | 0.870 | 26.7 / 24.2 | 31.3 / 30.4 | 0.924 |
| credit_stress | 7.79 | 10.96 | 4912 | 0.901 | [0.893, 0.909] | [0.879, 0.923] | 0.768 | 0.906 | 39.4 / 26.2 | 47.7 / 32.9 | 0.921 |
| liquidity_drought | 8.30 | 12.49 | 1341 | 0.899 | [0.882, 0.914] | [0.877, 0.919] | 0.935 | 0.950 | 33.7 / 32.5 | 43.1 / 40.1 | 0.889 |
| dirty_data | 7.01 | 7.30 | 4860 | 0.899 | [0.890, 0.907] | [0.890, 0.908] | 0.811 | 0.823 | 28.7 / 26.8 | 32.8 / 31.7 | 0.924 |
| downgrade_wave | 6.44 | 7.84 | 4926 | 0.899 | [0.890, 0.907] | [0.888, 0.909] | 0.762 | 0.807 | 26.9 / 24.8 | 33.1 / 32.0 | 0.912 |

### Without the level index and without the volatility filter (hier)

| scenario | MAE bp: full / no level index | 90% cov: full / no level index | live 90% yield width mean bp: full / no level index | 90% cov / Kupiec p, no vol filter |
| --- | --- | --- | --- | --- |
| baseline | 6.77 / 8.65 | 0.898 / 0.903 | 35.7 / 58.6 | 0.901 / 0.906 |
| rate_shock | 6.35 / 6.89 | 0.901 / 0.902 | 31.3 / 36.1 | 0.898 / 0.687 |
| credit_stress | 7.79 / 16.89 | 0.901 / 0.913 | 47.7 / 208.6 | 0.906 / 0.147 |

### Hold-out coverage per level (hier)

| scenario | level | n | coverage | Wilson 95% | day-bootstrap 95% | day-clustered p | spread width bp, mean / median | Winkler bp, mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 0.50 | 4975 | 0.505 | [0.491, 0.518] | [0.483, 0.524] | 0.654 | 10.7 / 9.7 | 22.0 |
| baseline | 0.80 | 4975 | 0.798 | [0.787, 0.809] | [0.781, 0.815] | 0.832 | 21.2 / 19.1 | 32.2 |
| baseline | 0.90 | 4975 | 0.898 | [0.889, 0.906] | [0.883, 0.910] | 0.731 | 28.9 / 25.3 | 40.1 |
| baseline | 0.95 | 4975 | 0.951 | [0.945, 0.957] | [0.940, 0.960] | 0.855 | 36.4 / 32.4 | 48.4 |
| baseline | 0.99 | 4975 | 0.988 | [0.985, 0.991] | [0.982, 0.992] | 0.438 | 59.4 / 51.5 | 76.5 |
| calm | 0.50 | 4925 | 0.500 | [0.486, 0.514] | [0.486, 0.515] | 0.968 | 10.3 / 9.3 | 20.5 |
| calm | 0.80 | 4925 | 0.802 | [0.791, 0.813] | [0.792, 0.813] | 0.677 | 20.2 / 18.2 | 29.4 |
| calm | 0.90 | 4925 | 0.901 | [0.892, 0.909] | [0.892, 0.909] | 0.869 | 26.7 / 24.2 | 35.8 |
| calm | 0.95 | 4925 | 0.951 | [0.945, 0.957] | [0.944, 0.958] | 0.672 | 33.1 / 30.3 | 42.6 |
| calm | 0.99 | 4925 | 0.990 | [0.987, 0.993] | [0.988, 0.993] | 0.715 | 46.8 / 42.6 | 63.1 |
| rate_shock | 0.50 | 4925 | 0.501 | [0.487, 0.515] | [0.486, 0.516] | 0.927 | 10.3 / 9.3 | 20.6 |
| rate_shock | 0.80 | 4925 | 0.802 | [0.791, 0.813] | [0.791, 0.813] | 0.686 | 20.2 / 18.2 | 29.4 |
| rate_shock | 0.90 | 4925 | 0.901 | [0.892, 0.909] | [0.892, 0.909] | 0.870 | 26.7 / 24.2 | 35.9 |
| rate_shock | 0.95 | 4925 | 0.951 | [0.945, 0.957] | [0.944, 0.958] | 0.670 | 33.2 / 30.3 | 42.7 |
| rate_shock | 0.99 | 4925 | 0.990 | [0.987, 0.993] | [0.988, 0.993] | 0.715 | 46.8 / 42.6 | 63.7 |
| credit_stress | 0.50 | 4912 | 0.515 | [0.501, 0.529] | [0.470, 0.563] | 0.481 | 13.5 / 9.4 | 26.2 |
| credit_stress | 0.80 | 4912 | 0.804 | [0.793, 0.815] | [0.770, 0.838] | 0.809 | 28.6 / 18.7 | 41.5 |
| credit_stress | 0.90 | 4912 | 0.901 | [0.893, 0.909] | [0.879, 0.923] | 0.906 | 39.4 / 26.2 | 54.7 |
| credit_stress | 0.95 | 4912 | 0.953 | [0.946, 0.958] | [0.939, 0.965] | 0.678 | 51.3 / 34.5 | 71.7 |
| credit_stress | 0.99 | 4912 | 0.988 | [0.984, 0.990] | [0.976, 0.995] | 0.676 | 188.3 / 54.9 | 252.0 |
| liquidity_drought | 0.50 | 1341 | 0.474 | [0.447, 0.500] | [0.445, 0.504] | 0.076 | 12.7 / 12.5 | 26.7 |
| liquidity_drought | 0.80 | 1341 | 0.790 | [0.768, 0.811] | [0.764, 0.815] | 0.464 | 26.3 / 25.1 | 38.0 |
| liquidity_drought | 0.90 | 1341 | 0.899 | [0.882, 0.914] | [0.877, 0.919] | 0.950 | 33.7 / 32.5 | 46.1 |
| liquidity_drought | 0.95 | 1341 | 0.943 | [0.930, 0.954] | [0.930, 0.955] | 0.301 | 43.4 / 41.5 | 54.2 |
| liquidity_drought | 0.99 | 1271 | 0.990 | [0.983, 0.994] | [0.984, 0.995] | 0.929 | 59.1 / 57.0 | 71.3 |
| dirty_data | 0.50 | 4860 | 0.499 | [0.485, 0.513] | [0.484, 0.514] | 0.915 | 10.8 / 10.1 | 23.0 |
| dirty_data | 0.80 | 4860 | 0.800 | [0.789, 0.811] | [0.788, 0.813] | 0.947 | 21.7 / 19.7 | 34.2 |
| dirty_data | 0.90 | 4860 | 0.899 | [0.890, 0.907] | [0.890, 0.908] | 0.823 | 28.7 / 26.8 | 43.7 |
| dirty_data | 0.95 | 4860 | 0.950 | [0.944, 0.956] | [0.943, 0.957] | 0.953 | 36.6 / 34.1 | 55.6 |
| dirty_data | 0.99 | 4860 | 0.991 | [0.988, 0.994] | [0.988, 0.994] | 0.360 | 79.6 / 79.3 | 107.2 |
| downgrade_wave | 0.50 | 4926 | 0.505 | [0.491, 0.519] | [0.493, 0.518] | 0.454 | 10.5 / 9.4 | 20.9 |
| downgrade_wave | 0.80 | 4926 | 0.799 | [0.787, 0.810] | [0.786, 0.812] | 0.857 | 20.1 / 18.1 | 30.0 |
| downgrade_wave | 0.90 | 4926 | 0.899 | [0.890, 0.907] | [0.888, 0.909] | 0.807 | 26.9 / 24.8 | 36.9 |
| downgrade_wave | 0.95 | 4926 | 0.951 | [0.945, 0.957] | [0.943, 0.959] | 0.750 | 33.2 / 30.6 | 44.0 |
| downgrade_wave | 0.99 | 4926 | 0.990 | [0.987, 0.993] | [0.985, 0.995] | 0.916 | 51.7 / 50.5 | 64.9 |

### Flag counts (hier, live bond-days)

| scenario | flag: count |
| --- | --- |
| baseline | RATING_EXTRAPOLATED:304, NEVER_TRADED:18205, STALE:19211, SPARSE_BUCKET:1750, GROUP_POOLED:35620 |
| calm | RATING_EXTRAPOLATED:190, NEVER_TRADED:18506, STALE:19622, SPARSE_BUCKET:781, GROUP_POOLED:36714, ALPHA_CLIPPED:66 |
| rate_shock | RATING_EXTRAPOLATED:190, NEVER_TRADED:18506, STALE:19622, SPARSE_BUCKET:781, GROUP_POOLED:36714, ALPHA_CLIPPED:66 |
| credit_stress | RATING_EXTRAPOLATED:202, NEVER_TRADED:18506, STALE:19766, SPARSE_BUCKET:988, GROUP_POOLED:36858, ALPHA_CLIPPED:117 |
| liquidity_drought | RATING_EXTRAPOLATED:985, NEVER_TRADED:33474, STALE:21953, SPARSE_BUCKET:5668, GROUP_POOLED:55474, INSUFFICIENT_CALIBRATION:4148 |
| dirty_data | RATING_EXTRAPOLATED:190, NEVER_TRADED:18540, STALE:19778, SPARSE_BUCKET:817, GROUP_POOLED:26241 |
| downgrade_wave | RATING_EXTRAPOLATED:190, NEVER_TRADED:18489, STALE:19347, SPARSE_BUCKET:1558, GROUP_POOLED:25203 |

### Accuracy tests: hier minus baseline (negative favours hier; Newey-West, 190 days)

| scenario | target | baseline | MAE hier bp | MAE baseline bp | diff bp | day-block bootstrap 95% | DM stat | DM p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | holdout | matrix | 6.77 | 20.18 | -13.41 | [-17.34, -10.49] | -8.41 | 4.0e-17 |
| baseline | holdout | last_spread | 6.77 | 10.43 | -3.66 | [-5.81, -1.91] | -3.93 | 8.6e-05 |
| baseline | holdout | last_price | 6.77 | 14.27 | -7.51 | [-9.61, -5.65] | -7.82 | 5.2e-15 |
| baseline | fair | matrix | 8.87 | 28.52 | -19.65 | [-22.78, -17.30] | -14.56 | 5.4e-48 |
| baseline | fair | last_spread | 8.87 | 22.29 | -13.43 | [-16.69, -10.46] | -8.63 | 6.4e-18 |
| baseline | fair | last_price | 8.87 | 29.45 | -20.58 | [-24.12, -17.57] | -12.79 | 1.9e-37 |
| calm | holdout | matrix | 6.34 | 16.13 | -9.79 | [-10.48, -9.17] | -29.96 | 3.4e-197 |
| calm | holdout | last_spread | 6.34 | 7.83 | -1.49 | [-1.79, -1.21] | -10.14 | 3.7e-24 |
| calm | holdout | last_price | 6.34 | 11.21 | -4.87 | [-5.55, -4.23] | -14.56 | 5.3e-48 |
| calm | fair | matrix | 6.99 | 24.20 | -17.20 | [-17.61, -16.78] | -88.63 | 0.0e+00 |
| calm | fair | last_spread | 6.99 | 15.16 | -8.17 | [-8.64, -7.73] | -38.41 | 0.0e+00 |
| calm | fair | last_price | 6.99 | 22.09 | -15.09 | [-16.55, -13.79] | -21.91 | 2.0e-106 |
| rate_shock | holdout | matrix | 6.35 | 16.13 | -9.79 | [-10.47, -9.16] | -29.98 | 1.9e-197 |
| rate_shock | holdout | last_spread | 6.35 | 7.84 | -1.49 | [-1.79, -1.21] | -10.12 | 4.3e-24 |
| rate_shock | holdout | last_price | 6.35 | 18.19 | -11.85 | [-16.70, -7.65] | -5.26 | 1.5e-07 |
| rate_shock | fair | matrix | 6.99 | 24.20 | -17.20 | [-17.60, -16.78] | -88.70 | 0.0e+00 |
| rate_shock | fair | last_spread | 6.99 | 15.17 | -8.17 | [-8.64, -7.73] | -38.40 | 0.0e+00 |
| rate_shock | fair | last_price | 6.99 | 37.15 | -30.16 | [-36.31, -24.51] | -10.87 | 1.5e-27 |
| credit_stress | holdout | matrix | 7.79 | 33.46 | -25.67 | [-42.82, -12.96] | -3.67 | 2.4e-04 |
| credit_stress | holdout | last_spread | 7.79 | 18.37 | -10.58 | [-16.93, -5.19] | -3.78 | 1.6e-04 |
| credit_stress | holdout | last_price | 7.79 | 20.83 | -13.05 | [-18.68, -8.43] | -5.21 | 1.9e-07 |
| credit_stress | fair | matrix | 10.96 | 46.31 | -35.35 | [-50.55, -22.81] | -5.18 | 2.2e-07 |
| credit_stress | fair | last_spread | 10.96 | 44.60 | -33.64 | [-47.61, -20.79] | -5.08 | 3.9e-07 |
| credit_stress | fair | last_price | 10.96 | 47.66 | -36.70 | [-49.87, -25.02] | -6.10 | 1.0e-09 |
| liquidity_drought | holdout | matrix | 8.30 | 15.53 | -7.23 | [-8.30, -6.22] | -14.28 | 3.0e-46 |
| liquidity_drought | holdout | last_spread | 8.30 | 10.22 | -1.92 | [-2.65, -1.22] | -5.91 | 3.5e-09 |
| liquidity_drought | holdout | last_price | 8.30 | 16.61 | -8.30 | [-11.91, -5.81] | -5.20 | 2.0e-07 |
| liquidity_drought | fair | matrix | 12.49 | 29.28 | -16.79 | [-17.68, -15.97] | -41.52 | 0.0e+00 |
| liquidity_drought | fair | last_spread | 12.49 | 24.35 | -11.86 | [-13.00, -10.91] | -23.50 | 3.9e-122 |
| liquidity_drought | fair | last_price | 12.49 | 31.78 | -19.29 | [-20.87, -17.90] | -27.08 | 1.5e-161 |
| dirty_data | holdout | matrix | 7.01 | 16.48 | -9.47 | [-10.17, -8.85] | -28.22 | 3.1e-175 |
| dirty_data | holdout | last_spread | 7.01 | 8.45 | -1.43 | [-1.75, -1.15] | -9.81 | 9.8e-23 |
| dirty_data | holdout | last_price | 7.01 | 11.86 | -4.84 | [-5.56, -4.19] | -13.88 | 8.9e-44 |
| dirty_data | fair | matrix | 7.30 | 24.32 | -17.02 | [-17.44, -16.60] | -86.07 | 0.0e+00 |
| dirty_data | fair | last_spread | 7.30 | 15.49 | -8.19 | [-8.61, -7.77] | -41.24 | 0.0e+00 |
| dirty_data | fair | last_price | 7.30 | 22.32 | -15.02 | [-16.50, -13.70] | -21.75 | 7.2e-105 |
| downgrade_wave | holdout | matrix | 6.44 | 16.42 | -9.97 | [-10.66, -9.30] | -30.01 | 6.9e-198 |
| downgrade_wave | holdout | last_spread | 6.44 | 8.32 | -1.88 | [-2.24, -1.54] | -10.88 | 1.5e-27 |
| downgrade_wave | holdout | last_price | 6.44 | 12.17 | -5.72 | [-7.90, -4.31] | -6.96 | 3.3e-12 |
| downgrade_wave | fair | matrix | 7.84 | 24.46 | -16.62 | [-17.27, -15.97] | -51.81 | 0.0e+00 |
| downgrade_wave | fair | last_spread | 7.84 | 17.01 | -9.17 | [-9.88, -8.50] | -28.12 | 5.7e-174 |
| downgrade_wave | fair | last_price | 7.84 | 22.13 | -14.30 | [-15.55, -13.11] | -24.15 | 6.9e-129 |

### Interval tests (hier, hold-outs)

| scenario | variant | level | n | misses | miss rate | Kupiec p | day-clustered stat | day-clustered p | Christoffersen ind LR | ind p | cc p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | full | 0.5 | 4975 | 2465 | 0.4955 | 0.523 | 0.45 | 0.654 | 1.41 | 0.236 | 0.404 |
| baseline | full | 0.8 | 4975 | 1004 | 0.2018 | 0.750 | -0.21 | 0.832 | 5.25 | 0.022 | 0.069 |
| baseline | full | 0.9 | 4975 | 509 | 0.1023 | 0.588 | -0.34 | 0.731 | 8.65 | 0.003 | 0.011 |
| baseline | full | 0.95 | 4975 | 244 | 0.0490 | 0.757 | 0.18 | 0.855 | 12.29 | 4.5e-04 | 0.002 |
| baseline | full | 0.99 | 4975 | 60 | 0.0121 | 0.157 | -0.78 | 0.438 | 11.41 | 7.3e-04 | 0.001 |
| calm | full | 0.5 | 4925 | 2461 | 0.4997 | 0.966 | 0.04 | 0.968 | 0.03 | 0.864 | 0.985 |
| calm | full | 0.8 | 4925 | 974 | 0.1978 | 0.695 | 0.42 | 0.677 | 1.87 | 0.172 | 0.364 |
| calm | full | 0.9 | 4925 | 489 | 0.0993 | 0.868 | 0.16 | 0.869 | 1.02 | 0.313 | 0.593 |
| calm | full | 0.95 | 4925 | 239 | 0.0485 | 0.634 | 0.42 | 0.672 | 0.02 | 0.902 | 0.886 |
| calm | full | 0.99 | 4925 | 47 | 0.0095 | 0.745 | 0.37 | 0.715 | 0.51 | 0.474 | 0.734 |
| rate_shock | full | 0.5 | 4925 | 2459 | 0.4993 | 0.921 | 0.09 | 0.927 | 0.05 | 0.820 | 0.970 |
| rate_shock | full | 0.8 | 4925 | 974 | 0.1978 | 0.695 | 0.40 | 0.686 | 2.12 | 0.145 | 0.321 |
| rate_shock | full | 0.9 | 4925 | 489 | 0.0993 | 0.868 | 0.16 | 0.870 | 1.02 | 0.313 | 0.593 |
| rate_shock | full | 0.95 | 4925 | 239 | 0.0485 | 0.634 | 0.43 | 0.670 | 0.18 | 0.671 | 0.816 |
| rate_shock | full | 0.99 | 4925 | 47 | 0.0095 | 0.745 | 0.37 | 0.715 | 0.51 | 0.474 | 0.734 |
| credit_stress | full | 0.5 | 4912 | 2380 | 0.4845 | 0.030 | 0.70 | 0.481 | 31.12 | 2.4e-08 | 1.7e-08 |
| credit_stress | full | 0.8 | 4912 | 963 | 0.1961 | 0.488 | 0.24 | 0.809 | 38.00 | 7.1e-10 | 4.4e-09 |
| credit_stress | full | 0.9 | 4912 | 485 | 0.0987 | 0.768 | 0.12 | 0.906 | 33.24 | 8.1e-09 | 5.8e-08 |
| credit_stress | full | 0.95 | 4912 | 232 | 0.0472 | 0.369 | 0.42 | 0.678 | 44.50 | 2.5e-11 | 1.5e-10 |
| credit_stress | full | 0.99 | 4912 | 60 | 0.0122 | 0.132 | -0.42 | 0.676 | 160.66 | 8.1e-37 | 4.2e-36 |
| liquidity_drought | full | 0.5 | 1341 | 706 | 0.5265 | 0.052 | -1.78 | 0.076 | 0.00 | 0.962 | 0.152 |
| liquidity_drought | full | 0.8 | 1341 | 281 | 0.2095 | 0.385 | -0.73 | 0.464 | 1.83 | 0.177 | 0.275 |
| liquidity_drought | full | 0.9 | 1341 | 135 | 0.1007 | 0.935 | -0.06 | 0.950 | 0.01 | 0.905 | 0.990 |
| liquidity_drought | full | 0.95 | 1341 | 76 | 0.0567 | 0.272 | -1.03 | 0.301 | 0.50 | 0.482 | 0.427 |
| liquidity_drought | full | 0.99 | 1271 | 13 | 0.0102 | 0.935 | -0.09 | 0.929 | 0.27 | 0.604 | 0.871 |
| dirty_data | full | 0.5 | 4860 | 2434 | 0.5008 | 0.909 | -0.11 | 0.915 | 0.62 | 0.430 | 0.728 |
| dirty_data | full | 0.8 | 4860 | 970 | 0.1996 | 0.943 | 0.07 | 0.947 | 0.70 | 0.403 | 0.703 |
| dirty_data | full | 0.9 | 4860 | 491 | 0.1010 | 0.811 | -0.22 | 0.823 | 0.14 | 0.708 | 0.906 |
| dirty_data | full | 0.95 | 4860 | 242 | 0.0498 | 0.947 | 0.06 | 0.953 | 0.10 | 0.746 | 0.947 |
| dirty_data | full | 0.99 | 4860 | 42 | 0.0086 | 0.330 | 0.92 | 0.360 | 0.77 | 0.380 | 0.423 |
| downgrade_wave | full | 0.5 | 4926 | 2439 | 0.4951 | 0.494 | 0.75 | 0.454 | 0.65 | 0.421 | 0.572 |
| downgrade_wave | full | 0.8 | 4926 | 991 | 0.2012 | 0.836 | -0.18 | 0.857 | 0.05 | 0.831 | 0.957 |
| downgrade_wave | full | 0.9 | 4926 | 499 | 0.1013 | 0.762 | -0.24 | 0.807 | 0.47 | 0.492 | 0.754 |
| downgrade_wave | full | 0.95 | 4926 | 240 | 0.0487 | 0.679 | 0.32 | 0.750 | 0.01 | 0.926 | 0.914 |
| downgrade_wave | full | 0.99 | 4926 | 48 | 0.0097 | 0.856 | 0.11 | 0.916 | 0.47 | 0.494 | 0.779 |
| baseline | no_level_index | 0.5 | 4972 | 2363 | 0.4753 | 4.8e-04 | 0.86 | 0.391 | 90.10 | 2.3e-21 | 6.2e-23 |
| baseline | no_level_index | 0.8 | 4972 | 932 | 0.1874 | 0.026 | 0.62 | 0.535 | 88.31 | 5.6e-21 | 5.6e-21 |
| baseline | no_level_index | 0.9 | 4972 | 482 | 0.0969 | 0.470 | 0.22 | 0.824 | 62.28 | 3.0e-15 | 2.3e-14 |
| baseline | no_level_index | 0.95 | 4972 | 261 | 0.0525 | 0.423 | -0.27 | 0.791 | 59.21 | 1.4e-14 | 1.0e-13 |
| baseline | no_level_index | 0.99 | 4972 | 68 | 0.0137 | 0.014 | -0.71 | 0.481 | 119.97 | 6.4e-28 | 4.2e-28 |
| baseline | no_issuer | 0.5 | 4979 | 2460 | 0.4941 | 0.403 | 0.51 | 0.611 | 4.13 | 0.042 | 0.090 |
| baseline | no_issuer | 0.8 | 4979 | 976 | 0.1960 | 0.482 | 0.45 | 0.653 | 9.40 | 0.002 | 0.007 |
| baseline | no_issuer | 0.9 | 4979 | 479 | 0.0962 | 0.369 | 0.58 | 0.561 | 6.20 | 0.013 | 0.030 |
| baseline | no_issuer | 0.95 | 4979 | 230 | 0.0462 | 0.212 | 0.75 | 0.456 | 8.88 | 0.003 | 0.005 |
| baseline | no_issuer | 0.99 | 4979 | 51 | 0.0102 | 0.864 | -0.12 | 0.908 | 14.45 | 1.4e-04 | 7.2e-04 |
| baseline | no_residual | 0.5 | 4975 | 2449 | 0.4923 | 0.275 | 0.88 | 0.377 | 7.32 | 0.007 | 0.014 |
| baseline | no_residual | 0.8 | 4975 | 971 | 0.1952 | 0.394 | 0.66 | 0.511 | 7.34 | 0.007 | 0.018 |
| baseline | no_residual | 0.9 | 4975 | 495 | 0.0995 | 0.906 | 0.08 | 0.937 | 14.77 | 1.2e-04 | 6.2e-04 |
| baseline | no_residual | 0.95 | 4975 | 237 | 0.0476 | 0.441 | 0.47 | 0.641 | 14.06 | 1.8e-04 | 6.6e-04 |
| baseline | no_residual | 0.99 | 4975 | 54 | 0.0109 | 0.550 | -0.35 | 0.723 | 5.19 | 0.023 | 0.062 |
| baseline | no_vol_filter | 0.5 | 4975 | 2466 | 0.4957 | 0.542 | 0.48 | 0.632 | 1.84 | 0.175 | 0.331 |
| baseline | no_vol_filter | 0.8 | 4975 | 995 | 0.2000 | 1.000 | -0.00 | 1.000 | 5.17 | 0.023 | 0.075 |
| baseline | no_vol_filter | 0.9 | 4975 | 495 | 0.0995 | 0.906 | 0.06 | 0.949 | 11.66 | 6.4e-04 | 0.003 |
| baseline | no_vol_filter | 0.95 | 4975 | 241 | 0.0484 | 0.612 | 0.25 | 0.806 | 23.05 | 1.6e-06 | 8.7e-06 |
| baseline | no_vol_filter | 0.99 | 4975 | 57 | 0.0115 | 0.313 | -0.60 | 0.547 | 4.65 | 0.031 | 0.059 |
| baseline | no_mondrian | 0.5 | 4975 | 2448 | 0.4921 | 0.263 | 0.79 | 0.427 | 0.10 | 0.747 | 0.507 |
| baseline | no_mondrian | 0.8 | 4975 | 974 | 0.1958 | 0.455 | 0.51 | 0.610 | 3.27 | 0.071 | 0.148 |
| baseline | no_mondrian | 0.9 | 4975 | 489 | 0.0983 | 0.687 | 0.26 | 0.793 | 8.37 | 0.004 | 0.014 |
| baseline | no_mondrian | 0.95 | 4975 | 242 | 0.0486 | 0.659 | 0.25 | 0.801 | 20.54 | 5.8e-06 | 3.1e-05 |
| baseline | no_mondrian | 0.99 | 4975 | 54 | 0.0109 | 0.550 | -0.31 | 0.754 | 18.22 | 2.0e-05 | 9.2e-05 |
| baseline | no_aci | 0.5 | 4975 | 2470 | 0.4965 | 0.620 | 0.35 | 0.725 | 0.72 | 0.397 | 0.617 |
| baseline | no_aci | 0.8 | 4975 | 1012 | 0.2034 | 0.548 | -0.41 | 0.680 | 4.01 | 0.045 | 0.113 |
| baseline | no_aci | 0.9 | 4975 | 519 | 0.1043 | 0.313 | -0.64 | 0.519 | 10.03 | 0.002 | 0.004 |
| baseline | no_aci | 0.95 | 4975 | 248 | 0.0498 | 0.961 | 0.03 | 0.979 | 11.35 | 7.6e-04 | 0.003 |
| baseline | no_aci | 0.99 | 4975 | 62 | 0.0125 | 0.093 | -0.76 | 0.449 | 15.06 | 1.0e-04 | 1.3e-04 |
| rate_shock | no_vol_filter | 0.5 | 4925 | 2478 | 0.5031 | 0.659 | -0.38 | 0.703 | 0.32 | 0.571 | 0.772 |
| rate_shock | no_vol_filter | 0.8 | 4925 | 1001 | 0.2032 | 0.569 | -0.58 | 0.559 | 2.34 | 0.126 | 0.264 |
| rate_shock | no_vol_filter | 0.9 | 4925 | 501 | 0.1017 | 0.687 | -0.40 | 0.689 | 0.86 | 0.355 | 0.601 |
| rate_shock | no_vol_filter | 0.95 | 4925 | 244 | 0.0495 | 0.883 | 0.13 | 0.895 | 0.72 | 0.395 | 0.688 |
| rate_shock | no_vol_filter | 0.99 | 4925 | 48 | 0.0097 | 0.857 | 0.19 | 0.851 | 0.47 | 0.494 | 0.779 |
| rate_shock | no_level_index | 0.5 | 4924 | 2451 | 0.4978 | 0.754 | 0.23 | 0.817 | 2.41 | 0.121 | 0.285 |
| rate_shock | no_level_index | 0.8 | 4924 | 966 | 0.1962 | 0.502 | 0.42 | 0.674 | 7.84 | 0.005 | 0.016 |
| rate_shock | no_level_index | 0.9 | 4924 | 484 | 0.0983 | 0.689 | 0.31 | 0.753 | 6.42 | 0.011 | 0.037 |
| rate_shock | no_level_index | 0.95 | 4924 | 246 | 0.0500 | 0.990 | 0.01 | 0.992 | 3.53 | 0.060 | 0.171 |
| rate_shock | no_level_index | 0.99 | 4924 | 45 | 0.0091 | 0.538 | 0.62 | 0.532 | 3.26 | 0.071 | 0.162 |
| credit_stress | no_vol_filter | 0.5 | 4912 | 2389 | 0.4864 | 0.056 | 0.92 | 0.356 | 6.56 | 0.010 | 0.006 |
| credit_stress | no_vol_filter | 0.8 | 4912 | 924 | 0.1881 | 0.036 | 0.75 | 0.451 | 36.90 | 1.2e-09 | 1.1e-09 |
| credit_stress | no_vol_filter | 0.9 | 4912 | 461 | 0.0939 | 0.147 | 0.45 | 0.650 | 66.51 | 3.5e-16 | 1.3e-15 |
| credit_stress | no_vol_filter | 0.95 | 4912 | 227 | 0.0462 | 0.218 | 0.35 | 0.726 | 88.94 | 4.1e-21 | 2.3e-20 |
| credit_stress | no_vol_filter | 0.99 | 4912 | 58 | 0.0118 | 0.216 | -0.34 | 0.733 | 165.26 | 8.0e-38 | 6.1e-37 |
| credit_stress | no_level_index | 0.5 | 4879 | 2297 | 0.4708 | 4.5e-05 | 0.75 | 0.452 | 318.18 | 3.6e-71 | 2.0e-73 |
| credit_stress | no_level_index | 0.8 | 4879 | 910 | 0.1865 | 0.018 | 0.59 | 0.554 | 116.32 | 4.0e-27 | 3.3e-27 |
| credit_stress | no_level_index | 0.9 | 4879 | 425 | 0.0871 | 0.002 | 0.99 | 0.323 | 63.07 | 2.0e-15 | 1.9e-16 |
| credit_stress | no_level_index | 0.95 | 4879 | 215 | 0.0441 | 0.052 | 0.68 | 0.497 | 79.03 | 6.1e-19 | 1.1e-18 |
| credit_stress | no_level_index | 0.99 | 4879 | 57 | 0.0117 | 0.250 | -0.29 | 0.768 | 167.29 | 2.9e-38 | 2.4e-37 |

### Robustness: 5 seeds (20261206 to 20261210)

| scenario | metric | mean | sd | min | max |
| --- | --- | --- | --- | --- | --- |
| baseline | mae_holdout_bp | 7.5122 | 0.5320 | 6.7683 | 8.1963 |
| baseline | mae_fair_bp | 9.0667 | 1.0804 | 7.8187 | 10.1866 |
| baseline | cov50 | 0.5071 | 0.0076 | 0.4956 | 0.5148 |
| baseline | cov80 | 0.8051 | 0.0062 | 0.7982 | 0.8130 |
| baseline | cov90 | 0.9031 | 0.0055 | 0.8977 | 0.9105 |
| baseline | cov90_dk_p | 0.5512 | 0.2902 | 0.1071 | 0.8259 |
| baseline | holdout_width90_spread_bp_mean | 32.2692 | 2.6137 | 28.8664 | 36.1412 |
| baseline | winkler90_bp_mean | 44.0604 | 2.9192 | 40.0541 | 48.2341 |
| baseline | cov95 | 0.9525 | 0.0041 | 0.9479 | 0.9585 |
| baseline | cov99 | 0.9899 | 0.0013 | 0.9879 | 0.9910 |
| baseline | fair_cov90 | 0.9237 | 0.0177 | 0.9049 | 0.9413 |
| baseline | live_width90_yield_bp_mean | 38.1534 | 1.6360 | 35.6669 | 39.8786 |
| baseline | live_width90_yield_bp_median | 35.5485 | 1.4822 | 34.0254 | 38.0177 |
| baseline | kupiec_p90 | 0.3912 | 0.2858 | 0.0248 | 0.6669 |
| baseline | mae_diff_vs_last_spread_bp | -4.5903 | 0.7310 | -5.4584 | -3.6580 |
| baseline | mae_diff_vs_matrix_bp | -15.0548 | 1.2595 | -16.8104 | -13.4070 |
| calm | mae_holdout_bp | 6.9711 | 0.4771 | 6.3377 | 7.5919 |
| calm | mae_fair_bp | 7.7066 | 0.5534 | 6.9915 | 8.3982 |
| calm | cov50 | 0.5014 | 0.0070 | 0.4902 | 0.5086 |
| calm | cov80 | 0.8026 | 0.0044 | 0.7952 | 0.8060 |
| calm | cov90 | 0.9014 | 0.0028 | 0.8980 | 0.9057 |
| calm | cov90_dk_p | 0.6901 | 0.2692 | 0.2192 | 0.8692 |
| calm | holdout_width90_spread_bp_mean | 29.4420 | 2.0384 | 26.6823 | 32.1573 |
| calm | winkler90_bp_mean | 39.8697 | 2.6943 | 35.8244 | 43.0609 |
| calm | cov95 | 0.9506 | 0.0025 | 0.9475 | 0.9529 |
| calm | cov99 | 0.9906 | 0.0003 | 0.9904 | 0.9911 |
| calm | fair_cov90 | 0.9243 | 0.0059 | 0.9193 | 0.9338 |
| calm | live_width90_yield_bp_mean | 34.2062 | 1.8402 | 31.3648 | 35.8820 |
| calm | live_width90_yield_bp_median | 32.8531 | 1.6645 | 30.4447 | 34.3423 |
| calm | kupiec_p90 | 0.6540 | 0.2735 | 0.1926 | 0.8678 |
| calm | mae_diff_vs_last_spread_bp | -1.2744 | 0.1505 | -1.4885 | -1.1301 |
| calm | mae_diff_vs_matrix_bp | -10.1625 | 0.7218 | -11.4081 | -9.5652 |

### Per seed (hier)

| scenario | seed | hold-out MAE bp | 90% cov | Wilson 95% | day-bootstrap 95% | Kupiec p | day-clustered p | live 90% yield width mean bp |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 20261206 | 6.77 | 0.898 | [0.889, 0.906] | [0.883, 0.910] | 0.588 | 0.731 | 35.7 |
| baseline | 20261207 | 7.29 | 0.903 | [0.893, 0.912] | [0.889, 0.916] | 0.528 | 0.672 | 39.1 |
| baseline | 20261208 | 7.76 | 0.898 | [0.888, 0.907] | [0.878, 0.917] | 0.667 | 0.826 | 38.6 |
| baseline | 20261209 | 7.54 | 0.906 | [0.898, 0.914] | [0.890, 0.920] | 0.148 | 0.420 | 37.5 |
| baseline | 20261210 | 8.20 | 0.911 | [0.901, 0.919] | [0.896, 0.923] | 0.025 | 0.107 | 39.9 |
| calm | 20261206 | 6.34 | 0.901 | [0.892, 0.909] | [0.892, 0.909] | 0.868 | 0.869 | 31.4 |
| calm | 20261207 | 6.73 | 0.901 | [0.891, 0.910] | [0.890, 0.910] | 0.852 | 0.859 | 35.9 |
| calm | 20261208 | 7.23 | 0.898 | [0.888, 0.907] | [0.885, 0.910] | 0.681 | 0.752 | 34.8 |
| calm | 20261209 | 6.96 | 0.906 | [0.897, 0.914] | [0.896, 0.914] | 0.193 | 0.219 | 33.5 |
| calm | 20261210 | 7.59 | 0.902 | [0.892, 0.911] | [0.889, 0.915] | 0.676 | 0.750 | 35.6 |

### Ablations (baseline, seed 20261206, hier)

| variant | hold-out MAE bp | fair MAE bp | 50% | 80% | 90% | 95% | 99% | 90% day-bootstrap | Kupiec p 90 | hold-out 90% spread width mean bp | live 90% yield width mean bp | Winkler 90 mean bp | fair 90% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| full | 6.77 | 8.87 | 0.505 | 0.798 | 0.898 | 0.951 | 0.988 | [0.883, 0.910] | 0.588 | 28.9 | 35.7 | 40.1 | 0.928 |
| no_level_index | 8.65 | 11.99 | 0.525 | 0.813 | 0.903 | 0.948 | 0.986 | [0.873, 0.929] | 0.470 | 45.6 | 58.6 | 61.8 | 0.928 |
| no_issuer | 7.42 | 9.69 | 0.506 | 0.804 | 0.904 | 0.954 | 0.990 | [0.890, 0.916] | 0.369 | 32.0 | 40.4 | 43.8 | 0.913 |
| no_residual | 7.91 | 9.57 | 0.508 | 0.805 | 0.901 | 0.952 | 0.989 | [0.887, 0.912] | 0.906 | 34.2 | 38.5 | 45.3 | 0.924 |
| no_vol_filter | 6.77 | 8.87 | 0.504 | 0.800 | 0.901 | 0.952 | 0.989 | [0.884, 0.914] | 0.906 | 28.7 | 35.7 | 40.0 | 0.930 |
| no_mondrian | 6.77 | 8.87 | 0.508 | 0.804 | 0.902 | 0.951 | 0.989 | [0.888, 0.914] | 0.687 | 29.0 | 32.0 | 40.5 | 0.902 |
| no_aci | 6.77 | 8.87 | 0.504 | 0.797 | 0.896 | 0.950 | 0.988 | [0.882, 0.908] | 0.313 | 28.5 | 34.2 | 40.0 | 0.919 |

### Calibration curve, baseline (hold-out coverage; n = 4975)

| nominal | hier | hier Wilson | hier day-bootstrap | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.049 | [0.044, 0.056] | [0.043, 0.056] | 0.055 | 0.048 | 0.055 | 0.054 |
| 0.10 | 0.098 | [0.090, 0.106] | [0.087, 0.109] | 0.109 | 0.098 | 0.106 | 0.110 |
| 0.15 | 0.150 | [0.141, 0.161] | [0.137, 0.163] | 0.162 | 0.149 | 0.156 | 0.166 |
| 0.20 | 0.202 | [0.191, 0.213] | [0.187, 0.215] | 0.215 | 0.199 | 0.211 | 0.221 |
| 0.25 | 0.249 | [0.237, 0.261] | [0.234, 0.263] | 0.265 | 0.250 | 0.265 | 0.275 |
| 0.30 | 0.304 | [0.291, 0.316] | [0.288, 0.318] | 0.315 | 0.299 | 0.319 | 0.334 |
| 0.35 | 0.355 | [0.342, 0.369] | [0.336, 0.373] | 0.366 | 0.349 | 0.373 | 0.390 |
| 0.40 | 0.405 | [0.392, 0.419] | [0.386, 0.424] | 0.415 | 0.396 | 0.421 | 0.441 |
| 0.45 | 0.454 | [0.440, 0.468] | [0.434, 0.473] | 0.462 | 0.446 | 0.471 | 0.488 |
| 0.50 | 0.505 | [0.491, 0.518] | [0.483, 0.524] | 0.508 | 0.497 | 0.523 | 0.543 |
| 0.55 | 0.552 | [0.538, 0.566] | [0.530, 0.573] | 0.557 | 0.548 | 0.575 | 0.597 |
| 0.60 | 0.602 | [0.588, 0.615] | [0.581, 0.622] | 0.602 | 0.602 | 0.623 | 0.647 |
| 0.65 | 0.652 | [0.639, 0.665] | [0.632, 0.673] | 0.647 | 0.650 | 0.677 | 0.697 |
| 0.70 | 0.700 | [0.687, 0.712] | [0.681, 0.718] | 0.696 | 0.698 | 0.723 | 0.745 |
| 0.75 | 0.749 | [0.737, 0.761] | [0.730, 0.768] | 0.740 | 0.750 | 0.775 | 0.796 |
| 0.80 | 0.798 | [0.787, 0.809] | [0.781, 0.815] | 0.791 | 0.802 | 0.822 | 0.839 |
| 0.85 | 0.848 | [0.838, 0.858] | [0.831, 0.864] | 0.842 | 0.846 | 0.874 | 0.886 |
| 0.90 | 0.898 | [0.889, 0.906] | [0.883, 0.910] | 0.897 | 0.893 | 0.919 | 0.928 |
| 0.95 | 0.951 | [0.945, 0.957] | [0.940, 0.960] | 0.947 | 0.948 | 0.959 | 0.964 |
| 0.99 | 0.988 | [0.985, 0.991] | [0.982, 0.992] | 0.986 | 0.987 | 0.991 | 0.986 |

### Calibration curve, calm (hold-out coverage; n = 4925)

| nominal | hier | hier Wilson | hier day-bootstrap | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.051 | [0.045, 0.057] | [0.045, 0.057] | 0.051 | 0.050 | 0.054 | 0.055 |
| 0.10 | 0.103 | [0.095, 0.112] | [0.095, 0.111] | 0.099 | 0.098 | 0.105 | 0.113 |
| 0.15 | 0.152 | [0.142, 0.162] | [0.142, 0.162] | 0.148 | 0.147 | 0.155 | 0.167 |
| 0.20 | 0.202 | [0.191, 0.213] | [0.190, 0.213] | 0.197 | 0.200 | 0.202 | 0.214 |
| 0.25 | 0.251 | [0.239, 0.264] | [0.238, 0.265] | 0.246 | 0.250 | 0.254 | 0.272 |
| 0.30 | 0.300 | [0.288, 0.313] | [0.288, 0.313] | 0.296 | 0.297 | 0.302 | 0.323 |
| 0.35 | 0.351 | [0.338, 0.365] | [0.338, 0.365] | 0.348 | 0.350 | 0.351 | 0.377 |
| 0.40 | 0.401 | [0.387, 0.415] | [0.386, 0.416] | 0.399 | 0.400 | 0.400 | 0.428 |
| 0.45 | 0.452 | [0.438, 0.466] | [0.436, 0.468] | 0.447 | 0.449 | 0.449 | 0.482 |
| 0.50 | 0.500 | [0.486, 0.514] | [0.486, 0.515] | 0.500 | 0.498 | 0.497 | 0.541 |
| 0.55 | 0.550 | [0.536, 0.564] | [0.535, 0.566] | 0.550 | 0.550 | 0.543 | 0.597 |
| 0.60 | 0.601 | [0.587, 0.615] | [0.586, 0.617] | 0.601 | 0.600 | 0.596 | 0.652 |
| 0.65 | 0.652 | [0.638, 0.665] | [0.636, 0.667] | 0.653 | 0.650 | 0.639 | 0.702 |
| 0.70 | 0.703 | [0.690, 0.715] | [0.690, 0.716] | 0.699 | 0.699 | 0.690 | 0.750 |
| 0.75 | 0.752 | [0.740, 0.764] | [0.740, 0.764] | 0.750 | 0.749 | 0.742 | 0.796 |
| 0.80 | 0.802 | [0.791, 0.813] | [0.792, 0.813] | 0.800 | 0.802 | 0.794 | 0.842 |
| 0.85 | 0.853 | [0.842, 0.862] | [0.843, 0.862] | 0.848 | 0.848 | 0.848 | 0.886 |
| 0.90 | 0.901 | [0.892, 0.909] | [0.892, 0.909] | 0.898 | 0.894 | 0.899 | 0.924 |
| 0.95 | 0.951 | [0.945, 0.957] | [0.944, 0.958] | 0.951 | 0.947 | 0.950 | 0.967 |
| 0.99 | 0.990 | [0.987, 0.993] | [0.988, 0.993] | 0.991 | 0.990 | 0.990 | 0.994 |

### Calibration curve, credit_stress (hold-out coverage; n = 4912)

| nominal | hier | hier Wilson | hier day-bootstrap | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.053 | [0.047, 0.060] | [0.045, 0.061] | 0.055 | 0.058 | 0.061 | 0.060 |
| 0.10 | 0.110 | [0.101, 0.119] | [0.096, 0.125] | 0.110 | 0.108 | 0.117 | 0.119 |
| 0.15 | 0.162 | [0.152, 0.173] | [0.142, 0.184] | 0.168 | 0.165 | 0.170 | 0.175 |
| 0.20 | 0.212 | [0.201, 0.224] | [0.187, 0.239] | 0.221 | 0.219 | 0.217 | 0.225 |
| 0.25 | 0.263 | [0.251, 0.275] | [0.236, 0.292] | 0.274 | 0.271 | 0.265 | 0.280 |
| 0.30 | 0.314 | [0.301, 0.327] | [0.282, 0.351] | 0.321 | 0.317 | 0.312 | 0.332 |
| 0.35 | 0.365 | [0.351, 0.378] | [0.329, 0.405] | 0.367 | 0.366 | 0.360 | 0.384 |
| 0.40 | 0.414 | [0.400, 0.428] | [0.373, 0.459] | 0.412 | 0.413 | 0.415 | 0.436 |
| 0.45 | 0.464 | [0.450, 0.478] | [0.419, 0.514] | 0.459 | 0.459 | 0.464 | 0.491 |
| 0.50 | 0.515 | [0.501, 0.529] | [0.470, 0.563] | 0.506 | 0.506 | 0.518 | 0.546 |
| 0.55 | 0.565 | [0.551, 0.578] | [0.518, 0.614] | 0.554 | 0.554 | 0.566 | 0.602 |
| 0.60 | 0.614 | [0.601, 0.628] | [0.568, 0.662] | 0.603 | 0.604 | 0.623 | 0.656 |
| 0.65 | 0.666 | [0.652, 0.679] | [0.619, 0.712] | 0.652 | 0.651 | 0.678 | 0.704 |
| 0.70 | 0.710 | [0.697, 0.722] | [0.666, 0.753] | 0.697 | 0.697 | 0.731 | 0.749 |
| 0.75 | 0.755 | [0.743, 0.767] | [0.715, 0.794] | 0.749 | 0.747 | 0.782 | 0.793 |
| 0.80 | 0.804 | [0.793, 0.815] | [0.770, 0.838] | 0.796 | 0.797 | 0.833 | 0.838 |
| 0.85 | 0.854 | [0.843, 0.863] | [0.824, 0.882] | 0.846 | 0.845 | 0.881 | 0.881 |
| 0.90 | 0.901 | [0.893, 0.909] | [0.879, 0.923] | 0.897 | 0.894 | 0.923 | 0.921 |
| 0.95 | 0.953 | [0.946, 0.958] | [0.939, 0.965] | 0.952 | 0.949 | 0.961 | 0.964 |
| 0.99 | 0.988 | [0.984, 0.990] | [0.976, 0.995] | 0.988 | 0.989 | 0.989 | 0.991 |

### 90% coverage around the credit_stress event, scenario credit_stress (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 0.833 | 0.833 | 0.833 | 0.914 | 0.934 | 0.918 | 7.5 | 6.7 | 7.5 | 0.94 |
| -1 | 0.969 | 0.812 | 0.969 | 0.915 | 0.891 | 0.919 | 5.7 | 9.8 | 5.7 | 0.93 |
| 0 | 0.000 | 0.000 | 0.000 | 0.815 | 0.791 | 0.819 | 73.8 | 231.5 | 73.8 | 0.93 |
| 1 | 0.867 | 0.903 | 0.267 | 0.809 | 0.786 | 0.742 | 34.8 | 219.8 | 34.8 | 3.20 |
| 2 | 0.955 | 1.000 | 0.591 | 0.822 | 0.803 | 0.723 | 24.0 | 141.0 | 24.0 | 3.28 |
| 3 | 1.000 | 1.000 | 0.533 | 0.830 | 0.807 | 0.680 | 24.0 | 122.1 | 24.0 | 3.22 |
| 4 | 0.963 | 1.000 | 0.630 | 0.826 | 0.811 | 0.641 | 21.8 | 116.8 | 21.8 | 3.17 |
| 5 | 1.000 | 1.000 | 0.812 | 0.846 | 0.831 | 0.648 | 19.8 | 109.6 | 19.8 | 3.12 |
| 7 | 1.000 | 1.000 | 0.700 | 0.864 | 0.849 | 0.640 | 19.1 | 88.3 | 19.1 | 2.97 |
| 10 | 1.000 | 1.000 | 0.966 | 0.979 | 0.989 | 0.729 | 9.8 | 43.0 | 9.8 | 2.77 |
| 15 | 1.000 | 1.000 | 0.958 | 1.000 | 1.000 | 0.921 | 8.3 | 24.3 | 8.3 | 2.42 |
| 20 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 0.973 | 7.6 | 10.3 | 7.6 | 2.13 |
| 30 | 1.000 | 1.000 | 1.000 | 0.996 | 1.000 | 0.983 | 6.6 | 13.1 | 6.6 | 1.63 |
| 40 | 0.960 | 1.000 | 0.960 | 0.976 | 1.000 | 0.979 | 6.6 | 12.7 | 6.6 | 1.32 |

### 90% coverage around the credit_stress event, scenario baseline (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 0.929 | 0.964 | 0.964 | 0.901 | 0.916 | 0.905 | 6.0 | 5.2 | 6.0 | 0.95 |
| -1 | 0.960 | 0.880 | 1.000 | 0.919 | 0.915 | 0.931 | 4.1 | 8.6 | 4.1 | 0.90 |
| 0 | 0.143 | 0.000 | 0.143 | 0.827 | 0.806 | 0.839 | 23.9 | 70.8 | 23.9 | 0.89 |
| 1 | 0.824 | 0.606 | 0.647 | 0.823 | 0.780 | 0.812 | 11.9 | 50.9 | 11.9 | 1.36 |
| 2 | 0.818 | 0.955 | 0.773 | 0.819 | 0.776 | 0.804 | 11.4 | 38.4 | 11.4 | 1.41 |
| 3 | 0.923 | 1.000 | 0.846 | 0.823 | 0.788 | 0.800 | 10.9 | 49.2 | 10.9 | 1.43 |
| 4 | 0.885 | 1.000 | 0.846 | 0.821 | 0.802 | 0.795 | 9.0 | 33.1 | 9.0 | 1.43 |
| 5 | 1.000 | 1.000 | 0.929 | 0.829 | 0.806 | 0.791 | 7.4 | 32.8 | 7.4 | 1.41 |
| 7 | 1.000 | 1.000 | 1.000 | 0.825 | 0.813 | 0.784 | 8.0 | 19.3 | 8.0 | 1.37 |
| 10 | 0.964 | 1.000 | 0.929 | 0.920 | 0.951 | 0.861 | 7.1 | 11.4 | 7.1 | 1.35 |
| 15 | 1.000 | 1.000 | 0.966 | 0.965 | 1.000 | 0.944 | 4.3 | 7.4 | 4.3 | 1.23 |
| 20 | 0.889 | 0.963 | 0.852 | 0.947 | 0.996 | 0.940 | 9.0 | 11.9 | 9.0 | 1.13 |
| 30 | 0.850 | 1.000 | 0.850 | 0.921 | 0.993 | 0.921 | 6.4 | 7.5 | 6.4 | 1.03 |
| 40 | 0.926 | 1.000 | 0.926 | 0.923 | 1.000 | 0.952 | 6.8 | 6.3 | 6.8 | 0.95 |

### 90% coverage around the rate_shock event, scenario baseline (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 0.962 | 0.885 | 1.000 | 0.878 | 0.886 | 0.886 | 6.2 | 6.8 | 6.2 | 0.92 |
| -1 | 0.960 | 0.920 | 0.960 | 0.898 | 0.867 | 0.905 | 5.8 | 5.8 | 5.8 | 0.93 |
| 0 | 0.880 | 0.880 | 0.880 | 0.903 | 0.869 | 0.910 | 7.0 | 7.3 | 7.0 | 0.94 |
| 1 | 0.818 | 0.773 | 0.818 | 0.892 | 0.857 | 0.900 | 8.0 | 7.8 | 8.0 | 0.94 |
| 2 | 0.905 | 0.952 | 0.905 | 0.892 | 0.859 | 0.900 | 4.7 | 6.0 | 4.7 | 0.95 |
| 3 | 1.000 | 0.967 | 1.000 | 0.908 | 0.873 | 0.916 | 5.9 | 6.0 | 5.9 | 0.94 |
| 4 | 0.857 | 0.857 | 0.886 | 0.904 | 0.866 | 0.916 | 7.0 | 7.4 | 7.0 | 0.96 |
| 5 | 0.957 | 0.913 | 0.957 | 0.903 | 0.868 | 0.911 | 5.4 | 6.0 | 5.4 | 0.96 |
| 7 | 0.889 | 0.889 | 0.889 | 0.907 | 0.883 | 0.911 | 7.3 | 7.0 | 7.3 | 0.97 |
| 10 | 0.962 | 0.923 | 0.923 | 0.910 | 0.899 | 0.910 | 8.1 | 6.2 | 8.1 | 0.98 |
| 15 | 1.000 | 0.933 | 1.000 | 0.925 | 0.910 | 0.921 | 4.4 | 7.3 | 4.4 | 1.00 |
| 20 | 0.957 | 0.957 | 0.957 | 0.936 | 0.908 | 0.932 | 5.9 | 6.6 | 5.9 | 1.01 |
| 30 | 0.958 | 0.917 | 0.958 | 0.890 | 0.894 | 0.875 | 5.3 | 5.2 | 5.3 | 1.02 |
| 40 | 0.875 | 0.969 | 0.875 | 0.907 | 0.907 | 0.907 | 6.5 | 6.1 | 6.5 | 0.98 |

### 90% coverage around the rate_shock event, scenario rate_shock (business-day offsets)

| offset | daily cov full | daily cov no_level_index | daily cov no_vol_filter | rolling 10d full | rolling 10d no_level_index | rolling 10d no_vol_filter | MAE bp full | MAE bp no_level_index | MAE bp no_vol_filter | m_t full |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| -5 | 0.903 | 0.839 | 0.903 | 0.899 | 0.891 | 0.899 | 5.8 | 7.3 | 5.8 | 1.00 |
| -1 | 0.900 | 0.950 | 0.850 | 0.889 | 0.851 | 0.893 | 6.0 | 5.1 | 6.0 | 1.02 |
| 0 | 0.938 | 0.938 | 0.938 | 0.894 | 0.864 | 0.898 | 6.6 | 7.3 | 6.6 | 1.01 |
| 1 | 0.893 | 0.929 | 0.893 | 0.896 | 0.873 | 0.899 | 5.6 | 6.4 | 5.6 | 1.01 |
| 2 | 0.909 | 0.909 | 0.909 | 0.905 | 0.882 | 0.908 | 6.2 | 7.3 | 6.2 | 1.00 |
| 3 | 0.913 | 0.913 | 0.913 | 0.899 | 0.875 | 0.903 | 4.6 | 5.6 | 4.6 | 0.99 |
| 4 | 1.000 | 0.966 | 1.000 | 0.908 | 0.877 | 0.912 | 5.1 | 5.5 | 5.1 | 0.97 |
| 5 | 0.905 | 0.857 | 0.905 | 0.908 | 0.880 | 0.912 | 7.0 | 6.5 | 7.0 | 0.96 |
| 7 | 0.857 | 0.929 | 0.857 | 0.923 | 0.919 | 0.919 | 7.6 | 6.4 | 7.6 | 0.96 |
| 10 | 0.895 | 0.895 | 0.895 | 0.919 | 0.923 | 0.923 | 6.7 | 6.5 | 6.7 | 0.95 |
| 15 | 0.903 | 0.839 | 0.935 | 0.912 | 0.916 | 0.931 | 5.6 | 7.1 | 5.6 | 0.94 |
| 20 | 1.000 | 1.000 | 1.000 | 0.902 | 0.878 | 0.922 | 5.1 | 6.3 | 5.1 | 0.94 |
| 30 | 1.000 | 0.957 | 1.000 | 0.878 | 0.908 | 0.885 | 3.8 | 6.0 | 3.8 | 1.01 |
| 40 | 0.826 | 0.957 | 0.826 | 0.882 | 0.927 | 0.886 | 6.4 | 4.7 | 6.4 | 0.95 |

### Rating actions (hier hold-outs by business days since the issuer's last action)

| scenario | since action bd | n | 90% coverage | Wilson | MAE bp |
| --- | --- | --- | --- | --- | --- |
| baseline | 0-5 | 8 | 0.375 | [0.137, 0.694] | 17.44 |
| baseline | 6-20 | 22 | 0.909 | [0.722, 0.975] | 8.71 |
| baseline | 21-60 | 81 | 0.852 | [0.759, 0.913] | 7.92 |
| baseline | none within 60 | 4864 | 0.899 | [0.890, 0.907] | 6.72 |
| downgrade_wave | 0-5 | 33 | 0.424 | [0.272, 0.592] | 16.11 |
| downgrade_wave | 6-20 | 77 | 0.766 | [0.660, 0.847] | 10.15 |
| downgrade_wave | 21-60 | 262 | 0.893 | [0.850, 0.925] | 7.23 |
| downgrade_wave | none within 60 | 4554 | 0.905 | [0.896, 0.913] | 6.26 |

### Hold-out MAE (bp) by group, baseline

| group | n | hier | last_spread | last_price | matrix |
| --- | --- | --- | --- | --- | --- |
| all | 4975 | 6.77 | 10.43 | 14.27 | 20.18 |
| <=5 | 3251 | 5.87 | 6.70 | 8.75 | 17.24 |
| 6-20 | 1110 | 7.89 | 13.03 | 19.58 | 24.51 |
| 21-60 | 416 | 9.11 | 20.95 | 31.44 | 26.11 |
| >60 | 116 | 10.63 | 43.41 | 50.41 | 37.58 |
| never | 82 | 9.72 | 23.09 | 23.09 | 23.09 |
| AAA | 1949 | 5.91 | 8.02 | 11.50 | 17.97 |
| AA | 2260 | 7.02 | 11.03 | 14.85 | 20.52 |
| A | 617 | 7.59 | 13.21 | 16.54 | 21.08 |
| BBB | 143 | 9.79 | 21.66 | 32.75 | 34.63 |
| BB and below | 6 | 33.17 | 13.89 | 26.69 | 171.32 |

### Hold-out 90% coverage by group, baseline (hier)

| group | n | days | no interval | coverage | Wilson 95% | day-bootstrap 95% | spread width bp, mean / median | Winkler bp, mean |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| all | 4975 | 190 | 0 | 0.898 | [0.889, 0.906] | [0.883, 0.910] | 28.9 / 25.3 | 40.1 |
| <=5 | 3251 | 190 | 0 | 0.898 | [0.888, 0.908] | [0.884, 0.911] | 24.6 / 23.4 | 35.1 |
| 6-20 | 1110 | 190 | 0 | 0.903 | [0.884, 0.919] | [0.883, 0.923] | 34.8 / 33.9 | 45.8 |
| 21-60 | 416 | 166 | 0 | 0.911 | [0.880, 0.935] | [0.880, 0.938] | 41.9 / 39.6 | 53.8 |
| >60 | 116 | 89 | 0 | 0.819 | [0.739, 0.878] | [0.748, 0.886] | 36.1 / 32.8 | 58.5 |
| never | 82 | 63 | 0 | 0.841 | [0.747, 0.905] | [0.759, 0.912] | 39.4 / 37.3 | 61.3 |
| AAA | 1949 | 190 | 0 | 0.917 | [0.904, 0.928] | [0.902, 0.931] | 27.3 / 24.3 | 35.9 |
| AA | 2260 | 190 | 0 | 0.890 | [0.877, 0.902] | [0.871, 0.907] | 29.4 / 26.1 | 41.8 |
| A | 617 | 190 | 0 | 0.882 | [0.854, 0.905] | [0.853, 0.910] | 29.4 / 25.7 | 41.7 |
| BBB | 143 | 112 | 0 | 0.846 | [0.778, 0.896] | [0.786, 0.902] | 36.4 / 35.5 | 52.9 |
| BB and below | 6 | 6 | 0 | 0.333 | [0.097, 0.700] | [0.000, 0.752] | 70.2 / 56.1 | 247.9 |

### Fair-value coverage and widths at 90%, baseline (all live bond-days)

| method | n | fair coverage | Wilson 95% | day-bootstrap 95% | spread width bp, mean / median | yield width bp, mean / median | price width pts, mean / median |
| --- | --- | --- | --- | --- | --- | --- | --- |
| hier | 68756 | 0.928 | [0.926, 0.930] | [0.917, 0.937] | 36.4 / 34.7 | 35.7 / 34.0 | 1.15 / 0.94 |
| matrix | 68756 | 0.894 | [0.892, 0.896] | [0.873, 0.915] | 126.4 / 102.5 | 124.0 / 100.6 | 4.07 / 2.93 |
| last_spread | 68756 | 0.850 | [0.848, 0.853] | [0.831, 0.869] | 74.5 / 47.0 | 73.0 / 46.2 | 2.34 / 1.46 |
| last_price | 68756 | 0.860 | [0.857, 0.862] | [0.836, 0.883] | 88.5 / 79.5 | 86.8 / 77.9 | 2.81 / 1.98 |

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

### Engine latency (horizon 120 business days), with Step 05 p50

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

Backtest: 25 tasks, 1595 task-seconds.
