# Methodology

This document states every formula the valuation engine implements, with the
`EngineConfig` field that controls each choice. Spreads and yields are decimals; "bd" means
business days (Mon-Fri). The engine contains no market levels: every curve value, effect and
variance below is estimated from the input files.

## 1. Point-in-time rules

- A valuation as of t uses only records dated on or before t: trades with `trade_date <= t`,
  quotes with `quote_date <= t`, ratings from the latest action with `effective_date <= t`.
- Inclusion and ordering use calendar dates. Business-day counts are used only for ages, decay
  and staleness, so a weekend record can never leak into the previous Friday's valuation.
- Settlement equals the valuation (or trade) date: a documented T+0 simplification.

## 2. Risk-free curve (`curves/`, `CurveConfig`)

Each quote is converted to an effective annual yield with its own compounding frequency f:
eay = (1 + y/f)^f - 1.

For each quote date the curve is Nelson-Siegel on effective annual yields:

    y(tau) = b0 + b1 L1(tau/lam) + b2 L2(tau/lam)
    L1(x) = (1 - e^-x) / x,   L2(x) = L1(x) - e^-x

For x < 1e-6 the loadings use the series L1 = 1 - x/2 + x^2/6 and L2 = x/2 - x^2/3, so the curve
is continuous at tau = 0 with y(0) = b0 + b1.

**Fit procedure:**

