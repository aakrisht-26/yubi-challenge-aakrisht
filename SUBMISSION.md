**Submission Header:** Problem 2: Illiquid Asset Valuation & Uncertainty Calibration

**Candidate Name:** Aakrisht Yadav

**Institution & Roll Identifier:** Vellore Institute of Technology, Chennai | 23BDS1149

**GitHub Repository Link:** https://github.com/aakrisht-26/yubi-challenge-aakrisht

**Target Commit Hash:** TO_BE_SET_AT_FREEZE

## 1. Problem Definition

- **Understanding of the problem:** most Indian corporate bonds do not trade on a given day, yet holders must mark them daily. Each bond needs a fair value plus a range that contains its next traded spread with a stated probability. Fair value is never observed; only sparse, noisy trade prints are, so calibration must target those prints.

## 2. Solution Approach with usecase

- **Step by step, from the user's point of view:**
  1. An analyst runs `value --asof` on the day's files and gets each bond's yield, spread, price, risk, 50 to 99% ranges, grade and flags.
  2. Before booking a dealer quote, `check-quote` gives a conformal p-value.
  3. For collateral, the lower 90% price bound is a defensible haircut.
- **Decision trade-offs and rationale:**
  - next-trade spread as target: observable, so coverage is testable;
  - conformal over parametric intervals: finite-sample coverage without a distributional assumption;
  - hierarchical model over a black box: every component is inspectable;
  - seeded simulator with ground truth: real OTC prints are unavailable.

## 3. User Interface Design wherever applicable

- CLI: `validate`, `value`, `check-quote`, `demo`, `backtest`, `bench`; exit codes 0, 2, 3, 4.
- `report.html`: one offline page with a sortable valuation table, fan charts, calibration curve, coverage and error by staleness, event windows, data quality and the quote check.
- Machine-readable: `valuations.csv`, `valuations.json`, `summary.json`, `data_quality.json`.

## 4. System Architecture & Technical Approach

- **Formulation:** yield = risk-free curve + spread (effective annual); spread = surface (rating, sector, seniority, tenor, rolled by a rating-band level index) + shrunk issuer effect + decayed bond residual. The interval is ŝ ± q·σ̂·m, q being the ⌈(n+1)(1-α)⌉-th calibration score, so 1-α ≤ P(cover) ≤ 1-α+1/(n+1) under exchangeability. Scores come from the bond's staleness group (falling back to a 250-day window, then a merged illiquid group), divided by a daily stress factor m; adaptive conformal inference corrects α online.
- **Data structures and algorithms:** padded cash-flow arrays price 1,126,061 bonds/s; profiled Nelson-Siegel avoids nonlinear search; weighted ridge plus PAV keeps spreads monotone in rating; empirical Bayes shrinks thin issuers; daily fits are memoized. Bond math matches QuantLib 1.44 on 3,400 bonds.

## 5. Invariants, Concurrency & Edge Conditions

- **Invariants:** QuantLib parity; price strictly decreasing in yield; no lookahead; determinism and identical output for any `--jobs`; idempotent ingestion; nested intervals; exact coverage transfer to price; NaN plus flag instead of a fake bound.
- **Edge and adversarial cases:** fat-finger prints, duplicates, no trades, weekend and pre-history dates, defaulted issuers, single-bond and single-rating markets, rate and credit shocks, liquidity drought.

## 6. Empirical Benchmarks & Performance Metrics

- **Results** (hold-outs, business days 70 to 259):

| | 50% | 90% | 99% | hier MAE | last_spread MAE |
| --- | --- | --- | --- | --- | --- |
| baseline | 0.502 | 0.900 | 0.991 | 6.76 bp | 10.54 bp |
| calm | 0.500 | 0.902 | 0.991 | 6.46 bp | 7.83 bp |

  Baseline 90% day-bootstrap [0.888, 0.910]; >60-day bonds 0.932, never-traded 0.915. hier beats last_spread in all 7 scenarios (DM p ≤ 3e-04).

| latency | 390 bonds | 9259 bonds |
| --- | --- | --- |
| cold `value()` | 3.66 s | 21.95 s |
| warm `value()` p50 / p99 | 15.0 / 19.2 ms | 225.9 / 453.8 ms |
| `holdout()` per day | 32.3 ms | 237.7 ms |

  Batch yield solving: 157,597 bonds/s at 100k, 12x a scalar loop.
- **Environment and data:** laptop on mains power, 12th Gen Intel(R) Core(TM) i7-12650H, 16 threads, Python 3.12.13. Seed 20261206; 260 business days, 120 issuers, Poisson trading, noisy and fat-finger prints.

## 7. Trade-Off Analysis & Scalability Limits

- **Trade-offs:** rating bands cost a little accuracy when every rating moves alike (kappa kept at 5); never-traded intervals are conservative, accepted.
- **10x scale:** time grows as n^0.57 cold and n^0.86 warm. Bottlenecks: per-day refits and Python-level cash-flow construction. Remedy: incremental surface updates, cached flow matrices, issuers partitioned across workers.

## 8. AI Assistance Audit Log (Mandatory)

- **Tools:** Claude Code with Claude Opus 5.5 implemented the code; Claude (Opus 5.5) in a separate chat planned steps, wrote specifications and reviewed reports; QuantLib was the independent numerical reference.
- **Incidents:**
  - Overflow cap: the yield solver read an overflowed price as "above target" and silently returned -8.257502 instead of -8.277387. Found in code review; fixed with log-sum-exp comparisons.
  - Weekend lookahead: Saturday valuations used Monday trades. A test caught it; calendar ordinals now decide inclusion, business days only ages.
  - Pooled fallback: the planning specification let groups under 50 scores borrow the pooled quantile; stale bonds covered 0.82 until the per-group report exposed it. A per-group ladder lifted them to 0.932.
