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

## 8. Bond residual dynamics (`models/residual.py`, `ResidualConfig`)

For each observation: e_obs = spread - S_(day)(x) - u_k(day). The model treats e_obs as an AR(1)
signal observed with trade noise, e_obs = e + eta:

- e is stationary AR(1) in business days, Var(e) = sigma2_e, autocovariance sigma2_e rho^lag;
- eta is noise with variance sigma2_eta for an observation of unit notional weight, independent
  over time.

Then c(0) = E[e_obs^2] = sigma2_e + sigma2_eta and c(lag) = sigma2_e rho^lag for lag >= 1. A
pairwise regression of e_obs(t + lag) on e_obs(t) estimates rho^lag sigma2_e / (sigma2_e +
sigma2_eta), so it is attenuated toward 0. The Step 3 estimator did exactly that.

**Autocovariance fit** (method `autocov`, the default), on data dated on or before t, in the issuer
window:

1. Consecutive same-bond pairs with lag 1 .. `pair_max_gap_days` bd are binned by lag. c_l is the
   mean of e1 e2 in bin l, and n_l is the number of pairs in it.
2. For each rho, the best sigma2_e is closed-form:
   sigma2_e(rho) = sum n_l c_l rho^l / sum n_l rho^(2l).
3. rho minimizes sum n_l (c_l - sigma2_e(rho) rho^l)^2 over [`rho_min`, `rho_max`]. Lag 0 is not
   used in the fit.
4. c(0) = mean(e_obs^2) over the window, and sigma2_eta = max(c(0) - sigma2_e, (`noise_floor_bp`)^2).
5. With fewer than `min_pairs` pairs: rho = `rho_default` and c(0) is split by `eta_share_default`
   (flag `RHO_DEFAULT`).

**Prediction** at t for a bond last observed lag bd earlier, with notional weight
n_eff = clip(sqrt(notional / median notional), 0.25, 4):

    s      = sigma2_e / (sigma2_e + sigma2_eta / n_eff)       (signal-to-noise shrinkage)
    e(t)   = rho^lag s e_last
    var_residual = sigma2_e (1 - s rho^(2 lag))               (sigma2_e if never traded)

var_residual is the posterior variance of the signal. It is non-decreasing in lag and reaches
sigma2_e, the never-traded ceiling. Method `naive` keeps the Step 3 estimator (pairwise least
squares for rho, s = 1, sigma2_e the weighted mean of e^2, noise the median print dispersion) for
comparison.

A bond with no observation has e = 0 (flag `NEVER_TRADED`). A bond is flagged `STALE` when its last
observation is more than `stale_days` bd old.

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

## 13. Uncertainty (`uncertainty/`, `UncertaintyConfig`)

### 13.1 Target and scale

The interval targets the spread at which the bond would next trade, which is observable. The
fair-value spread is not directly observable, so its coverage is reported in the backtest but not
guaranteed. The scale for each bond is the predictive standard deviation of that target:

    sigma_hat^2 = var_surface + var_issuer + var_residual(lag) + sigma2_eta

sigma2_eta is included because a trade is a noisy observation of the fair spread. Only
var_residual depends on staleness, so sigma_hat is non-decreasing in staleness and is largest for
never-traded bonds. For the baselines the same sigma_hat is used as the score scale.

### 13.2 Split conformal calibration

**Scores.** For every observation day d before t, `engine.holdout` predicts each observed bond
without its own day-d observation. Score = |s_obs - s_hat| / sigma_hat.

**Calibration set at t.** The scores of the observation days in the `calib_window_days` business
days strictly before t.

**Quantile.** With n scores, the level 1 - alpha quantile q is the k-th smallest score,
k = ceil((n + 1)(1 - alpha)). If k > n then q = +inf: the bounds are NaN and the bond is flagged
`INSUFFICIENT_CALIBRATION`; a finite bound is never invented.

**Interval.** s_hat +/- q sigma_hat.

