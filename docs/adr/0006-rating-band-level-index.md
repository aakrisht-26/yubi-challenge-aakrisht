# 6. A rating-band level index for common spread moves

- Status: accepted
- Date: 2026-12-04 (global index in Step 05, [PR #5](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/5); rating bands in Step 06b, [PR #6](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/6))

## Context

The surface is fitted on a 60-day window with a 20-day half-life, so a market-wide spread jump on
one day reaches it over several days. Measured in Step 05 before any level term: on the day of a
3x credit jump the hold-out MAE was 231 bp and the intervals missed for 4 days. A common credit
move is also not the same for every rating: in the simulator the baseline jump adds 60 bp to a
5-year AAA spread of about 71 bp (+85%) and 180 bp to a 5-year BBB spread of about 288 bp (+62%).

## Decision

- A daily relative index per rating band (AAA to AA-, A+ to A-, BBB+ and below). Its return is
  the symmetric notional-weighted median of the relative residuals against the previous day's fit,
  shrunk by n_eff / (n_eff + 5); each band's return is shrunk toward the global return with
  kappa_band = 5, and a band with fewer than 5 usable prints follows the global return.
- Before the surface is fitted at t, every window observation is rolled to t's level with its own
  band's index: s_adj = s_obs I_b,t / I_b,(day of obs).
- Guards: observations with a fitted spread under 10 bp are left out, a day with fewer than 5
  usable observations carries the index forward, and the index stays positive.
- No lookahead: the index at t uses observations dated on or before t, and each hold-out fold
  recomputes day t's return without its own bonds.

## Alternatives considered

- **No level index.** Rejected: baseline hold-out MAE 8.71 bp against 6.73 bp with the index;
  credit_stress 17.77 against 7.77 bp, with a mean live 90% yield width of 231.5 against 47.5 bp.
- **One global index for every rating.** Rejected: it rolled pre-jump BBB observations up too
  far. For the 11-year BBB bond of fan chart 1, the mean absolute price error over the 60 days
  after the baseline jump was 4.71 points with one index and 1.63 with the bands; fair MAE for
  BBB+ and below fell from 32.6 to 20.5 bp.
- **An additive (basis point) index.** Rejected: the common factor moves wider-spread ratings by
  more basis points, so one relative move describes a common shock better than one additive move.
- **A larger kappa_band, or band indices only on days with a significant common move.** Either
  would reduce the cost below, but would be chosen after seeing the results, so neither was
  applied.

## Consequences

- The level index is the largest single accuracy component in the ablations.
- Known limitation: the band indices cost a small, statistically significant amount of accuracy
  where every rating moves alike: hold-out MAE +0.12 bp in calm, +0.39 bp in liquidity_drought and
  +0.16 bp in downgrade_wave (2% to 5%, paired Diebold-Mariano p < 0.001). Each band index is
  estimated from about a third of the day's prints, so it is noisier than the global one.
- Known limitation: a very large jump is only partly absorbed on its own day. In credit_stress the
  jump-day hold-out MAE is 49.1 bp against 5.9 bp the day before.
- Known limitation: within a band the move is still proportional, and issuer effects and bond
  residuals are not rolled with the index (future work).

## Evidence

- Method and measurements: [methodology.md, 6.1](../methodology.md#61-daily-market-level-index-modelslevelpy-level_indexenabled-on-by-default).
- Bands against one index: [validation.md, findings 3 and 4](../validation.md#findings-step-06b),
  [MAE by rating band](../validation.md#step-05b-vs-step-06b-mae-by-rating-band-hier-seed-20261206)
  and [the paired accuracy test](../validation.md#paired-accuracy-test-step-06b-minus-step-05b-code-hier-seed-20261206-day-block-bootstrap-95-and-diebold-mariano-on-daily-mae).
- With and without the index: [validation.md, filters table](../validation.md#without-the-level-index-and-without-the-volatility-filter-hier)
  and [ablations](../validation.md#ablations-baseline-seed-20261206-hier).
