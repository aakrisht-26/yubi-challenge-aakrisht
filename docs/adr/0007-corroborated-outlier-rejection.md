# 7. Reject cross-sectional outliers only when nothing corroborates them

- Status: accepted (supersedes the unconditional rejection of Steps 03 to 07b)
- Date: 2026-12-06 (Step 07c, [PR #9](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/9))

## Context

Trade data contains fat-finger prints, and one bad print must not move the fit. The
cross-sectional filter (stage (b)) flags a print whose residual against the previous day's fit is
both a robust outlier (z above the threshold) and larger than 75 bp. A flagged print alone cannot
tell a bad print from an issuer that really repriced. Until Step 07b every flagged print was
rejected. Because each day is judged against a fit that never saw the move, an issuer that
repriced with no rating action was rejected on every later day too and valued at its old level
with normal-looking intervals. An independent review reproduced this with a +150 bp move: before
the fix no later print of the issuer was inside its 90% interval.

## Decision

A candidate is rejected only if nothing backs it. Two residuals are comparable when they have the
same sign and the smaller is at least half the larger. A candidate is accepted, valid from its own
day, when a comparable residual exists for another bond of the issuer on the same day, for any
print of the issuer within the previous 5 business days, or for the issuer's previous trading
day. Otherwise it is pending and is confirmed or rejected by the issuer's next prints. A confirmed
move becomes an issuer repricing: its size is the median of the residuals that confirmed it, it
shifts the issuer's earlier residuals and the prior mean of its issuer effect, and it applies only
from the confirming day on. Hold-out folds never confirm a move through their own prints. Flags:
`OUTLIER_PENDING` and `REPRICING_ABSORBED`.

## Alternatives considered

- **Reject every candidate** (the old rule). Rejected: repricings stick. On the unseen
  issuer_repricing seeds with corroboration off, the median error 40 business days after a move of
  120 bp or more was 148.4 bp (0 of 9 issuers within 20 bp of the truth), against 12.3 bp (5 of 9)
  with the new rule.
- **Accept every print.** Rejected: a fat finger would enter the fit. The tested invariant is that
  an isolated bad print stays out of every fit and moves other bonds by less than 0.5 bp.
- **An absolute band for "comparable".** Rejected: a ratio keeps the rule the same for an 80 bp
  and a 300 bp move.
- **Repricing only on a rating action.** Rejected: the case to handle is exactly a repricing with
  no rating action.

## Consequences

- On unseen seeds the error of all live valuations against the truth fell from 12.34 to 11.88 bp
  and the 90% coverage of the true spread rose from 0.908 to 0.921.
- Known limitation: two errors in the same direction and of comparable size on one issuer confirm
  each other. In dirty_data (ten times the error rate) hold-out MAE rose by 0.20 bp a day
  (Diebold-Mariano p 0.043) and fair MAE from 7.36 to 7.90 bp.
- Known limitation: a repricing waits for the issuer's own prints. The first print after an
  unseen event came a median 10 business days later (at most 34); a thinly traded issuer stays at
  its old level, flagged `OUTLIER_PENDING`, until it trades again.
- Known limitation: a move under the 75 bp floor is never a candidate and is absorbed only at the
  model's normal speed. In the unseen issuer_repricing variant the last-spread baseline had the
  lower hold-out MAE (8.75 against 9.35 bp).
- The rules were developed on the review's case and on issuer_repricing with seed 20261206; that
  is development data. The evidence is the run on unseen seeds 31001 to 31003, made once after
  the rules were fixed.

## Evidence

- Rules C1 to C8 and their limits: [methodology.md, 4](../methodology.md#4-outlier-stage-b-modelsestimatorpy).
- Effect on the backtest: [validation.md, Step 07c](../validation.md#step-07c-fixes-from-the-independent-review).
- Unseen seeds, per event, with corroboration on and off:
  [generalization.md, issuer repricing on unseen seeds](../generalization.md#issuer-repricing-on-unseen-seeds).
