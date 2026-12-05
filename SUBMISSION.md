**Submission Header:** Problem 2: Illiquid Asset Valuation & Uncertainty Calibration

**Candidate Name:** Aakrisht Yadav

**Institution & Roll Identifier:** Vellore Institute of Technology, Chennai | 23BDS1149

**GitHub Repository Link:** https://github.com/aakrisht-26/yubi-challenge-aakrisht

**Target Commit Hash:** 95e65e2

## 1. Problem Definition

- **Understanding of the problem:** most Indian corporate bonds rarely trade, yet must be marked daily with a fair value and a range that holds the next traded spread with stated probability. Fair value is never observed, only sparse noisy prints, so calibration targets those.

## 2. Solution Approach with usecase

- **Use:** `value --asof` gives yield, spread, price, risk, 50 to 99% ranges, grade and flags per bond; `check-quote` gives a conformal p-value for a dealer quote; the lower 90% price bound sizes a collateral haircut.
- **Trade-offs:** next-trade spread as target (observable, so coverage is testable); conformal over parametric intervals (finite-sample coverage); hierarchical model over a black box (inspectable); seeded simulator with ground truth (real OTC prints are unavailable).

## 3. User Interface Design wherever applicable

- CLI: `validate`, `value`, `check-quote`, `explain`, `demo`, `backtest`, `bench`; `--set` overrides settings.
- REST: `ivengine serve`: `/value`, `/explain`, `/check-quote`, `/metrics`, OpenAPI at `/docs`.
- `report.html` (offline): valuations, fan charts, calibration, coverage by staleness, event windows, quote check; plus CSV and JSON.
- Hosted report https://aakrisht-26.github.io/yubi-challenge-aakrisht/ and image `ghcr.io/aakrisht-26/yubi-ive`.

## 4. System Architecture & Technical Approach

- **Formulation:** yield = risk-free curve + spread (effective annual); spread = surface (rating, sector, seniority, tenor, rolled by rating-band level indices) + shrunk issuer effect + decayed bond residual. Interval ŝ ± q·σ̂·m, q the ⌈(n+1)(1-α)⌉-th of n scores of the bond's staleness group: split conformal gives 1-α ≤ P(cover) ≤ 1-α+1/(n+1) under exchangeability. A stress factor m and adaptive conformal inference handle drift (long-run guarantee, Gibbs and Candes 2021, not per day).
- **Algorithms:** padded cash-flow arrays price 1,481,264 bonds/s; profiled Nelson-Siegel searches only lambda; ridge plus PAV keeps spreads monotone in rating; outliers are rejected unless the issuer's other prints corroborate them; daily fits are memoized.

## 5. Invariants, Concurrency & Edge Conditions

- **Invariants:** QuantLib parity on 3,400 bonds; price decreasing in yield; no lookahead; same output in any call order; nested intervals; exact transfer to price; NaN plus flag, never a fake bound.
- **Concurrency:** isolated processes; byte-identical output for any `--jobs`; atomic writes.
- **Edge cases:** fat fingers, unannounced issuer repricings, duplicates, no trades, weekends, defaults, single-bond markets, shocks, liquidity drought.

## 6. Empirical Benchmarks & Performance Metrics

- **Results** on a seeded synthetic market whose ground truth the engine never reads (hold-outs, days 70 to 259). Coverage at 50 / 90 / 99%: baseline 0.505 / 0.904 / 0.991 (90% day-bootstrap [0.892, 0.914]), calm 0.504 / 0.905 / 0.991; >60-day bonds 0.940, never-traded 0.915. MAE hier vs last_spread: baseline 6.73 vs 10.54 bp, calm 6.46 vs 7.91 bp; hier wins all 8 scenarios (DM p ≤ 3e-04).
- **Generalization:** 13 unseen variants, 3 new seeds each: 90% coverage 0.889 to 0.906 per variant, 0.876 to 0.909 per seed; hier best except issuer_repricing (MAE 9.35 vs last_spread 8.75 bp).
- **Latency** at 9259 bonds: cold `value()` 20.33 s, warm p50 / p99 209.5 / 453.7 ms, `holdout()` 229.6 ms per day; laptop, 12th Gen Intel(R) Core(TM) i7-12650H, Python 3.12.13.

## 7. Trade-Off Analysis & Scalability Limits

- **Trade-offs:** rating bands cost a little accuracy when every rating moves alike; never-traded intervals are conservative; a repricing waits for the issuer's own prints, and moves of 100 bp or less stay 41.7 bp off (median) after 40 days.
- **10x scale:** time grows as n^0.67 cold and n^0.98 warm. Cash-flow construction runs at 7,149 bonds/s against 1,481,264 bonds/s pricing; hold-out history is 69% of a cold start (14.02 of 20.33 s). Remedy: cached vectorized schedules, persisted daily state, parallel fold refits.

## 8. AI Assistance Audit Log (Mandatory)

- **Tools:** Claude Code with Claude Opus 5.5 implemented the code; Claude (Opus 5.5) in a separate chat planned steps, wrote specifications and reviewed reports; QuantLib was the independent numerical reference.
- **Incidents:**
  - Sticky outlier rejection, found by independent review: an issuer repriced +150 bp without a rating action stayed valued at its old level indefinitely, with normal-looking intervals. The review reproduced it on a simulated market; each day was compared with a fit that never absorbed the move, so every later print was rejected. Fix: prints corroborated by the issuer's other prints enter the fit, flagged.
  - Weekend lookahead: Saturday valuations used Monday trades. A test caught it; calendar ordinals now decide inclusion.
  - Pooled fallback: the specification let groups under 50 scores borrow the pooled quantile; stale bonds covered 0.82 until a per-group report exposed it. A per-group ladder lifted them to 0.932.
