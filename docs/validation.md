# Validation results

Walk-forward backtest, statistical tests and benchmarks for the engine. Definitions are in
docs/methodology.md sections 13.5, 14 and 15. Every number below comes from these commands, run
on the commit that added this file:

    uv run ivengine backtest --jobs 6 --out out/backtest
    uv run ivengine bench --out out/bench

The backtest output is deterministic: the same commit gives byte-identical metrics.json and CSV
files for any `--jobs`. Benchmark timings depend on the machine (environment table below).

## Acceptance checks

The criterion for each check was set before the evaluation runs. No parameter was tuned on
evaluation days.

| check | criterion | result |
| --- | --- | --- |
| baseline, full horizon, 90% (Mondrian + ACI + volatility filter) | within the Wilson interval of 0.90 or within 2 points; Kupiec not rejected at 1% | 0.903 [0.895, 0.911], Kupiec p 0.470: met |
| calm, full horizon, 90% | same | 0.902 [0.893, 0.910], Kupiec p 0.651: met |
| credit_stress | filtered recovers faster than unfiltered (rolling 10-day series) | minimum rolling coverage 0.806 filtered vs 0.511 unfiltered; back above 0.88 at offset +9 vs +13: met |
| baseline, 5 seeds, 90% | (reported) | mean 0.906, sd 0.006; seed 20261210 at 0.916 with Kupiec p 0.0007 (rejected at 1%, over-coverage within 2 points) |
| calm, 5 seeds, 90% | (reported) | mean 0.900, sd 0.006; Kupiec p from 0.062 to 0.903 |

## Findings

1. **Calibration over the full horizon is at nominal** at every report level in the calm
   scenario. In the scenarios with events, the 90% and 95% levels are at nominal. The 50% level
   over-covers (0.525 in baseline, Kupiec p 0.0005) and the 99% level under-covers slightly
   (0.986, p 0.014).
2. **Misses cluster.** Christoffersen's independence test rejects at the 80%, 90% and 95% levels
   in every scenario with events (p <= 0.0002), and at 80% and 90% in calm (p 0.003 and 0.007). Bonds share the surface and issuer
   effects, and a market-wide move hits every bond on the same day, so misses are not independent
   across the cross-section. The coverage guarantee is marginal and does not claim independence.
3. **After a one-day level jump the surface lags.** In credit_stress, hold-outs on the jump day
   miss almost entirely (daily 90% coverage 0.000 in both variants). The surface's observation
   weights have a 20-day half-life, so the point estimate needs several days to absorb a
   market-wide jump; without the filter the intervals miss for about five days. With the filter,
   m_t jumps from 1.0 to 7.1 on the next day and daily coverage is 0.88 on day +1 and 1.0 after.
   The stress factor then decays with an 11-day half-life while the scores return to normal
   within days, so coverage stays near 100% for several weeks and the mean 90% yield width in
   credit_stress is 201 bp (59 bp in baseline). Both variants over-cover after day +15, because
   the stress-day scores stay in the 60-day window (unfiltered) or the factor decays slowly
   (filtered).
4. **The rate shock does not affect the hier spread model.** A risk-free level shift moves the
   curve, which the engine refits daily from government quotes; the spread estimates and the
   coverage are the same as in baseline. Only the last_price baseline suffers (hold-out MAE 19.7
   bp vs 14.4 bp).
5. **hier beats every baseline** on hold-out and fair MAE in every scenario. Diebold-Mariano and
   the block bootstrap agree, except hier vs last_spread on credit_stress hold-outs (-1.11 bp,
   bootstrap interval [-3.24, 1.42], DM p 0.36: not significant).
6. **Ablations.** The bond residual is the largest accuracy component (hold-out MAE 8.65 to 11.60
   bp without it), then the issuer effect (8.65 to 9.06). Without the volatility filter, full-horizon
   coverage is similar (0.906, Kupiec p 0.179) and the intervals are 9% narrower, but the Winkler
   score is worse (64.1 vs 61.8 bp) and coverage collapses for days after a stress.
   Mondrian groups matter for fair-value coverage (0.897 without vs 0.928 with).

7. **Benchmarks.** Batch pricing runs at 0.8 to 1.8 million bonds per second and yield solving
   at 0.12 to 0.29 million, 7 to 65 times faster than the scalar loop on the same bonds. Building
   the cash-flow matrix (scalar `settled_flows` per bond, about 5,000 bonds per second) costs more
   than any batch operation on it. Engine latency grows sub-linearly with the number of bonds
   (exponent 0.6 to 0.9) because per-day fixed costs dominate at these sizes. A warm `value()` on
   9,259 live bonds takes 246 ms (p50) and a cold start with intervals over a 120-day history
   25 s. The laptop ran Windows on AC power with the Balanced plan; cold timings of the unchanged
   Step 4 code measured 9.5 s on the 260-day default market in this session vs 4.8 s in Step 4,
   so absolute numbers vary with machine state by up to 2x.

## Tables

### Scenarios (seed 20261206, hier, evaluation days 70-259)

| scenario | hold-out MAE bp | fair MAE bp | n hold-outs | 90% coverage [Wilson 95%] | Kupiec p | 90% width yield bp | fair 90% coverage | no filter: 90% cov / Kupiec p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 8.65 | 11.99 | 4972 | 0.903 [0.895, 0.911] | 0.470 | 58.6 | 0.928 | 0.906 / 0.179 |
| calm | 6.91 | 8.27 | 4925 | 0.902 [0.893, 0.910] | 0.651 | 36.1 | 0.920 |  |
| rate_shock | 8.65 | 11.99 | 4972 | 0.903 [0.894, 0.911] | 0.500 | 58.5 | 0.928 | 0.905 / 0.195 |
| credit_stress | 16.75 | 28.08 | 4924 | 0.908 [0.900, 0.916] | 0.046 | 200.6 | 0.925 | 0.910 / 0.020 |
| liquidity_drought | 11.20 | 18.89 | 1346 | 0.907 [0.890, 0.922] | 0.378 | 74.5 | 0.899 |  |
| dirty_data | 9.54 | 12.26 | 4893 | 0.902 [0.893, 0.910] | 0.622 | 60.4 | 0.926 |  |
| downgrade_wave | 9.03 | 11.52 | 4902 | 0.902 [0.893, 0.910] | 0.626 | 67.6 | 0.927 |  |

### Coverage at every report level (hier, hold-outs)

