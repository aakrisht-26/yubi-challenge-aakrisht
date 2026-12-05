**Submission Header:** Problem 2: Illiquid Asset Valuation & Uncertainty Calibration

**Candidate Name:** Aakrisht Yadav

**Institution & Roll Identifier:** Vellore Institute of Technology, Chennai | 23BDS1149

**GitHub Repository Link:** https://github.com/aakrisht-26/yubi-challenge-aakrisht

**Target Commit Hash:** TO_BE_SET_AT_FREEZE

## 1. Problem Definition

- **Understanding of the problem:** most Indian corporate bonds rarely trade, yet must be marked daily, each with a fair value and a range that holds its next traded spread with stated probability. Fair value is never observed, only sparse noisy prints, so calibration targets those.

## 2. Solution Approach with usecase

- **Step by step, from the user's point of view:**
  1. `value --asof` on the day's files gives yield, spread, price, risk, 50 to 99% ranges, grade and flags per bond.
  2. Before booking a dealer quote, `check-quote` gives a conformal p-value.
  3. For collateral, the lower 90% price bound gives a defensible haircut.
- **Decision trade-offs and rationale:**
  - next-trade spread as target: observable, so coverage is testable;
  - conformal over parametric intervals: finite-sample coverage without a distributional assumption;
  - hierarchical model over a black box: every component is inspectable;
  - seeded simulator with ground truth: real OTC prints are unavailable.

## 3. User Interface Design wherever applicable

- CLI: `validate`, `value`, `check-quote`, `explain`, `demo`, `backtest`, `bench`; `--set` overrides settings; exit codes 0, 2, 3, 4.
- `report.html`: one offline page: sortable valuations, fan charts, calibration, coverage and error by staleness, event windows, data quality, quote check.
- Machine-readable: `valuations.csv`, `valuations.json`, `summary.json`, `data_quality.json`.

## 4. System Architecture & Technical Approach

- **Formulation:** yield = risk-free curve + spread (effective annual); spread = surface (rating, sector, seniority, tenor, rolled by a rating-band level index) + shrunk issuer effect + decayed bond residual. Interval: ŝ ± q·σ̂·m, q the ⌈(n+1)(1-α)⌉-th of n scores from the bond's staleness group (fallbacks for thin groups). Within one group, split conformal gives 1-α ≤ P(cover) ≤ 1-α+1/(n+1) under exchangeability with continuous scores. Deployed on top for drift: a daily stress factor m and adaptive conformal inference, which guarantees long-run average coverage under arbitrary shift (Gibbs and Candes 2021), not a per-day bound. Empirical calibration: Section 6.
- **Data structures and algorithms:** padded cash-flow arrays price 1,126,061 bonds/s; profiled Nelson-Siegel avoids nonlinear search; weighted ridge plus PAV keeps spreads monotone in rating; empirical Bayes shrinks thin issuers; daily fits are memoized.

## 5. Invariants, Concurrency & Edge Conditions

- **Invariants:** QuantLib 1.44 parity on 3,400 bonds; price strictly decreasing in yield; no lookahead; determinism; idempotent ingestion; nested intervals; exact coverage transfer to price; NaN plus flag instead of a fake bound.
- **Concurrency:** backtest tasks and demo stages run in isolated processes; output is byte-identical for any `--jobs`; files are written atomically.
- **Edge and adversarial cases:** fat-finger prints, duplicates, no trades, weekend and pre-history dates, defaulted issuers, single-bond and single-rating markets, rate and credit shocks, liquidity drought.

## 6. Empirical Benchmarks & Performance Metrics

- **Results** on a seeded synthetic market; the engine never reads its ground truth (hold-outs, days 70 to 259):

| | 50% | 90% | 99% | hier MAE | last_spread MAE |
| --- | --- | --- | --- | --- | --- |
| baseline | 0.502 | 0.900 | 0.991 | 6.76 bp | 10.54 bp |
| calm | 0.500 | 0.902 | 0.991 | 6.46 bp | 7.83 bp |

  Baseline 90% day-bootstrap [0.888, 0.910]; >60-day bonds 0.932, never-traded 0.915. hier beats last_spread in all 7 scenarios (DM p ≤ 3e-04).

- **Generalization:** unchanged defaults on 12 unseen simulator variants, 3 new seeds each: 90% coverage 0.892 to 0.905, hier best everywhere; illiquid intervals over-cover with short history.
- **Latency** at 9259 bonds: cold `value()` 21.95 s, warm p50 / p99 225.9 / 453.8 ms, `holdout()` 237.7 ms per day.
- **Environment and data:** laptop on mains power, 12th Gen Intel(R) Core(TM) i7-12650H, 16 threads, Python 3.12.13. Seed 20261206; 260 business days, 120 issuers.

## 7. Trade-Off Analysis & Scalability Limits

- **Trade-offs:** rating bands cost a little accuracy when every rating moves alike; never-traded intervals are conservative.
- **10x scale:** time grows as n^0.57 cold and n^0.86 warm. Bottlenecks: Python cash-flow construction runs at 5,779 bonds/s against 1,126,061 bonds/s batch pricing; the hold-out history is 69% of a cold start (15.21 of 21.95 s, 9259 bonds). Remedy: vectorized schedule generation and per-bond flow caching across days (schedules are static), incremental daily state persisted between runs, parallel fold refits.

## 8. AI Assistance Audit Log (Mandatory)

- **Tools:** Claude Code with Claude Opus 5.5 implemented the code; Claude (Opus 5.5) in a separate chat planned steps, wrote specifications and reviewed reports; QuantLib was the independent numerical reference.
- **Incidents:**
  - Overflow cap: the yield solver read an overflowed price as "above target" and returned -8.257502 instead of -8.277387. Found in review; fixed with log-sum-exp.
  - Weekend lookahead: Saturday valuations used Monday trades. A test caught it; calendar ordinals now decide inclusion.
  - Pooled fallback: the planning specification let groups under 50 scores borrow the pooled quantile; stale bonds covered 0.82 until a per-group report exposed it. A per-group ladder lifted them to 0.932.
