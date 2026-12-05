# 3. A hierarchical additive spread model instead of a black-box regressor

- Status: accepted
- Date: 2026-12-04 (Step 03, [PR #3](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/3))

## Context

The model has to price bonds that traded recently, bonds that last traded months ago and bonds
that never traded, from a few dozen prints a day. Spreads must be
non-decreasing in rating. The uncertainty layer needs a predictive variance per bond, and every
hold-out day refits the model once per fold. A valuation also has to be explainable to the person
who uses it.

## Decision

    spread = S_t(x) + u_k(t) + e(t)

- **Surface S_t(x):** rating, sector and seniority effects plus a rating-dependent tenor slope,
  fitted by weighted ridge regression; rating effects are projected onto a non-decreasing
  sequence by pool-adjacent-violators and the slope is kept non-negative, so S is non-decreasing
  in rating at every tenor.
- **Issuer effect u_k:** empirical-Bayes shrinkage of the issuer's mean residual, with the
  shrinkage constant kappa estimated across issuers by the method of moments.
- **Bond residual e(t):** an AR(1) signal observed with trade noise, decayed with the time since
  the bond's last trade and shrunk by its signal-to-noise ratio.

Each component has a closed-form variance, and their sum plus the trade noise is sigma_hat
([ADR 1](0001-observable-next-trade-target.md)).

## Alternatives considered

- **Gradient-boosted trees or a neural network on bond attributes.** Rejected: monotonicity in
  rating would need extra constraints, there is no per-component variance to feed sigma_hat, a
  refit per hold-out fold and day multiplies an already dominant cost, and a few dozen prints a
  day is little data for a flexible model. The result also could not be decomposed the way
  `ivengine explain` decomposes a valuation.
- **Rating x tenor matrix of median spreads.** Kept as a baseline. Hold-out MAE in baseline:
  20.35 bp against 6.73 bp for the hierarchical model.
- **Last traded spread carried forward.** Kept as a baseline. Hold-out MAE in baseline: 10.54 bp;
  the hierarchical model is better in all 8 scenarios (Diebold-Mariano p at most 3e-04).

## Consequences

- Each component can be inspected (`ivengine explain`) and switched off for measurement. In the
  baseline ablations hold-out MAE is 6.73 bp for the full model, 7.50 bp without issuer effects,
  7.80 bp without the bond residual and 8.71 bp without the level index.
- Monotonicity in rating is a tested property, not a hope.
- Known limitation: the structure is additive. Issuer effects and the last bond residual are not
  scaled with the level index; a fully proportional model is future work.
- Known limitation: an issuer that reprices with no rating action is absorbed through its own
  prints only ([ADR 7](0007-corroborated-outlier-rejection.md)). In the unseen issuer_repricing
  variant the last-spread baseline had the lower hold-out MAE (8.75 against 9.35 bp).
- Known limitation: accuracy is bounded by the prints. With three times the trade noise, hold-out
  MAE rises from 8.18 to 14.46 bp.

## Evidence

- Formulas: [methodology.md, 6](../methodology.md#6-systematic-surface-s_tx-modelssurfacepy),
  [7](../methodology.md#7-issuer-effects-modelsshrinkagepy),
  [8](../methodology.md#8-bond-residual-dynamics-modelsresidualpy-residualconfig) and
  [9](../methodology.md#9-point-estimate).
- Ablations: [validation.md, ablations](../validation.md#ablations-baseline-seed-20261206-hier).
- Against the baselines: [validation.md, accuracy tests](../validation.md#accuracy-tests-hier-minus-baseline-negative-favours-hier-newey-west-190-days)
  and [generalization.md, findings](../generalization.md#findings), items 2 and 4.