| scenario | 50% | 80% | 90% | 95% | 99% | Winkler 90 bp | 90% width price pts |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | 0.525 | 0.813 | 0.903 | 0.948 | 0.986 | 61.8 | 1.89 |
| calm | 0.502 | 0.804 | 0.902 | 0.950 | 0.991 | 38.6 | 1.22 |
| rate_shock | 0.525 | 0.813 | 0.903 | 0.948 | 0.986 | 61.8 | 1.82 |
| credit_stress | 0.531 | 0.816 | 0.908 | 0.950 | 0.985 | 179.0 | 6.31 |
| liquidity_drought | 0.511 | 0.805 | 0.907 | 0.952 | 0.992 | 78.3 | 2.48 |
| dirty_data | 0.522 | 0.806 | 0.902 | 0.949 | 0.987 | 70.8 | 1.95 |
| downgrade_wave | 0.522 | 0.808 | 0.902 | 0.949 | 0.985 | 68.9 | 2.15 |

### Flag counts (hier, live bond-days)

| scenario | flag: count |
| --- | --- |
| baseline | RATING_EXTRAPOLATED:259, NEVER_TRADED:18205, STALE:19193, SPARSE_BUCKET:1827, GROUP_POOLED:29728 |
| calm | RATING_EXTRAPOLATED:190, NEVER_TRADED:18506, STALE:19622, SPARSE_BUCKET:781, GROUP_POOLED:31730 |
| rate_shock | RATING_EXTRAPOLATED:259, NEVER_TRADED:18205, STALE:19193, SPARSE_BUCKET:1827, GROUP_POOLED:29728 |
| credit_stress | RATING_EXTRAPOLATED:304, NEVER_TRADED:18227, STALE:19683, SPARSE_BUCKET:2271, GROUP_POOLED:30240 |
| liquidity_drought | RATING_EXTRAPOLATED:1093, NEVER_TRADED:32334, STALE:22986, SPARSE_BUCKET:6586, GROUP_POOLED:53656 |
| dirty_data | RATING_EXTRAPOLATED:259, NEVER_TRADED:18355, STALE:19281, SPARSE_BUCKET:1845, GROUP_POOLED:26863 |
| downgrade_wave | RATING_EXTRAPOLATED:190, NEVER_TRADED:18521, STALE:19453, SPARSE_BUCKET:1744, GROUP_POOLED:31630 |

### Accuracy tests: hier minus baseline (negative favours hier; Newey-West lags 4, 190 days)

| scenario | target | baseline | MAE hier bp | MAE baseline bp | diff bp [block bootstrap 95%] | DM stat | DM p |
| --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | holdout | matrix | 8.65 | 20.11 | -11.47 [-13.61, -9.79] | -13.08 | 4.5e-39 |
| baseline | holdout | last_spread | 8.65 | 10.42 | -1.77 [-2.46, -1.17] | -5.53 | 3.2e-08 |
| baseline | holdout | last_price | 8.65 | 14.36 | -5.71 [-7.66, -3.95] | -6.37 | 1.9e-10 |
| baseline | fair | matrix | 11.99 | 28.31 | -16.31 [-17.07, -15.53] | -44.55 | 0.0e+00 |
| baseline | fair | last_spread | 11.99 | 22.14 | -10.15 [-11.80, -8.71] | -14.15 | 2.0e-45 |
| baseline | fair | last_price | 11.99 | 29.40 | -17.41 [-20.59, -14.85] | -12.41 | 2.2e-35 |
| calm | holdout | matrix | 6.91 | 16.13 | -9.22 [-9.79, -8.72] | -34.18 | 4.7e-256 |
| calm | holdout | last_spread | 6.91 | 7.83 | -0.91 [-1.11, -0.73] | -9.27 | 1.8e-20 |
| calm | holdout | last_price | 6.91 | 11.21 | -4.29 [-4.96, -3.67] | -12.76 | 2.7e-37 |
| calm | fair | matrix | 8.27 | 24.20 | -15.93 [-16.55, -15.23] | -50.52 | 0.0e+00 |
| calm | fair | last_spread | 8.27 | 15.16 | -6.90 [-7.24, -6.56] | -42.61 | 0.0e+00 |
| calm | fair | last_price | 8.27 | 22.09 | -13.82 [-15.12, -12.63] | -22.81 | 3.5e-115 |
| rate_shock | holdout | matrix | 8.65 | 20.11 | -11.46 [-13.61, -9.79] | -13.08 | 4.5e-39 |
| rate_shock | holdout | last_spread | 8.65 | 10.42 | -1.77 [-2.46, -1.17] | -5.52 | 3.3e-08 |
| rate_shock | holdout | last_price | 8.65 | 19.73 | -11.07 [-16.69, -6.58] | -4.56 | 5.1e-06 |
| rate_shock | fair | matrix | 11.99 | 28.31 | -16.31 [-17.07, -15.53] | -44.56 | 0.0e+00 |
| rate_shock | fair | last_spread | 11.99 | 22.14 | -10.15 [-11.80, -8.71] | -14.15 | 1.9e-45 |
| rate_shock | fair | last_price | 11.99 | 42.78 | -30.79 [-39.88, -23.15] | -7.69 | 1.5e-14 |
| credit_stress | holdout | matrix | 16.75 | 34.08 | -17.33 [-27.12, -9.84] | -4.31 | 1.7e-05 |
| credit_stress | holdout | last_spread | 16.75 | 17.86 | -1.11 [-3.24, 1.42] | -0.91 | 0.361 |
| credit_stress | holdout | last_price | 16.75 | 22.01 | -5.26 [-8.28, -1.70] | -3.33 | 8.6e-04 |
| credit_stress | fair | matrix | 28.08 | 49.26 | -21.18 [-27.25, -16.08] | -7.83 | 4.8e-15 |
| credit_stress | fair | last_spread | 28.08 | 47.97 | -19.89 [-26.73, -13.83] | -6.57 | 5.0e-11 |
| credit_stress | fair | last_price | 28.08 | 57.68 | -29.60 [-37.93, -22.26] | -7.91 | 2.7e-15 |
| liquidity_drought | holdout | matrix | 11.20 | 19.86 | -8.66 [-10.30, -7.17] | -10.56 | 4.4e-26 |
| liquidity_drought | holdout | last_spread | 11.20 | 15.65 | -4.45 [-5.78, -3.23] | -7.18 | 7.1e-13 |
| liquidity_drought | holdout | last_price | 11.20 | 22.54 | -11.34 [-16.49, -7.70] | -5.19 | 2.1e-07 |
| liquidity_drought | fair | matrix | 18.89 | 33.68 | -14.80 [-15.58, -13.94] | -39.46 | 0.0e+00 |
| liquidity_drought | fair | last_spread | 18.89 | 33.46 | -14.57 [-16.69, -12.58] | -15.08 | 2.2e-51 |
| liquidity_drought | fair | last_price | 18.89 | 39.77 | -20.88 [-22.98, -18.75] | -20.20 | 1.0e-90 |
| dirty_data | holdout | matrix | 9.54 | 20.42 | -10.88 [-12.89, -9.32] | -13.44 | 3.6e-41 |
| dirty_data | holdout | last_spread | 9.54 | 11.16 | -1.62 [-2.29, -0.97] | -4.85 | 1.2e-06 |
| dirty_data | holdout | last_price | 9.54 | 15.08 | -5.54 [-7.56, -3.68] | -6.03 | 1.7e-09 |
| dirty_data | fair | matrix | 12.26 | 28.47 | -16.21 [-16.99, -15.43] | -44.18 | 0.0e+00 |
| dirty_data | fair | last_spread | 12.26 | 22.51 | -10.25 [-11.89, -8.83] | -14.30 | 2.2e-46 |
| dirty_data | fair | last_price | 12.26 | 29.84 | -17.58 [-20.76, -15.02] | -12.53 | 5.3e-36 |
| downgrade_wave | holdout | matrix | 9.03 | 20.32 | -11.30 [-14.05, -9.23] | -9.69 | 3.4e-22 |
| downgrade_wave | holdout | last_spread | 9.03 | 11.15 | -2.12 [-2.93, -1.34] | -5.27 | 1.3e-07 |
| downgrade_wave | holdout | last_price | 9.03 | 15.24 | -6.21 [-8.38, -4.26] | -6.32 | 2.6e-10 |
| downgrade_wave | fair | matrix | 11.52 | 29.14 | -17.62 [-19.13, -16.26] | -25.68 | 2.1e-145 |
| downgrade_wave | fair | last_spread | 11.52 | 23.67 | -12.15 [-14.57, -10.06] | -11.71 | 1.2e-31 |
| downgrade_wave | fair | last_price | 11.52 | 29.38 | -17.87 [-20.26, -15.79] | -16.51 | 3.2e-61 |

