# Architecture decision records

One record per major design decision, in [MADR](https://adr.github.io/madr/) style: the context,
the decision, the alternatives considered and why each was rejected, the consequences including
known limitations, and links to the evidence. Every number in these records is quoted from
[validation.md](../validation.md), [generalization.md](../generalization.md),
[methodology.md](../methodology.md) or the README; none was measured for this page.

| no. | decision | status | date | introduced in |
| --- | --- | --- | --- | --- |
| 1 | [Intervals target the next observed trade spread, not the fair value](0001-observable-next-trade-target.md) | accepted | 2026-12-04 | Step 04 |
| 2 | [Split conformal intervals with Mondrian staleness groups and a calibration ladder](0002-split-conformal-mondrian-ladder.md) | accepted | 2026-12-04 | Steps 04 and 06b |
| 3 | [A hierarchical additive spread model instead of a black-box regressor](0003-hierarchical-additive-spread-model.md) | accepted | 2026-12-04 | Step 03 |
| 4 | [A seeded synthetic market with ground truth, isolated from the engine](0004-synthetic-market-isolated-ground-truth.md) | accepted | 2026-12-04 | Step 02 |
| 5 | [A volatility filter plus adaptive conformal inference for regime shifts](0005-volatility-filter-and-aci.md) | accepted | 2026-12-04 | Steps 04 and 05 |
| 6 | [A rating-band level index for common spread moves](0006-rating-band-level-index.md) | accepted | 2026-12-04 | Steps 05 and 06b |
| 7 | [Reject cross-sectional outliers only when nothing corroborates them](0007-corroborated-outlier-rejection.md) | accepted | 2026-12-06 | Step 07c |
| 8 | [Vectorized NumPy bond math, checked against QuantLib](0008-vectorized-bond-math-quantlib-parity.md) | accepted | 2026-12-03 | Step 01 |
| 9 | [uv lockfile and digest-pinned Docker images for reproducibility](0009-uv-lock-digest-pinned-docker.md) | accepted | 2026-12-03 | Step 00 |

A new record gets the next number and the same sections. A decision that is replaced keeps its
file, with its status changed to "superseded by" the new record.
