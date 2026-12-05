# 1. Intervals target the next observed trade spread, not the fair value

- Status: accepted
- Date: 2026-12-04 (Step 04, [PR #4](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/4))

## Context

A holder of an illiquid bond needs a fair value every day, with a range that holds the truth with
a stated probability. The fair value is never observed. What the data contract provides is a
sparse stream of noisy trade prints (`trades.csv`), a risk-free curve and point-in-time ratings;
it has no dealer quotes or evaluated prices. A coverage claim is only worth making if it can be
checked on the data a user actually has, including real data without any ground truth.

## Decision

The prediction intervals target the spread at which the bond next trades. The scale of each
bond's interval is the predictive standard deviation of that target,

    sigma_hat^2 = var_surface + var_issuer + var_residual(lag) + sigma2_eta

where sigma2_eta is the trade noise: a print is a noisy observation of the fair spread. The
calibration scores come from hold-out predictions: on every observation day each bond that traded
is predicted without its own observation of that day, and its score is
|s_obs - s_hat| / sigma_hat. Fair-value coverage is measured in the backtest against the
simulator's truth and reported, but not claimed as a guarantee.

## Alternatives considered

- **Fair value as the target.** Rejected: it cannot be observed on real data, so its coverage
  could only be asserted through a model of the trade noise that the data cannot check. A
  conformal guarantee needs scores computed from observable outcomes.
- **Dealer quotes or evaluated prices as the target.** Rejected: they are not part of the data
  contract, and the challenge data has none.
- **A separate price-space target.** Rejected as unnecessary: the spread interval maps to yield
  and clean price through strictly monotone functions, so a spread is inside its interval exactly
  when its price is inside the price interval, and coverage transfers without loss.

## Consequences

- Coverage is testable on any dataset that follows the contract: the backtest holds out traded
  bonds and counts how often the interval contains the print. The quote check (`check-quote`)
  uses the same target, so its p-value has the same meaning.
- The intervals include trade noise, so they are wider than a fair-value band would be and
  over-cover the fair spread: 90% fair-value coverage is 0.954 in baseline against 0.904 for the
  hold-out target, and 0.973 with three times the trade noise.
- Known limitation: the guarantee is marginal over bonds and days, not for a particular bond or
  day, and the fair-value coverage is not guaranteed at all.
- Known limitation: only bonds that traded produce scores. A never-traded bond is calibrated on
  the hold-outs of the never-traded group (bonds at their first print), which assumes those are
  exchangeable with the bonds that still have not traded.

## Evidence

- Target, scale and guarantees: [methodology.md, 13.1](../methodology.md#131-target-and-scale)
  and [13.8](../methodology.md#138-what-is-and-is-not-guaranteed).
- Hold-out against fair-value coverage per scenario:
  [validation.md, scenarios table](../validation.md#scenarios-seed-20261206-hier-evaluation-days-70-259)
  and [fair-value coverage and widths](../validation.md#fair-value-coverage-and-widths-at-90-baseline-all-live-bond-days).
- Three times the trade noise: [generalization.md, findings](../generalization.md#findings),
  item 4.