1. **Betas:** weighted least squares with a tiny ridge (`ridge`, relative to the trace of X'WX).
2. **Decay lam:** profiled over a log-spaced grid (`lambda_min` to `lambda_max`, `lambda_grid_size`
   points), then refined by a bounded scalar search on log(lam).
3. **Robust start:** the best of the all-quotes fit and every leave-one-out fit, scored by the
   median absolute residual over all quotes.
4. **Huber rounds:** `huber_rounds` rounds of reweighting with scale
   s = max(1.4826 median|r|, `min_scale_bp`):
   - w_i = min(1, c s / |r_i|), with c = `huber_c`;
   - w_i = 0 when |r_i| > max(`reject_z` s, `reject_floor_bp`), which marks a gross error. Genuine
     model misfit below the floor keeps its Huber weight.
5. **Svensson:** adds b3 L2(tau/lam2). It is used only with at least `svensson_min_quotes` quotes
   and when its BIC on the inlier quotes is lower:
   - BIC = m ln(SSE/m) + k ln m, with m the number of inlier quotes;
   - k = 4 for NS and 6 for NSS.

**Staleness:** on a date without quotes, the latest quote date at most `max_staleness_days` bd
earlier is used (flag `CURVE_STALE`). Beyond that there is no curve: values are NaN with flag
`NO_CURVE`.

## 3. Spread observations (`models/observations.py`)

For each trade, with settlement on the trade date:

    y      = yield from the clean price (bondmath, the bond's compounding f)
    eay    = (1 + y/f)^f - 1
    tau    = (maturity - trade date) / 365
    spread = eay - curve_eay(trade date)(tau)

A trade is dropped and counted if there is no curve, or if no valid yield produces its price.

**Outlier stage (a):** in a bond-day with 3 or more prints, a print is dropped if it is more
than `intraday_outlier_bp` from the notional-weighted median of that bond-day.

**Aggregation:** the remaining prints become one observation per bond per day:

- notional-weighted median spread and clean price;
- total notional and print count;
- dispersion, the notional-weighted variance of the print spreads.

**Attributes** carried with each observation: point-in-time rating ordinal (AAA = 1 ... D = 18),
sector, seniority, log(1 + tau) and issue size.

## 4. Outlier stage (b) (`models/estimator.py`)

For observation day d, let `prev` be the latest earlier daily fit. For each observation:

    r = spread - S_prev(x) - u_prev(k)
    z = |r - median(r)| / max(1.4826 MAD(r), outlier_min_scale_bp)

The median and MAD are taken over day d's cross-section. An observation is dropped only if
z > `outlier_z` AND |r| > `outlier_abs_floor_bp`. A market-wide move shifts every r together, so
the median moves with it and nothing is dropped. Drops are listed in the valuation diagnostics.

## 5. Observation weights (`SurfaceConfig`, `IssuerConfig`)

    w = clip(sqrt(notional / median notional in the window), notional_weight_min, notional_weight_max)
        x 0.5^(age / half_life)

Age is in bd. The surface uses `surface.half_life_days` over `surface.lookback_days`; issuer
effects use `issuer.half_life_days` over `issuer.lookback_days`.

## 6. Systematic surface S_t(x) (`models/surface.py`)

    S(x) = beta[rating] + gamma[sector] + eta[seniority] + (d0 + d1 * ord) * log(1 + tenor)

**Fit procedure:**

1. **Weighted ridge** on the window's observations. The coefficients are one effect per observed
   rating (no intercept), sector and seniority effects with penalty `group_ridge`, and d0, d1.
   Rating effects, d0 and d1 get the tiny penalty `base_ridge`.
2. **Monotone ratings:** rating effects are projected onto a non-decreasing sequence by weighted
   pool-adjacent-violators, with weights equal to the total observation weight per rating.
3. **Refit:** with ratings fixed, sector, seniority, d0 and d1 are refitted once. If d1 < 0 it is
   set to 0 and the rest refitted. Because beta is non-decreasing, d1 >= 0 and log(1 + tenor) >= 0,
   S is non-decreasing in the rating at every tenor (a property test checks this).

**Unseen ratings** are linear combinations of observed effects, flagged `RATING_EXTRAPOLATED`:

- linear interpolation in the ordinal between observed neighbours;
- beyond the observed range, extension with the slope of the last two observed ratings, which is
  non-negative after PAV;
- flat if only one rating is observed.

**Unseen sectors and seniorities:** effect 0; an unseen sector is flagged `UNSEEN_SECTOR`.

**Surface variance:** var_surface(x) = x' C x, with C = sigma2 (X'WX + P)^-1 from step 1 and
sigma2 = sum w r^2 / (sum w - p).

## 7. Issuer effects (`models/shrinkage.py`)

Residual of each observation against its own day's surface: r_i = spread_i - S_(day i)(x_i).

    u_k = sum_k(w r) / (sum_k(w) + kappa)

This is the posterior mean of u_k ~ N(0, sigma2_u) given r_i ~ N(u_k, sigma2_eps / w_i), with
kappa = sigma2_eps / sigma2_u. The weights are precisions. Method of moments across issuers:

    W_k = sum w,   rbar_k = sum w r / W_k,   n_k = observations of issuer k
    sigma2_eps = sum_k sum_i w_i (r_i - rbar_k)^2 / sum_k (n_k - 1)
    sigma2_u   = mean_k (rbar_k^2 - sigma2_eps / W_k)

kappa is clipped to [`kappa_min`, `kappa_max`]. It is `kappa_default` with fewer than
`min_issuers_for_kappa` issuers, and `kappa_max` when sigma2_u <= 0.

Issuer variance: var_issuer = sigma2_eps / (W_k + kappa), with effective count n_eff = W_k.

## 8. Bond residual and its decay

For each observation: e = spread - S_(day)(x) - u_k(day).

The decay rho minimizes sum (e2 - rho^gap e1)^2 over consecutive same-bond observation pairs:

- gap in bd, at most `pair_max_gap_days`;
- rho bounded to [`rho_min`, `rho_max`];
- with fewer than `min_pairs` pairs, `rho_default` is used (flag `RHO_DEFAULT`).

At valuation date t, for a bond whose last clean observation was at t_last:

    e(t) = e(t_last) * rho^(bd between t_last and t)

A never-traded bond has e = 0 (flag `NEVER_TRADED`). A bond is flagged `STALE` when its last
observation is more than `stale_days` bd old.

Residual variance: var_residual = sigma2_e (1 - rho^(2 gap)) for a traded bond and sigma2_e for
a never-traded one. sigma2_e is the weighted mean of e^2 over the surface window. Trade noise
var_noise is the median bond-day print dispersion in the window.

## 9. Point estimate

    spread = S_t(x) + u_k(t) + e(t)
    eay    = curve_eay(t)(tau) + spread
    y      = f ((1 + eay)^(1/f) - 1)

Clean price, dirty price, accrued interest, modified duration and DV01 come from bondmath at
settlement t. A bond with no rating as of t has NaN values (flag `NO_RATING`). With no usable
observations in the window, every bond has NaN values (flag `NO_MARKET_DATA`). Other flags:

- `DEFAULTED`: the issuer is rated D;
- `SPARSE_BUCKET`: the bond's rating has less than `sparse_bucket_weight` of effective weight in
  the window.

## 10. Baselines (same output schema)

- **matrix:** weighted median spread of the window's observations by (rating, tenor bucket), with
  bucket edges `matrix.tenor_edges` (years). An empty cell takes the nearest rating with data in
  the same bucket (ties go to the riskier rating), then the rating-only median, then the nearest
  rating's rating-only median. Any borrowed value is flagged.
- **last_spread:** today's curve plus the bond's last observed spread, with no decay.
- **last_price:** the bond's last observed clean price carried forward; its yield and spread are
  recomputed at t.

The carry-forward baselines use the matrix for never-traded bonds (flag `FALLBACK_MATRIX`).

## 11. Hold-out predictions (`engine.holdout`)

For the bonds observed on t:

1. They are split into `holdout_folds` folds in sorted-isin order.
2. For each fold, the day-t surface, issuer effects and matrix are refitted without that fold's
   day-t observations.
3. Earlier days' fits come from the FitHistory cache.
4. The bond residual is taken from the bond's previous observation, decayed with the rho of the
   latest fit before t.

The result is predicted vs observed spread per bond, with the components, variances, staleness
(bd since the previous observation) and flags.

## 12. Caching

Daily fits are memoized in a FitHistory keyed by calendar day. A fit for day d reads only
observations dated on or before d, so it is computed once and reused by every later valuation,
hold-out and backtest. Estimators are cached per (MarketData object, EngineConfig).