### Interval tests (hier, time-ordered hold-out misses)

| scenario | variant | level | n | misses | miss rate | Kupiec LR | Kupiec p | Christoffersen ind LR | ind p | cc p |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| baseline | full | 0.5 | 4972 | 2363 | 0.4753 | 12.18 | 4.8e-04 | 90.10 | 2.3e-21 | 6.2e-23 |
| baseline | full | 0.8 | 4972 | 932 | 0.1874 | 4.97 | 0.026 | 88.31 | 5.6e-21 | 5.6e-21 |
| baseline | full | 0.9 | 4972 | 482 | 0.0969 | 0.52 | 0.470 | 62.28 | 3.0e-15 | 2.3e-14 |
| baseline | full | 0.95 | 4972 | 261 | 0.0525 | 0.64 | 0.423 | 59.21 | 1.4e-14 | 1.0e-13 |
| baseline | full | 0.99 | 4972 | 68 | 0.0137 | 6.09 | 0.014 | 119.97 | 6.4e-28 | 4.2e-28 |
| calm | full | 0.5 | 4925 | 2455 | 0.4985 | 0.05 | 0.831 | 2.64 | 0.104 | 0.261 |
| calm | full | 0.8 | 4925 | 965 | 0.1959 | 0.51 | 0.475 | 9.10 | 0.003 | 0.008 |
| calm | full | 0.9 | 4925 | 483 | 0.0981 | 0.20 | 0.651 | 7.39 | 0.007 | 0.022 |
| calm | full | 0.95 | 4925 | 247 | 0.0502 | 0.00 | 0.961 | 3.41 | 0.065 | 0.181 |
| calm | full | 0.99 | 4925 | 45 | 0.0091 | 0.38 | 0.537 | 3.26 | 0.071 | 0.162 |
| rate_shock | full | 0.5 | 4972 | 2362 | 0.4751 | 12.38 | 4.4e-04 | 90.06 | 2.3e-21 | 5.7e-23 |
| rate_shock | full | 0.8 | 4972 | 932 | 0.1874 | 4.97 | 0.026 | 88.31 | 5.6e-21 | 5.6e-21 |
| rate_shock | full | 0.9 | 4972 | 483 | 0.0971 | 0.45 | 0.500 | 63.81 | 1.4e-15 | 1.1e-14 |
| rate_shock | full | 0.95 | 4972 | 260 | 0.0523 | 0.54 | 0.461 | 59.82 | 1.0e-14 | 7.8e-14 |
| rate_shock | full | 0.99 | 4972 | 68 | 0.0137 | 6.09 | 0.014 | 119.97 | 6.4e-28 | 4.2e-28 |
| credit_stress | full | 0.5 | 4924 | 2308 | 0.4687 | 19.28 | 1.1e-05 | 275.72 | 6.4e-62 | 8.7e-65 |
| credit_stress | full | 0.8 | 4924 | 904 | 0.1836 | 8.46 | 0.004 | 133.16 | 8.3e-31 | 1.8e-31 |
| credit_stress | full | 0.9 | 4924 | 451 | 0.0916 | 3.97 | 0.046 | 78.27 | 9.0e-19 | 1.4e-18 |
| credit_stress | full | 0.95 | 4924 | 246 | 0.0500 | 0.00 | 0.990 | 85.65 | 2.1e-20 | 2.5e-19 |
| credit_stress | full | 0.99 | 4924 | 73 | 0.0148 | 10.08 | 0.001 | 151.76 | 7.2e-35 | 7.2e-36 |
| liquidity_drought | full | 0.5 | 1346 | 658 | 0.4889 | 0.67 | 0.414 | 5.29 | 0.021 | 0.051 |
| liquidity_drought | full | 0.8 | 1346 | 262 | 0.1947 | 0.24 | 0.623 | 22.46 | 2.1e-06 | 1.2e-05 |
| liquidity_drought | full | 0.9 | 1346 | 125 | 0.0929 | 0.78 | 0.378 | 24.56 | 7.2e-07 | 3.2e-06 |
| liquidity_drought | full | 0.95 | 1346 | 65 | 0.0483 | 0.08 | 0.772 | 13.99 | 1.8e-04 | 8.8e-04 |
| liquidity_drought | full | 0.99 | 1346 | 11 | 0.0082 | 0.48 | 0.486 | 0.18 | 0.670 | 0.717 |
| dirty_data | full | 0.5 | 4893 | 2338 | 0.4778 | 9.63 | 0.002 | 89.18 | 3.6e-21 | 3.5e-22 |
| dirty_data | full | 0.8 | 4893 | 949 | 0.1940 | 1.13 | 0.288 | 76.05 | 2.8e-18 | 1.7e-17 |
| dirty_data | full | 0.9 | 4893 | 479 | 0.0979 | 0.24 | 0.622 | 84.82 | 3.3e-20 | 3.4e-19 |
| dirty_data | full | 0.95 | 4893 | 250 | 0.0511 | 0.12 | 0.727 | 68.26 | 1.4e-16 | 1.4e-15 |
| dirty_data | full | 0.99 | 4893 | 63 | 0.0129 | 3.75 | 0.053 | 119.35 | 8.8e-28 | 1.9e-27 |
| downgrade_wave | full | 0.5 | 4902 | 2341 | 0.4776 | 9.88 | 0.002 | 86.55 | 1.4e-20 | 1.2e-21 |
| downgrade_wave | full | 0.8 | 4902 | 942 | 0.1922 | 1.90 | 0.168 | 82.64 | 9.8e-20 | 4.4e-19 |
| downgrade_wave | full | 0.9 | 4902 | 480 | 0.0979 | 0.24 | 0.626 | 76.99 | 1.7e-18 | 1.7e-17 |
| downgrade_wave | full | 0.95 | 4902 | 251 | 0.0512 | 0.15 | 0.700 | 123.32 | 1.2e-28 | 1.5e-27 |
| downgrade_wave | full | 0.99 | 4902 | 73 | 0.0149 | 10.30 | 0.001 | 204.70 | 2.0e-46 | 2.1e-47 |
| baseline | no_issuer | 0.5 | 4983 | 2306 | 0.4628 | 27.65 | 1.5e-07 | 58.00 | 2.6e-14 | 2.5e-19 |
| baseline | no_issuer | 0.8 | 4983 | 909 | 0.1824 | 9.85 | 0.002 | 64.95 | 7.7e-16 | 5.7e-17 |
| baseline | no_issuer | 0.9 | 4983 | 460 | 0.0923 | 3.35 | 0.067 | 58.38 | 2.2e-14 | 3.9e-14 |
| baseline | no_issuer | 0.95 | 4983 | 233 | 0.0468 | 1.13 | 0.289 | 60.80 | 6.3e-15 | 3.6e-14 |
| baseline | no_issuer | 0.99 | 4983 | 68 | 0.0136 | 6.01 | 0.014 | 153.57 | 2.9e-35 | 2.2e-35 |
| baseline | no_residual | 0.5 | 4972 | 2289 | 0.4604 | 31.25 | 2.3e-08 | 121.66 | 2.7e-28 | 6.2e-34 |
| baseline | no_residual | 0.8 | 4972 | 912 | 0.1834 | 8.72 | 0.003 | 123.73 | 9.7e-29 | 1.7e-29 |
| baseline | no_residual | 0.9 | 4972 | 454 | 0.0913 | 4.28 | 0.038 | 111.55 | 4.5e-26 | 7.0e-26 |
| baseline | no_residual | 0.95 | 4972 | 234 | 0.0471 | 0.92 | 0.338 | 80.65 | 2.7e-19 | 1.9e-18 |
| baseline | no_residual | 0.99 | 4972 | 64 | 0.0129 | 3.80 | 0.051 | 126.69 | 2.2e-29 | 4.6e-29 |
| baseline | no_vol_filter | 0.5 | 4972 | 2408 | 0.4843 | 4.90 | 0.027 | 35.94 | 2.0e-09 | 1.4e-09 |
| baseline | no_vol_filter | 0.8 | 4972 | 920 | 0.1850 | 7.09 | 0.008 | 126.27 | 2.7e-29 | 1.1e-29 |
| baseline | no_vol_filter | 0.9 | 4972 | 469 | 0.0943 | 1.81 | 0.179 | 177.82 | 1.5e-40 | 9.9e-40 |
| baseline | no_vol_filter | 0.95 | 4972 | 257 | 0.0517 | 0.30 | 0.587 | 153.65 | 2.8e-35 | 3.7e-34 |
| baseline | no_vol_filter | 0.99 | 4972 | 66 | 0.0133 | 4.88 | 0.027 | 123.26 | 1.2e-28 | 1.5e-28 |
| baseline | no_mondrian | 0.5 | 4972 | 2342 | 0.4710 | 16.69 | 4.4e-05 | 90.11 | 2.2e-21 | 6.4e-24 |
| baseline | no_mondrian | 0.8 | 4972 | 929 | 0.1868 | 5.47 | 0.019 | 77.88 | 1.1e-18 | 8.0e-19 |
| baseline | no_mondrian | 0.9 | 4972 | 469 | 0.0943 | 1.81 | 0.179 | 61.71 | 4.0e-15 | 1.6e-14 |
| baseline | no_mondrian | 0.95 | 4972 | 247 | 0.0497 | 0.01 | 0.917 | 61.62 | 4.2e-15 | 4.1e-14 |
| baseline | no_mondrian | 0.99 | 4972 | 70 | 0.0141 | 7.42 | 0.006 | 158.15 | 2.9e-36 | 1.1e-36 |
| baseline | no_aci | 0.5 | 4972 | 2324 | 0.4674 | 21.13 | 4.3e-06 | 92.33 | 7.3e-22 | 2.3e-25 |
| baseline | no_aci | 0.8 | 4972 | 912 | 0.1834 | 8.72 | 0.003 | 80.26 | 3.3e-19 | 4.8e-20 |
| baseline | no_aci | 0.9 | 4972 | 471 | 0.0947 | 1.56 | 0.212 | 64.54 | 9.5e-16 | 4.4e-15 |
| baseline | no_aci | 0.95 | 4972 | 254 | 0.0511 | 0.12 | 0.726 | 60.41 | 7.7e-15 | 7.2e-14 |
| baseline | no_aci | 0.99 | 4972 | 72 | 0.0145 | 8.86 | 0.003 | 129.44 | 5.4e-30 | 9.3e-31 |
| rate_shock | no_vol_filter | 0.5 | 4972 | 2410 | 0.4847 | 4.65 | 0.031 | 36.67 | 1.4e-09 | 1.1e-09 |
| rate_shock | no_vol_filter | 0.8 | 4972 | 922 | 0.1854 | 6.71 | 0.010 | 124.50 | 6.5e-29 | 3.2e-29 |
| rate_shock | no_vol_filter | 0.9 | 4972 | 470 | 0.0945 | 1.68 | 0.195 | 176.72 | 2.5e-40 | 1.8e-39 |
| rate_shock | no_vol_filter | 0.95 | 4972 | 256 | 0.0515 | 0.23 | 0.632 | 154.79 | 1.6e-35 | 2.2e-34 |
| rate_shock | no_vol_filter | 0.99 | 4972 | 66 | 0.0133 | 4.88 | 0.027 | 123.26 | 1.2e-28 | 1.5e-28 |
| credit_stress | no_vol_filter | 0.5 | 4924 | 2347 | 0.4766 | 10.75 | 0.001 | 99.18 | 2.3e-23 | 1.4e-24 |
| credit_stress | no_vol_filter | 0.8 | 4924 | 893 | 0.1814 | 10.96 | 9.3e-04 | 224.65 | 8.7e-51 | 6.9e-52 |
| credit_stress | no_vol_filter | 0.9 | 4924 | 444 | 0.0902 | 5.45 | 0.020 | 231.08 | 3.5e-52 | 4.3e-52 |
| credit_stress | no_vol_filter | 0.95 | 4924 | 249 | 0.0506 | 0.03 | 0.855 | 194.69 | 3.0e-44 | 5.2e-43 |
| credit_stress | no_vol_filter | 0.99 | 4924 | 66 | 0.0134 | 5.21 | 0.022 | 156.99 | 5.1e-36 | 6.0e-36 |