**Theorem (split conformal; Vovk et al. 2005, Lei et al. 2018).** If the calibration scores and the
score of the new observation are exchangeable, then

    1 - alpha <= P(s_new in [s_hat - q sigma_hat, s_hat + q sigma_hat]) <= 1 - alpha + 1/(n + 1)

The upper bound needs continuous scores (no ties). The guarantee is marginal: it averages over
the calibration draw and over bonds. It is not a guarantee for any single bond or day.

**Assumptions.** Exchangeability of scores across the calibration window and the valuation day.
This holds approximately when the market regime is stable over the window. It is violated by
regime changes (a rate shock, a credit-stress episode), by time dependence between nearby days,
and by holding out bonds whose residuals are correlated with others through issuer effects.

### 13.3 Mondrian groups

Scores are calibrated separately per staleness group, by business days since the previous
observation: <=5, 6-20, 21-60, >60, and never traded. For each group the theorem holds
conditionally on the group (group-conditional coverage), under exchangeability within the group.

A group is used at a level when it has at least `calib_min_group` scores and a finite quantile.
Otherwise that level uses the pooled set (flag `GROUP_POOLED`). If the pooled quantile is also
infinite, the bounds are NaN (flag `INSUFFICIENT_CALIBRATION`).

### 13.4 Adaptive conformal inference

ACI follows Gibbs and Candes (2021), in batch form. It runs per group and level over observation
days in date order. After day d's hold-out scores are known:

    alpha_(d+1) = clip(alpha_d + gamma (alpha - miss_d), alpha_min, alpha_max)

- miss_d is the share of the group's day-d scores above the quantile actually applied on day d.
- Days with an infinite applied quantile do not update alpha.
- A clipped alpha is flagged `ALPHA_CLIPPED`.

**Guarantee** (Gibbs and Candes 2021, Prop. 4.1, for alpha_t in [-gamma, 1 + gamma] without
clipping). Over any T days, without any distributional assumption:

    |(1/T) sum_t miss_t - alpha| <= (max(alpha_1, 1 - alpha_1) + gamma) / (gamma T)

This is a long-run frequency guarantee. It says nothing about a given day, and with a small gamma
it adapts slowly (alpha moves by at most gamma per day).

### 13.5 Nesting, mapping and grades

**Nesting.** Separate adaptive alphas can produce a narrower interval at a higher level, so the
quantiles are made non-decreasing across levels (cumulative maximum). This only widens intervals,
so every coverage bound above still holds.

**Mapping.** Spread -> eay -> yield is strictly increasing and yield -> clean price is strictly
decreasing. The yield interval is [y(s_lo), y(s_hi)] and the price interval is [P(y_hi), P(y_lo)]. A
spread is inside its interval exactly when its yield is, and exactly when its price is, so
coverage transfers without loss.

**Grade.** From the half-width of the `grade_level` (90%) yield interval: A, B, C up to
`grade_thresholds_bp` (10, 25, 50 bp); D above, or when no finite interval exists.

### 13.6 Quote check

`engine.check_quote(isin, clean_price, asof)` computes the quote's spread and its score against
the bond's valuation. It then gives the conformal p-value

    p = (1 + #{calibration scores >= score}) / (n + 1)

in the bond's calibration set (group, or pooled). Under exchangeability P(p <= a) <= a, so a
genuine trade is flagged "suspicious" (p <= `check_alpha`) with probability at most `check_alpha`.
A quote at the model price has score 0 and p = 1.

### 13.7 What is and is not guaranteed

**Guaranteed:**

- Finite-sample marginal coverage of the next observed trade spread, under exchangeability of
  scores in the calibration window (per staleness group with Mondrian).
- The ACI long-run miss-rate bound, without distributional assumptions.
- Exact transfer of coverage from spread to yield to price.
- Never a finite bound without enough calibration data.

**Not guaranteed:**

- Coverage of the fair-value spread, which is unobservable.
- Coverage for a particular bond or day.
- Coverage when the regime changes inside the calibration window. Measured in Step 4: a credit
  stress 10 days before a calm evaluation window inflated the quantiles and gave 98% coverage at
  the 90% level, while calm periods without events were at nominal.
- Calibration of the baselines beyond what their own scores support.
