# 8. Vectorized NumPy bond math, checked against QuantLib

- Status: accepted
- Date: 2026-12-03 (Step 01, [PR #1](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/1))

## Context

Every valuation prices every live bond, solves a yield for every trade and maps every interval
bound from spread to yield and price. The backtest repeats this for 190 evaluation days, several
methods, 8 scenarios and, for two of them, 5 seeds, and the benchmarks go up to about 10,000 live bonds. The
conventions have to be exactly right: day counts, backward schedules with end-of-month rules and
stubs, accrued interest, and yields in each bond's own compounding.

## Decision

- `bondmath` depends only on the standard library and NumPy (enforced by an architecture test).
- A batch path holds cash flows as padded (n, m) arrays with a mask and computes price, risk and
  yield for all bonds at once; the yield solver is a vectorized safeguarded Newton method with
  bisection and status codes. The scalar path is kept and must agree with the batch path.
- QuantLib 1.44 is a test-only reference: parity tests compare schedules, prices and yields on
  generated bonds. It is a development dependency and never ships in the image.

## Alternatives considered

- **QuantLib at run time.** Rejected: a large compiled dependency in the image and one Python
  object per bond, priced in a loop. As an independent implementation it is more useful as the
  reference the engine is checked against.
- **A scalar Python loop.** Rejected: at 1,000 bonds the batch path is 35.5x faster for clean
  price, 33.7x for risk and 21.4x for yield.
- **A JIT or compiled extension.** Rejected: another pinned dependency and a compile step in the
  build, while the NumPy batch path already meets the latency targets.

## Consequences

- Parity with QuantLib 1.44 on 3,400 generated bonds (2,400 random, 600 month-end, 400
  single-period stubs) for every day count and frequency: schedules exactly, clean price within
  1e-9 per 100, yield within 1e-10. The batch path equals the scalar path within 1e-12.
- Batch clean price runs at 1.48e6 bonds/s and yield solving at 1.85e5 bonds/s at 100,000 bonds.
- Known limitation: building the cash-flow arrays is still per bond and runs at about 7,150
  bonds/s, so it dominates at scale (14.0 s for 100,000 bonds against 67.5 ms to price them).
  Cached vectorized schedules are the planned remedy.
- Known limitation: settlement is T+0 and coupon dates are not adjusted for holidays.

## Evidence

- Parity and invariants: [README, testing](../../README.md#testing).
- Conventions: [conventions.md](../conventions.md#batch-path).
- Throughput: [validation.md, bondmath throughput](../validation.md#bondmath-throughput).
- Import rule: [architecture.md, layers and dependency rules](../architecture.md#layers-and-dependency-rules).