### Robustness: 5 seeds (20261206 to 20261210)

| scenario | metric | mean | sd | min | max |
| --- | --- | --- | --- | --- | --- |
| baseline | mae_holdout_bp | 10.4025 | 1.0368 | 8.6475 | 11.2538 |
| baseline | mae_fair_bp | 13.5297 | 1.4431 | 11.9912 | 15.2172 |
| baseline | cov50 | 0.5274 | 0.0085 | 0.5176 | 0.5365 |
| baseline | cov80 | 0.8088 | 0.0077 | 0.7991 | 0.8183 |
| baseline | cov90 | 0.9060 | 0.0058 | 0.9014 | 0.9158 |
| baseline | winkler90_bp | 75.3080 | 7.7261 | 61.8018 | 80.7167 |
| baseline | cov95 | 0.9514 | 0.0044 | 0.9467 | 0.9575 |
| baseline | cov99 | 0.9874 | 0.0015 | 0.9858 | 0.9897 |
| baseline | fair_cov90 | 0.9189 | 0.0129 | 0.8974 | 0.9284 |
| baseline | width90_yield_bp | 69.5995 | 7.0980 | 58.6418 | 77.1763 |
| baseline | kupiec_p90 | 0.3861 | 0.3059 | 0.0007 | 0.7730 |
| baseline | mae_diff_vs_last_spread_bp | -1.7190 | 0.4407 | -2.1872 | -1.0275 |
| baseline | mae_diff_vs_matrix_bp | -12.2107 | 0.9207 | -13.6835 | -11.4663 |
| calm | mae_holdout_bp | 7.1385 | 0.2982 | 6.9146 | 7.6532 |
| calm | mae_fair_bp | 8.2667 | 0.4097 | 7.6769 | 8.8283 |
| calm | cov50 | 0.5004 | 0.0055 | 0.4906 | 0.5041 |
| calm | cov80 | 0.8003 | 0.0064 | 0.7900 | 0.8067 |
| calm | cov90 | 0.8995 | 0.0058 | 0.8907 | 0.9065 |
| calm | winkler90_bp | 40.5327 | 1.9804 | 38.6029 | 43.8293 |
| calm | cov95 | 0.9495 | 0.0031 | 0.9459 | 0.9532 |
| calm | cov99 | 0.9908 | 0.0009 | 0.9897 | 0.9921 |
| calm | fair_cov90 | 0.9180 | 0.0079 | 0.9055 | 0.9261 |
| calm | width90_yield_bp | 35.4519 | 1.4254 | 33.7232 | 36.8284 |
| calm | kupiec_p90 | 0.4897 | 0.3586 | 0.0616 | 0.9029 |
| calm | mae_diff_vs_last_spread_bp | -1.1377 | 0.2973 | -1.6192 | -0.9116 |
| calm | mae_diff_vs_matrix_bp | -10.0236 | 0.9683 | -11.6747 | -9.2159 |

