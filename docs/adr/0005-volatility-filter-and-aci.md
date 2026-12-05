# 5. A volatility filter plus adaptive conformal inference for regime shifts

- Status: accepted
- Date: 2026-12-04 (ACI in Step 04, [PR #4](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/4); volatility filter in Step 05, [PR #5](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/5))

## Context

Split conformal coverage needs the calibration scores to be exchangeable with today's score.
sigma_hat has no market-wide volatility term, so in a stress period every score is larger by a
common factor. Measured in Step 04 without a filter: a credit stress 10 days before a calm
evaluation window inflated the quantiles and gave 98% coverage at the 90% level; a stress that
starts after a calm window gives intervals that are too narrow until the window refills.

## Decision

- **Volatility filter.** A daily stress factor m from the hold-out scores of each observation day:
  v_d = median(z^2) / 0.45494 and m_next^2 = 0.94 m^2 + 0.06 v_d, using only days strictly before
  the valuation date. Calibration scores are divided by their own day's factor, and the interval
  is s_hat +/- q~ sigma_hat m_t. lambda = 0.94 is the RiskMetrics daily value, not tuned. This is
  the conformal analogue of filtered historical simulation.
- **Adaptive conformal inference** (Gibbs and Candes 2021, batch form) per group and level on top:
  alpha_(d+1) = clip(alpha_d + gamma (alpha - miss_d)), with a clipped alpha flagged
  `ALPHA_CLIPPED`.

## Alternatives considered

- **No adjustment.** Rejected: in credit_stress the unfiltered 90% coverage fails the Kupiec test
  (p 0.020), and on days +1 to +7 after the 3x credit jump its daily coverage is 0.33 to 0.80,
  against 0.70 to 0.97 with the filter. On a synthetic stream whose scale doubles, coverage on
  days 15 to 29 after the shift is 0.807 unfiltered and 0.917 filtered.
- **ACI alone.** Rejected as the main mechanism: alpha moves by at most gamma per day, so it
  adapts slowly. In the baseline ablation, switching ACI off leaves 90% coverage at 0.904, so ACI
  is kept for its long-run guarantee rather than for the measured coverage.
- **A shorter calibration window.** Rejected: it would react faster but leave fewer scores per
  staleness group, pushing more groups down the calibration ladder
  ([ADR 2](0002-split-conformal-mondrian-ladder.md)).
- **A GARCH model per day.** Rejected: more parameters to estimate from a few dozen scores a day;
  the EWMA with a fixed published lambda has nothing to tune on this data.

## Consequences

- The exchangeability assumption moves from the raw scores to the devolatilised scores, which is
  weaker when volatility clusters. On a stationary stream filtered and unfiltered coverage agree
  within 0.01; in baseline the full-horizon 90% coverage is 0.904 with the filter and 0.899
  without.
- ACI adds a distribution-free bound on the long-run miss rate,
  |(1/T) sum miss_t - alpha| <= (max(alpha_1, 1 - alpha_1) + gamma) / (gamma T), for unclipped
  alphas. It says nothing about a single day.
- Known limitation: a one-day level jump is missed on its own day. In credit_stress the jump-day
  90% coverage is 0.154 with hold-out MAE 49.1 bp, against 5.9 bp the day before.
- Known limitation: after a very large jump m decays with a half-life of about 11 observation
  days, so the intervals over-cover for several weeks (daily coverage 1.000 from day +10 to +30 in
  credit_stress). After a scale doubling the filtered version over-covers by about 1.5 to 4
  points until the post-shift days leave the 60-day window.

## Evidence

- Method and measured behaviour: [methodology.md, 13.4](../methodology.md#134-adaptive-conformal-inference)
  and [13.5](../methodology.md#135-volatility-filter-vol_filter-on-by-default).
- With and without the filter: [validation.md, filters table](../validation.md#without-the-level-index-and-without-the-volatility-filter-hier)
  and [credit_stress event window](../validation.md#90-coverage-around-the-credit_stress-event-scenario-credit_stress-business-day-offsets).
- ACI and filter ablations: [validation.md, ablations](../validation.md#ablations-baseline-seed-20261206-hier).
