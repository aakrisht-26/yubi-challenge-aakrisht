# 4. A seeded synthetic market with ground truth, isolated from the engine

- Status: accepted
- Date: 2026-12-04 (Step 02, [PR #2](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/2))

## Context

Real Indian OTC trade data is not freely available. Without data the engine cannot be developed,
and without ground truth its fair-value error cannot be measured at all. Stress cases (a rate
shock, a credit jump, a liquidity drought, dirty data, issuer repricings) must be producible on
demand and one at a time. At the same time the engine has to run unchanged on real data, which
has no truth.

## Decision

- The `sim` package generates a seeded market with curve dynamics, credit regimes, rating actions,
  sparse trading and noisy or erroneous prints. It writes the four input files of the data
  contract, a separate truth folder (fair values, curve parameters, events) and a manifest, and
  is byte-reproducible per seed.
- The engine side never imports `sim`, and only `sim` (which writes it) and `backtest` (which
  reads it) refer to the truth folder. Both rules are enforced by architecture tests.
- Every stress preset is the calm market plus exactly one effect, with the same random streams,
  so each scenario isolates one stress.

## Alternatives considered

- **Real market data.** Not freely available for Indian corporate bond trades.
- **Hand-made fixtures only.** Rejected as the main data source: they have no ground truth and no
  scale. The shipped fixture `tests/fixtures/tiny_market` has 3 bonds, too few for a calibrated
  interval, so every bond gets grade D and `INSUFFICIENT_CALIBRATION`.
- **Letting the engine read the truth** (for calibration or diagnostics). Rejected: the engine
  would no longer run unchanged on real data, and any metric could leak the answer.

## Consequences

- Fair-value metrics, 8 scenarios, 5 seeds, ablations and a generalization study on 13
  unseen variants are all possible, and the demo needs no external data or network.
- The engine reads only files that follow the data contract, so the same code values a user's
  own directory (`ivengine value --data DIR`).
- Known limitation: every result is on synthetic data, and the engine has not been run on real
  Indian OTC prints. The generalization study varies the simulator's parameters, not its model,
  so it shows robustness to parameter shifts, not to a different data-generating process.
- Known limitation: the simulator's modelling choices (for example a common credit factor whose
  loading grows with the rating notch) shape what the backtest can detect.

## Evidence

- Layering rules and the tests that enforce them:
  [architecture.md, layers and dependency rules](../architecture.md#layers-and-dependency-rules).
- Scenarios: [methodology.md, 14](../methodology.md#14-backtest-and-statistical-validation-backtest-backtestconfig)
  and [validation.md, scenarios table](../validation.md#scenarios-seed-20261206-hier-evaluation-days-70-259).
- Unseen variants and the stated limitation:
  [generalization.md](../generalization.md#findings).
- Simulator output files: [data-contract.md, simulator output](../data-contract.md#simulator-output).