### Per seed

| scenario | seed | hold-out MAE bp | 90% coverage [Wilson] | Kupiec p | 90% width yield bp |
| --- | --- | --- | --- | --- | --- |
| baseline | 20261206 | 8.65 | 0.903 [0.895, 0.911] | 0.470 | 58.6 |
| baseline | 20261207 | 10.44 | 0.901 [0.892, 0.910] | 0.773 | 77.2 |
| baseline | 20261208 | 11.08 | 0.907 [0.897, 0.916] | 0.163 | 74.3 |
| baseline | 20261209 | 10.59 | 0.903 [0.894, 0.911] | 0.524 | 69.9 |
| baseline | 20261210 | 11.25 | 0.916 [0.907, 0.924] | 6.7e-04 | 68.1 |
| calm | 20261206 | 6.91 | 0.902 [0.893, 0.910] | 0.651 | 36.1 |
| calm | 20261207 | 6.95 | 0.898 [0.888, 0.907] | 0.665 | 36.5 |
| calm | 20261208 | 7.10 | 0.891 [0.880, 0.900] | 0.062 | 33.7 |
| calm | 20261209 | 7.07 | 0.901 [0.892, 0.909] | 0.903 | 34.1 |
| calm | 20261210 | 7.65 | 0.906 [0.897, 0.915] | 0.168 | 36.8 |

### Ablations (baseline, seed 20261206, hier)

| variant | hold-out MAE bp | fair MAE bp | 50% | 80% | 90% | 95% | 99% | 90% Wilson | Kupiec p 90 | 90% width spread bp | Winkler 90 bp | fair 90% |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| full | 8.65 | 11.99 | 0.525 | 0.813 | 0.903 | 0.948 | 0.986 | [0.895, 0.911] | 0.470 | 45.6 | 61.8 | 0.928 |
| no_issuer | 9.06 | 12.05 | 0.537 | 0.818 | 0.908 | 0.953 | 0.986 | [0.899, 0.915] | 0.067 | 50.4 | 66.9 | 0.924 |
| no_residual | 11.60 | 13.41 | 0.540 | 0.817 | 0.909 | 0.953 | 0.987 | [0.900, 0.916] | 0.038 | 61.5 | 77.9 | 0.929 |
| no_vol_filter | 8.65 | 11.99 | 0.516 | 0.815 | 0.906 | 0.948 | 0.987 | [0.897, 0.913] | 0.179 | 41.4 | 64.1 | 0.924 |
| no_mondrian | 8.65 | 11.99 | 0.529 | 0.813 | 0.906 | 0.950 | 0.986 | [0.897, 0.913] | 0.179 | 44.9 | 61.7 | 0.897 |
| no_aci | 8.65 | 11.99 | 0.533 | 0.817 | 0.905 | 0.949 | 0.986 | [0.897, 0.913] | 0.212 | 45.8 | 61.8 | 0.923 |

### Calibration curve, baseline (hold-out coverage; n = 4972)

