# 2. Split conformal intervals with Mondrian staleness groups and a calibration ladder

- Status: accepted
- Date: 2026-12-04 (Step 04, [PR #4](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/4); ladder added in Step 06b, [PR #6](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/6))

## Context

Every bond needs intervals at 50, 80, 90, 95 and 99% whose coverage holds without assuming a
distribution for the errors. Errors grow with the time since a bond's last trade, so one
calibration set for all bonds would mix fresh bonds, which have small scores, with stale and
never-traded bonds, which have large ones. The stale groups are also the thinnest: in a 60-day
window the >60-day and never-traded groups had fewer than 50 hold-out scores.

## Decision

- **Split conformal on normalized scores.** With n calibration scores
  |s_obs - s_hat| / sigma_hat from days strictly before t, the level 1 - alpha quantile is the
  k-th smallest score, k = ceil((n + 1)(1 - alpha)). If k > n the quantile is infinite: the bounds
  are NaN and the bond is flagged `INSUFFICIENT_CALIBRATION`. A finite bound is never invented.
- **Mondrian groups** by business days since the previous trade: <=5, 6-20, 21-60, >60 and
  never traded. The coverage theorem then holds within each group.
- **Calibration ladder** per group and level, first rung with a finite quantile wins: the group
  in the 60-day window (at least 50 scores), the group in the 250-day extended window, the merged
  illiquid group (>60 and never, illiquid groups only), the pooled scores (flag `GROUP_POOLED`),
  else NaN. `calib_source` records the rung used.
- **Nesting:** quantiles are made non-decreasing across levels (cumulative maximum), which only
  widens intervals.

## Alternatives considered

- **Gaussian intervals s_hat +/- z sigma_hat.** Rejected: coverage would rest on normal errors
  and a correct sigma_hat. Here sigma_hat is only the scale of the score, so a misspecified
  variance is corrected by the empirical quantile, and the guarantee is finite-sample.
- **One pooled calibration set.** Rejected: its quantile is dominated by recently traded bonds.
  Measured before the ladder (Step 05b, baseline, 90%): >60-day bonds covered 0.819 and
  never-traded bonds 0.841.
- **Groups with a pooled fallback below 50 scores** (the Step 04 to 05b design). Rejected for the
  same reason: the thin illiquid groups always fell back to the pooled quantile.

## Consequences

- Under exchangeability of scores within a group, 1 - alpha <= P(cover) <= 1 - alpha + 1/(n + 1)
  (the upper bound needs continuous scores). With the ladder the baseline 90% coverage is 0.932
  for >60-day bonds and 0.915 for never-traded bonds in Step 06b, against 0.819 and 0.841 before.
- The illiquid bonds get their own, wider quantiles: live 90% yield width in calm rose from 31.4
  to 34.1 bp, while hold-out widths of fresh bonds barely moved (<=5 days: 24.6 to 24.4 bp).
- Known limitation: the 250-day extended window reaches the start of the data, where every bond
  counts as never traded and fits use little history. Never-traded intervals are conservative in
  calm markets (90% coverage 0.95 to 0.97 on 3 of 5 seeds); 57 of the 60 acceptance checks were
  met, and the 3 failures are all over-coverage. Censoring that warm-up period is future work.
- Known limitation: the guarantee needs exchangeability, which regime changes break; the
  volatility filter and ACI ([ADR 5](0005-volatility-filter-and-aci.md)) address that.
- The thresholds (50 scores, 60 and 250 days) are variance heuristics, not part of the guarantee,
  which needs only a finite quantile from exchangeable scores.

## Evidence

- Method: [methodology.md, 13.2](../methodology.md#132-split-conformal-calibration),
  [13.3](../methodology.md#133-mondrian-groups) and
  [13.6](../methodology.md#136-nesting-mapping-and-grades).
- Before and after the ladder: [validation.md, acceptance checks](../validation.md#acceptance-checks-step-06b),
  [findings 1, 2 and 5](../validation.md#findings-step-06b) and
  [coverage by staleness group](../validation.md#step-05b-vs-step-06b-90-hold-out-coverage-by-staleness-group-hier-seed-20261206).
- Without Mondrian groups: [validation.md, ablations](../validation.md#ablations-baseline-seed-20261206-hier),
  row `no_mondrian` (hold-out 90% coverage 0.905, fair-value 90% coverage 0.916 against 0.954).