| nominal | hier | hier Wilson 95% | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.056 | [0.050, 0.062] | 0.056 | 0.050 | 0.057 | 0.055 |
| 0.10 | 0.112 | [0.103, 0.121] | 0.111 | 0.101 | 0.106 | 0.113 |
| 0.15 | 0.162 | [0.152, 0.173] | 0.166 | 0.151 | 0.158 | 0.174 |
| 0.20 | 0.217 | [0.206, 0.229] | 0.219 | 0.203 | 0.213 | 0.231 |
| 0.25 | 0.271 | [0.259, 0.284] | 0.269 | 0.253 | 0.267 | 0.292 |
| 0.30 | 0.325 | [0.313, 0.339] | 0.317 | 0.306 | 0.320 | 0.345 |
| 0.35 | 0.378 | [0.364, 0.391] | 0.368 | 0.353 | 0.375 | 0.394 |
| 0.40 | 0.432 | [0.418, 0.445] | 0.419 | 0.404 | 0.425 | 0.450 |
| 0.45 | 0.481 | [0.467, 0.495] | 0.467 | 0.451 | 0.472 | 0.502 |
| 0.50 | 0.525 | [0.511, 0.539] | 0.509 | 0.500 | 0.525 | 0.554 |
| 0.55 | 0.572 | [0.558, 0.585] | 0.557 | 0.554 | 0.579 | 0.607 |
| 0.60 | 0.624 | [0.611, 0.638] | 0.605 | 0.609 | 0.628 | 0.659 |
| 0.65 | 0.673 | [0.660, 0.686] | 0.653 | 0.660 | 0.680 | 0.705 |
| 0.70 | 0.720 | [0.707, 0.732] | 0.701 | 0.706 | 0.726 | 0.753 |
| 0.75 | 0.765 | [0.754, 0.777] | 0.747 | 0.754 | 0.776 | 0.794 |
| 0.80 | 0.813 | [0.801, 0.823] | 0.794 | 0.805 | 0.824 | 0.839 |
| 0.85 | 0.855 | [0.845, 0.864] | 0.847 | 0.849 | 0.872 | 0.882 |
| 0.90 | 0.903 | [0.895, 0.911] | 0.898 | 0.897 | 0.917 | 0.928 |
| 0.95 | 0.948 | [0.941, 0.953] | 0.948 | 0.947 | 0.959 | 0.967 |
| 0.99 | 0.986 | [0.983, 0.989] | 0.985 | 0.988 | 0.991 | 0.989 |

### Calibration curve, calm (hold-out coverage; n = 4925)

| nominal | hier | hier Wilson 95% | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.049 | [0.043, 0.055] | 0.052 | 0.050 | 0.054 | 0.053 |
| 0.10 | 0.099 | [0.091, 0.108] | 0.099 | 0.098 | 0.105 | 0.111 |
| 0.15 | 0.149 | [0.140, 0.159] | 0.149 | 0.148 | 0.155 | 0.160 |
| 0.20 | 0.199 | [0.188, 0.211] | 0.197 | 0.201 | 0.203 | 0.214 |
| 0.25 | 0.250 | [0.238, 0.263] | 0.247 | 0.252 | 0.254 | 0.268 |
| 0.30 | 0.299 | [0.286, 0.312] | 0.297 | 0.298 | 0.305 | 0.321 |
| 0.35 | 0.351 | [0.338, 0.365] | 0.348 | 0.352 | 0.351 | 0.372 |
| 0.40 | 0.399 | [0.385, 0.412] | 0.400 | 0.402 | 0.399 | 0.419 |
| 0.45 | 0.450 | [0.436, 0.464] | 0.448 | 0.450 | 0.451 | 0.470 |
| 0.50 | 0.502 | [0.488, 0.515] | 0.500 | 0.501 | 0.499 | 0.522 |
| 0.55 | 0.551 | [0.537, 0.565] | 0.551 | 0.553 | 0.545 | 0.573 |
| 0.60 | 0.600 | [0.586, 0.614] | 0.602 | 0.602 | 0.597 | 0.628 |
| 0.65 | 0.648 | [0.634, 0.661] | 0.654 | 0.652 | 0.641 | 0.680 |
| 0.70 | 0.697 | [0.684, 0.710] | 0.700 | 0.702 | 0.690 | 0.728 |
| 0.75 | 0.751 | [0.739, 0.763] | 0.753 | 0.751 | 0.743 | 0.778 |
| 0.80 | 0.804 | [0.793, 0.815] | 0.802 | 0.803 | 0.796 | 0.828 |
| 0.85 | 0.852 | [0.842, 0.862] | 0.850 | 0.850 | 0.849 | 0.873 |
| 0.90 | 0.902 | [0.893, 0.910] | 0.899 | 0.897 | 0.900 | 0.920 |
| 0.95 | 0.950 | [0.943, 0.956] | 0.952 | 0.948 | 0.951 | 0.956 |
| 0.99 | 0.991 | [0.988, 0.993] | 0.990 | 0.991 | 0.990 | 0.991 |

### Calibration curve, credit_stress (hold-out coverage; n = 4924)

| nominal | hier | hier Wilson 95% | last_spread | last_price | matrix | hier fair |
| --- | --- | --- | --- | --- | --- | --- |
| 0.05 | 0.062 | [0.055, 0.069] | 0.064 | 0.057 | 0.058 | 0.060 |
| 0.10 | 0.124 | [0.115, 0.133] | 0.123 | 0.116 | 0.111 | 0.117 |
| 0.15 | 0.182 | [0.171, 0.193] | 0.181 | 0.171 | 0.163 | 0.175 |
| 0.20 | 0.240 | [0.229, 0.253] | 0.232 | 0.223 | 0.212 | 0.230 |
| 0.25 | 0.293 | [0.281, 0.306] | 0.279 | 0.277 | 0.267 | 0.290 |
| 0.30 | 0.345 | [0.332, 0.358] | 0.332 | 0.324 | 0.321 | 0.346 |
| 0.35 | 0.395 | [0.381, 0.409] | 0.381 | 0.372 | 0.373 | 0.397 |
| 0.40 | 0.443 | [0.429, 0.457] | 0.429 | 0.424 | 0.425 | 0.453 |
| 0.45 | 0.491 | [0.477, 0.505] | 0.480 | 0.475 | 0.475 | 0.499 |
| 0.50 | 0.531 | [0.517, 0.545] | 0.522 | 0.527 | 0.532 | 0.546 |
| 0.55 | 0.579 | [0.565, 0.593] | 0.571 | 0.578 | 0.588 | 0.593 |
| 0.60 | 0.624 | [0.611, 0.638] | 0.619 | 0.628 | 0.635 | 0.642 |
| 0.65 | 0.672 | [0.659, 0.685] | 0.666 | 0.673 | 0.690 | 0.687 |
| 0.70 | 0.719 | [0.706, 0.731] | 0.716 | 0.720 | 0.739 | 0.735 |
| 0.75 | 0.770 | [0.758, 0.781] | 0.760 | 0.768 | 0.789 | 0.778 |
| 0.80 | 0.816 | [0.805, 0.827] | 0.806 | 0.813 | 0.837 | 0.826 |
| 0.85 | 0.862 | [0.852, 0.871] | 0.854 | 0.856 | 0.884 | 0.874 |
| 0.90 | 0.908 | [0.900, 0.916] | 0.902 | 0.902 | 0.923 | 0.925 |
| 0.95 | 0.950 | [0.944, 0.956] | 0.947 | 0.947 | 0.961 | 0.966 |
| 0.99 | 0.985 | [0.981, 0.988] | 0.985 | 0.985 | 0.990 | 0.987 |

### Rolling 90% coverage around the credit_stress event, scenario credit_stress (business-day offsets)

| offset | daily cov filtered | daily cov unfiltered | rolling 10d filtered | rolling 10d unfiltered | m_t |
| --- | --- | --- | --- | --- | --- |
| -5 | 0.964 | 1.000 | 0.916 | 0.919 | 0.98 |
| -1 | 0.880 | 0.880 | 0.915 | 0.931 | 0.98 |
| 0 | 0.000 | 0.000 | 0.806 | 0.823 | 1.01 |
| 1 | 0.879 | 0.000 | 0.815 | 0.714 | 7.07 |
| 2 | 1.000 | 0.000 | 0.814 | 0.632 | 7.48 |
| 3 | 1.000 | 0.000 | 0.826 | 0.539 | 7.50 |
| 4 | 1.000 | 0.654 | 0.839 | 0.521 | 7.49 |
| 5 | 1.000 | 0.897 | 0.844 | 0.511 | 7.34 |
| 7 | 1.000 | 1.000 | 0.850 | 0.523 | 7.00 |
| 9 | 1.000 | 1.000 | 0.886 | 0.573 | 6.65 |
| 10 | 1.000 | 1.000 | 0.986 | 0.670 | 6.46 |
| 11 | 1.000 | 1.000 | 1.000 | 0.785 | 6.27 |
| 12 | 1.000 | 1.000 | 1.000 | 0.860 | 6.08 |
| 13 | 1.000 | 1.000 | 1.000 | 0.956 | 5.90 |
| 15 | 1.000 | 1.000 | 1.000 | 1.000 | 5.55 |
| 20 | 1.000 | 1.000 | 1.000 | 1.000 | 4.76 |
| 25 | 1.000 | 1.000 | 1.000 | 0.996 | 4.08 |
| 30 | 1.000 | 1.000 | 1.000 | 0.996 | 3.50 |
| 40 | 1.000 | 1.000 | 1.000 | 1.000 | 2.59 |

### Rolling 90% coverage around the credit_stress event, scenario baseline (business-day offsets)

| offset | daily cov filtered | daily cov unfiltered | rolling 10d filtered | rolling 10d unfiltered | m_t |
| --- | --- | --- | --- | --- | --- |
| -5 | 0.909 | 1.000 | 0.913 | 0.919 | 1.02 |
| -1 | 0.898 | 0.880 | 0.904 | 0.931 | 1.00 |
| 0 | 0.000 | 0.000 | 0.810 | 0.823 | 1.01 |
| 1 | 0.477 | 0.091 | 0.766 | 0.726 | 3.29 |
| 2 | 0.896 | 0.045 | 0.758 | 0.645 | 3.91 |
| 3 | 0.947 | 0.154 | 0.771 | 0.568 | 4.10 |
| 4 | 0.993 | 0.500 | 0.786 | 0.534 | 4.22 |
| 5 | 0.990 | 0.690 | 0.794 | 0.502 | 4.21 |
| 7 | 1.000 | 0.955 | 0.810 | 0.506 | 4.12 |
| 9 | 1.000 | 0.968 | 0.837 | 0.547 | 3.96 |
| 10 | 1.000 | 1.000 | 0.935 | 0.644 | 3.86 |
| 11 | 1.000 | 1.000 | 0.983 | 0.747 | 3.76 |
| 12 | 1.000 | 1.000 | 0.994 | 0.820 | 3.66 |
| 13 | 1.000 | 1.000 | 0.998 | 0.899 | 3.56 |
| 15 | 1.000 | 1.000 | 1.000 | 0.979 | 3.36 |
| 20 | 0.993 | 0.963 | 0.999 | 0.996 | 2.92 |
| 25 | 1.000 | 1.000 | 0.996 | 0.989 | 2.52 |
| 30 | 1.000 | 1.000 | 0.997 | 0.993 | 2.18 |
| 40 | 0.991 | 1.000 | 0.994 | 1.000 | 1.67 |

### Rolling 90% coverage around the rate_shock event, scenario rate_shock (business-day offsets)

| offset | daily cov filtered | daily cov unfiltered | rolling 10d filtered | rolling 10d unfiltered | m_t |
| --- | --- | --- | --- | --- | --- |
| -5 | 0.885 | 0.885 | 0.886 | 0.890 | 0.94 |
| -1 | 0.920 | 0.920 | 0.867 | 0.867 | 0.99 |
| 0 | 0.880 | 0.920 | 0.869 | 0.873 | 0.98 |
| 1 | 0.773 | 0.773 | 0.857 | 0.861 | 0.99 |
| 2 | 0.952 | 0.952 | 0.859 | 0.863 | 0.99 |
| 3 | 0.967 | 0.967 | 0.873 | 0.876 | 0.98 |
| 4 | 0.857 | 0.857 | 0.866 | 0.870 | 0.98 |
| 5 | 0.957 | 0.957 | 0.872 | 0.876 | 0.98 |
| 7 | 0.889 | 0.889 | 0.887 | 0.891 | 0.95 |
| 9 | 0.952 | 0.952 | 0.899 | 0.906 | 0.95 |
| 10 | 0.923 | 0.962 | 0.903 | 0.910 | 0.95 |
| 11 | 0.889 | 0.889 | 0.912 | 0.919 | 0.96 |
| 12 | 0.913 | 0.913 | 0.909 | 0.916 | 0.96 |
| 13 | 0.889 | 0.889 | 0.901 | 0.909 | 0.97 |
| 15 | 0.933 | 0.933 | 0.910 | 0.917 | 0.94 |
| 20 | 0.957 | 0.913 | 0.908 | 0.904 | 1.05 |
| 25 | 0.929 | 0.929 | 0.902 | 0.878 | 1.03 |
| 30 | 0.917 | 0.917 | 0.894 | 0.871 | 1.02 |
| 40 | 0.969 | 0.969 | 0.907 | 0.922 | 1.00 |

### Rating actions (hier hold-outs by business days since the issuer's last action)

| scenario | since action bd | n | 90% coverage | Wilson | MAE bp |
| --- | --- | --- | --- | --- | --- |
| baseline | 0-5 | 8 | 0.375 | [0.137, 0.694] | 17.27 |
| baseline | 6-20 | 22 | 0.909 | [0.722, 0.975] | 9.65 |
| baseline | 21-60 | 81 | 0.901 | [0.817, 0.949] | 8.19 |
| baseline | none within 60 | 4861 | 0.904 | [0.895, 0.912] | 8.64 |
| downgrade_wave | 0-5 | 33 | 0.636 | [0.466, 0.778] | 23.97 |
| downgrade_wave | 6-20 | 90 | 0.878 | [0.794, 0.930] | 12.42 |
| downgrade_wave | 21-60 | 273 | 0.901 | [0.860, 0.931] | 8.62 |
| downgrade_wave | none within 60 | 4506 | 0.905 | [0.896, 0.913] | 8.87 |

### Hold-out MAE (bp) by group, baseline

| group | n | hier | last_spread | last_price | matrix |
| --- | --- | --- | --- | --- | --- |
| all | 4972 | 8.65 | 10.42 | 14.36 | 20.11 |
| <=5 | 3249 | 6.88 | 6.69 | 8.75 | 17.20 |
| 6-20 | 1105 | 11.20 | 12.82 | 19.43 | 24.22 |
| 21-60 | 421 | 13.40 | 21.63 | 33.10 | 26.69 |
| >60 | 115 | 14.99 | 42.47 | 49.42 | 36.67 |
| never | 82 | 10.98 | 23.10 | 23.10 | 23.10 |
| AAA | 1949 | 7.28 | 8.02 | 11.50 | 17.97 |
| AA | 2260 | 9.30 | 11.03 | 14.85 | 20.51 |
| A | 613 | 9.43 | 13.08 | 16.43 | 20.60 |
| BBB | 144 | 13.19 | 21.82 | 36.06 | 34.52 |
| BB and below | 6 | 18.88 | 13.89 | 26.69 | 171.32 |

### Hold-out 90% coverage by group, baseline (hier)

| group | n | no interval | 90% coverage [Wilson] | width mean / median bp | Winkler bp |
| --- | --- | --- | --- | --- | --- |
| all | 4972 | 0 | 0.903 [0.895, 0.911] | 45.6 / 27.3 | 61.8 |
| <=5 | 3249 | 0 | 0.900 [0.889, 0.910] | 37.0 / 23.4 | 53.3 |
| 6-20 | 1105 | 0 | 0.910 [0.891, 0.925] | 60.1 / 36.8 | 73.9 |
| 21-60 | 421 | 0 | 0.936 [0.908, 0.956] | 69.3 / 44.1 | 84.6 |
| >60 | 115 | 0 | 0.826 [0.747, 0.885] | 58.9 / 35.3 | 100.3 |
| never | 82 | 0 | 0.890 [0.804, 0.941] | 51.0 / 39.3 | 65.8 |
| AAA | 1949 | 0 | 0.924 [0.911, 0.935] | 42.6 / 25.4 | 53.4 |
| AA | 2260 | 0 | 0.888 [0.874, 0.900] | 47.1 / 29.2 | 67.6 |
| A | 613 | 0 | 0.897 [0.871, 0.919] | 46.4 / 27.2 | 64.5 |
| BBB | 144 | 0 | 0.889 [0.827, 0.930] | 58.1 / 39.1 | 72.4 |
| BB and below | 6 | 0 | 1.000 [0.610, 1.000] | 73.5 / 66.1 | 73.5 |

### Fair-value coverage and widths at 90%, baseline (all live bond-days)

| method | n | fair 90% coverage | yield width mean / median bp | price width mean / median |
| --- | --- | --- | --- | --- |
| hier | 68756 | 0.928 | 58.6 / 37.4 | 1.89 / 1.16 |
| matrix | 68756 | 0.896 | 133.1 / 100.3 | 4.36 / 2.95 |
| last_spread | 68756 | 0.855 | 77.7 / 46.3 | 2.48 / 1.47 |
| last_price | 68756 | 0.868 | 94.1 / 78.0 | 3.04 / 2.03 |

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
| 1000 | clean_price | 0.562 | 0.590 | 0.670 | 1.78e+06 | 6.18e+04 | 38.6 |
| 1000 | risk | 0.880 | 1.122 | 1.618 | 1.14e+06 | 3.35e+04 | 64.8 |
| 1000 | yield | 3.447 | 5.023 | 5.969 | 2.9e+05 | 1.71e+04 | 12.6 |
| 1000 | flow build (once) | 197.0 |  |  | 5.08e+03 |  |  |
| 10000 | clean_price | 8.733 | 10.394 | 11.218 | 1.15e+06 | 5.62e+04 | 17.5 |
| 10000 | risk | 13.905 | 16.258 | 16.725 | 7.19e+05 | 3.53e+04 | 17.0 |
| 10000 | yield | 81.834 | 90.886 | 95.378 | 1.22e+05 | 1.79e+04 | 6.8 |
| 10000 | flow build (once) | 1891.9 |  |  | 5.29e+03 |  |  |
| 100000 | clean_price | 119.012 | 119.269 | 119.292 | 8.4e+05 |  |  |
| 100000 | risk | 191.191 | 196.899 | 197.689 | 5.23e+05 |  |  |
| 100000 | yield | 784.000 | 833.422 | 838.096 | 1.28e+05 |  |  |
| 100000 | flow build (once) | 20219.0 |  |  | 4.95e+03 |  |  |

### Engine latency (horizon 120 business days)

| live bonds | issuers | timing | unit | n | p50 | p95 | p99 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 390 | 120 | value cold | s | 3 | 3.50 | 3.56 | 3.57 |
| 390 | 120 | value cold, no intervals | s | 3 | 1.01 | 1.02 | 1.02 |
| 390 | 120 | value warm | ms | 20 | 13.9 | 18.1 | 18.3 |
| 390 | 120 | value incremental | ms | 20 | 22.5 | 24.8 | 24.9 |
| 390 | 120 | holdout per day | ms | 20 | 29.6 | 33.8 | 34.2 |
| 1767 | 565 | value cold | s | 1 | 5.99 | 5.99 | 5.99 |
| 1767 | 565 | value cold, no intervals | s | 1 | 1.81 | 1.81 | 1.81 |
| 1767 | 565 | value warm | ms | 10 | 55.5 | 62.0 | 62.1 |
| 1767 | 565 | value incremental | ms | 20 | 75.6 | 88.2 | 89.1 |
| 1767 | 565 | holdout per day | ms | 20 | 61.4 | 66.9 | 67.5 |
| 9259 | 2824 | value cold | s | 1 | 25.11 | 25.11 | 25.11 |
| 9259 | 2824 | value cold, no intervals | s | 1 | 8.82 | 8.82 | 8.82 |
| 9259 | 2824 | value warm | ms | 10 | 246.3 | 439.4 | 528.0 |
| 9259 | 2824 | value incremental | ms | 20 | 258.2 | 503.1 | 507.2 |
| 9259 | 2824 | holdout per day | ms | 20 | 193.7 | 204.6 | 226.9 |

### Scaling exponent b (time ~ live bonds^b, p50)

| timing | b |
| --- | --- |
| holdout_per_day | 0.60 |
| value_cold | 0.63 |
| value_cold_no_intervals | 0.69 |
| value_incremental | 0.77 |
| value_warm | 0.91 |

### Full backtest wall time per scenario (one task, 4 methods, 190 days, sequential)

| scenario | seconds |
| --- | --- |
| baseline | 63.6 |
| calm | 65.0 |
| rate_shock | 63.8 |
| credit_stress | 66.1 |
| liquidity_drought | 56.2 |
| dirty_data | 63.7 |
| downgrade_wave | 67.6 |

Bench total: 698 s, mode full.

Backtest timings: total task-seconds 1515 over 22 tasks.
