# Methodology

This document states every formula the valuation engine implements, with the
`EngineConfig` field that controls each choice. Spreads and yields are decimals; "bd" means
business days (Mon-Fri). The engine contains no market levels: every curve value, effect and
variance below is estimated from the input files.
Module layering, data flow and caching are described in [architecture.md](architecture.md).

## 1. Point-in-time rules

- A valuation as of t uses only records dated on or before t: trades with `trade_date <= t`,
  quotes with `quote_date <= t`, ratings from the latest action with `effective_date <= t`.
- Inclusion and ordering use calendar dates. Business-day counts are used only for ages, decay
  and staleness, so a weekend record can never leak into the previous Friday's valuation.
- Settlement equals the valuation (or trade) date: a documented T+0 simplification.

## 2. Risk-free curve (`curves/`, `CurveConfig`)

Each quote is converted to an effective annual yield with its own compounding frequency f:
eay = (1 + y/f)^f - 1. A quote whose eay is not a finite number (a yield so large that the
compounding overflows) carries no information and is left out of its date's fit; with fewer than
3 usable quotes the date has no curve.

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
A price so extreme that its eay is not a finite number above -1 (a yield at the bottom of its
domain, y = -f, or one whose compounding overflows) counts as a price without a valid yield.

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

The median and MAD are taken over day d's cross-section. An observation is a candidate only if
z > `outlier_z` AND |r| > `outlier_abs_floor_bp`. A market-wide move shifts every r together, so
the median moves with it and nothing is flagged.

**Why stage (b) needs corroboration.** A candidate alone cannot tell a bad print from an issuer
that repriced. Before Step 07c every candidate was rejected; because the next day's candidates are
judged against a fit that never saw the move, an issuer that repriced with no rating action was
rejected on every later day too, and valued at its old level with normal-looking intervals (found
by an independent review). With `outlier_confirm` (on by default) a candidate is rejected only if
nothing else backs it. The rules, with the config fields that set them:

**C1. Comparable residuals.** Two stage (b) residuals r1 and r2 are comparable when

    r1 r2 > 0   and   min(|r1|, |r2|) >= outlier_confirm_ratio x max(|r1|, |r2|)     (ratio 0.5)

Same direction and the same order of size: a +150 bp repricing is backed by +90 or +250 bp, not by
+40 bp of ordinary noise or by -150 bp. A ratio rather than an absolute band keeps the rule the
same for 80 bp and 300 bp moves.

**C2. Acceptance.** A candidate c of issuer k on day d (residual r_c) is accepted, valid from d,
if a comparable residual exists for

- (i) a different bond of issuer k on day d. Two bonds of one issuer moving together on one day
  is the signature of an issuer event; a fat finger hits one print.
- (ii) any bond of issuer k on an earlier day within `outlier_confirm_days` (5) business days.
  A repricing persists, so the next prints of the issuer confirm it; an isolated error does not
  repeat.
- (iii) any bond of issuer k on the issuer's previous day with evaluated observations, however
  long ago. Without it an issuer that trades less often than every 5 business days could never
  confirm a repricing: each print would expire before the next arrived.

The backing observation may itself be a candidate or an accepted observation.

**C3. Pending and confirmation.** A candidate without backing is pending. On a later day d a
pending candidate p of issuer k is confirmed, valid from d, when a day-d observation of issuer k
has a comparable residual and d is within `outlier_confirm_days` of p or is the issuer's first
day with evaluated observations after p. It is rejected for good once the window has passed and
the issuer has traded after p without confirming it.

**C4. Residuals across days.** Each residual is measured against the fit before its own day.
Before two residuals of different days are compared, the issuer's repricing jumps confirmed
between them are removed:

    r_j' = r_j - sum of J (issuer k, confirmed on days in [day_j, d))

A deviation that a confirmed repricing already explains then corroborates nothing later; without
this, an error the day after a repricing was "backed" by the repricing's own prints.

**C5. Jump estimate.** Every issuer with observations accepted or confirmed on day c gets one
repricing (k, break, c, J):

    J     = median of r' over the observations made valid on c and their same-day backers
    break = earliest day among those observations and all their backers

Only residuals measured against fits that do not contain the move enter J (backers from earlier
days that were already valid are left out), and the median ignores one stray value in the group.

**C6. Where the jump enters.** In every fit dated c or later:

    issuer residual of an observation of issuer k dated before the break:  r_i + J
    u_k = (sum_i w_i (r_i + shift_i) + kappa J_k) / (W_k + kappa)

where shift_i is the sum of the issuer's jumps whose break is after observation i, and J_k the
sum of all its jumps confirmed on or before the fit's day. The first line moves the issuer's
history to its new level. The second line also moves the prior mean of u_k from 0 to J_k: with
the old prior the jump would be shrunk by W_k / (W_k + kappa), which for an issuer with little
weight in the window left most of the move unexplained, and its later prints then triggered
further, oscillating repricings. The surface is fitted on the observations as they are: shifting
them there as well let a heavily traded issuer move its own rating-sector bucket and count the
jump twice (an overshoot of about 30 bp in the development case below).

**C7. No lookahead.** An observation accepted or confirmed on day c is valid for every fit dated
c or later and for no fit dated before c (`o_clean_from`); repricings apply from their confirming
day on. Fits recomputed later for earlier dates (hold-out folds, trade-free days) see exactly
what a fit computed in date order saw, and the bond's previous observation in a hold-out is the
last one valid before the hold-out day.

**C8. Hold-out folds.** A fold's fit at day d also leaves out every observation confirmed on d
only by the fold's own observations, and every repricing confirmed on d (its jump may be
estimated from the fold's observations), so a held-out print never enters its own prediction.

**Flags.** `OUTLIER_PENDING` on every bond of an issuer with a candidate that can still be
confirmed; `REPRICING_ABSORBED` when a repricing of the issuer was confirmed in the last
`outlier_confirm_days`. Rejected and pending candidates are listed in the diagnostics
(`outliers_stage_b`), confirmed ones in `outliers_confirmed`.

**How the rules were developed, and the evidence.** Rules C4 to C6 and rule (iii) were added
while iterating on two cases: the review's reproduction (calm, seed 11, +150 bp on the most traded
issuer) and the issuer_repricing scenario on its default seed 20261206. Those runs are development
data, not evidence. The evidence is the generalization study's issuer_repricing variant on seeds
31001 to 31003, which the rules never saw and which was run once after the rules were fixed
(docs/generalization.md, section "Issuer repricing on unseen seeds"). No rule or setting was
changed after it.

**Limits** (numbers in docs/generalization.md and docs/validation.md):

- Two errors in the same direction and of comparable size on one issuer within the window, or on
  consecutive trading days of the issuer, confirm each other. In dirty_data (10 times the error
  rate) two such pairs on single bonds were accepted as repricings; hold-out MAE there rose by
  0.20 bp a day against the Step 07b code (Diebold-Mariano p 0.04).
- A move smaller than `outlier_abs_floor_bp` (75 bp) is never a candidate. It enters the fit at
  once but is absorbed only at the model's normal speed: the issuer effect has a 60-day
  half-life and a single print's bond residual is shrunk toward the model as possible noise, so
  the issuer stays off for weeks.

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

### 6.1 Daily market level index (`models/level.py`, `level_index.enabled`, on by default)

**Why.** The surface weights its 60-day window with a 20-day half-life, so without a level term a
market-wide spread jump on one day reaches the surface over several days. Measured in Step 5: on
the day of a 3x credit jump the hold-out MAE was 231 bp and the intervals missed for 4 days.

**Index.** For observation day d, after the outlier filter, with P_j = S_prev(x_j) + u_prev(k_j)
the previous observation day's final surface plus issuer effect for bond j:

    r_j   = (s_j - P_j) / P_j                 relative residual, for P_j >= floor (10 bp)
    m_d   = symmetric weighted median of r_j  (notional weights; midpoint of lower and upper)
    n_eff = (sum w)^2 / sum w^2
    g_d   = m_d n_eff / (n_eff + kappa)       kappa = 5
    I_d   = I_(d-1) (1 + g_d),  I = 1 on the first observation day

**Use.** Before the surface is fitted at t, every window observation is rolled to t's level:
s_adj = s_obs I_t / I_(day of obs); observations dated t are used as they are. Issuer effects and
bond residuals are still computed against the level-consistent surface of their own day. The
matrix baseline uses unadjusted spreads (it stays a baseline).

**Why proportional.** The common credit factor moves wider-spread ratings by more basis points
(in the simulator its loading grows with the rating notch), so a relative move describes one
common shock across ratings better than an additive one.

**No lookahead.** I_t uses observations dated on or before t. In `holdout(t)` each fold
recomputes day t's return without its own bonds, so a held-out bond never informs its own level
(a test checks that changing a bond's day-t print leaves every prediction in its fold unchanged).

**Guards** (they do not bind in a normally populated market):

- Observations whose previous fitted spread P_j is below the floor are left out, because a
  relative move against a non-positive fitted spread is undefined (this happens in thin buckets).
- A day with fewer than 5 usable observations carries the index forward, as the stress factor
  does. In a 15-issuer test market with 1 to 4 prints a day, the index drifted to 0.16 without
  this rule; with it, the index stays within [0.93, 1.0].
- g_d is not capped above (a 3x credit jump moves spreads by about +300%); it is only raised to
  -0.9 so that I stays positive.

**Measured** (docs/validation.md): baseline hold-out MAE 8.65 -> 6.77 bp; credit_stress 16.89 ->
7.79 bp and its mean live 90% yield width 209 -> 48 bp; calm 6.91 -> 6.34 bp. On a 3x jump day
the shrinkage n_eff / (n_eff + kappa), about 0.8, leaves part of the move for the next day:
day-0 MAE 74 bp (231 bp without the index), days +1 to +5 about 25 bp.

**Known limitations** (measured, accepted):

- **Partial same-day absorption of very large jumps.** kappa = 5 shrinks the day's return by
  about n_eff / (n_eff + 5), about 0.8 with 26 prints a day. The rest of a very large move
  reaches the surface the next day: on the 3x credit jump day hold-out coverage is 0 and MAE
  74 bp (231 bp without the index), and coverage on days +1 to +5 is 0.96.
- **Within a band the move is still proportional.** Ratings inside one band share one relative
  move (see the band indices below). After the baseline credit jump an 11-year BBB bond (report
  fan chart 1) was valued 1.6 price points below fair on average over the next 60 days, against
  4.7 points with one index for every rating.

**Rating-band indices** (`level_index.band_edges`, default AAA to AA-, A+ to A-, BBB+ and
below). The common credit factor does not move every rating by the same relative amount: in the
simulator the baseline jump adds 60 bp to a 5-year AAA spread of about 71 bp (+85%) and 180 bp
to a 5-year BBB spread of about 288 bp (+62%). One index rolled pre-jump BBB observations up too
far. Each band b now has its own index; its daily return is the band's raw median shrunk toward
the global return:

    g_b = g_d + (m_b - g_d) n_b / (n_b + kappa_band),   kappa_band = kappa = 5
    I_b,d = I_b,(d-1) (1 + g_b)

A band with fewer than 5 usable prints follows the global return. Every observation is rolled
with its own band's index, s_adj = s_obs I_b,t / I_b,(day of obs), where b is its band on its own
day. The guards, the no-lookahead rule and the fold exclusion apply per band. On a synthetic
market where AAA spreads jump +80%, A +70% and BBB +60%, the band returns on the day are 0.79,
0.68 and 0.62; one global index gave 0.64 to every rating.

**Trade-off of the band indices (accepted, kappa_band = 5 kept).** Each band index is estimated
from about a third of the day's prints, so it is noisier than the global index, and kappa_band =
5 shrinks it toward the global return only partly. Measured against the single global index on
the same markets (paired day-block bootstrap and Diebold-Mariano on daily MAE, seed 20261206):

| scenario | hold-out MAE change | fair MAE change |
| --- | --- | --- |
| baseline (common credit jump) | -0.04 bp, p 0.78 | -0.98 bp, p < 0.001 |
| calm | +0.12 bp, p < 0.001 | +0.10 bp, p 0.003 |
| liquidity_drought | +0.39 bp, p < 0.001 | +0.51 bp, p < 0.001 |
| downgrade_wave | +0.16 bp, p < 0.001 | +0.04 bp, p 0.35 |

The bands pay about 2% to 5% of MAE in markets where every rating moves alike, and remove most
of the low-rating error after a common jump (fair MAE for BBB+ and below in baseline: 32.6 to
20.5 bp). kappa_band was not changed after seeing these numbers.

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
4. The bond residual is taken from the bond's previous observation valid before t, decayed with
   the rho of the final fit of the last observation day before t (never a fit cached for a
   trade-free date, so the result does not depend on which dates were valued earlier).

The result is predicted vs observed spread per bond, with the components, variances, staleness
(bd since the previous observation) and flags.

## 12. Caching

Daily fits are memoized in a FitHistory keyed by calendar day. A fit for day d reads only
observations dated on or before d and valid as of d, so it is computed once and reused by every
later valuation, hold-out and backtest, and the same inputs give the same outputs in any call
order (a test interleaves value and holdout calls). Estimators are cached per (MarketData object,
EngineConfig).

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

**Interval.** s_hat +/- q sigma_hat, or s_hat +/- q~ sigma_hat m_t with the volatility filter
(section 13.5).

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

**Fallback ladder.** The guarantee needs only a finite quantile from scores exchangeable with the
bond's own; `calib_min_group` (50) is a variance heuristic. Per group and level the quantile comes
from the first rung that gives a finite quantile:

1. the group's own scores in the standard window (60 business days), if it has at least
   `calib_min_group` scores;
2. the group's own scores in the extended window (`calib_window_max`, 250 business days), with any
   number of scores;
3. for the two illiquid groups (>60 and never traded) only: their merged scores, in the standard
   window if that has at least `calib_min_group`, else in the extended window;
4. the pooled scores of the standard window (flag `GROUP_POOLED`);
5. none: NaN bounds (flag `INSUFFICIENT_CALIBRATION`).

The ladder is per group: a thin group uses the merged illiquid set when its own rungs fail, even
if the other illiquid group has enough scores of its own. Every window ends strictly before t.
`calib_source` in the output records the rung used at 90% (`<group>`, `<group>:extended`,
`illiquid`, `illiquid:extended`, `pooled`, `none`). The volatility filter, ACI and nesting are
unchanged on top.

**Why.** Before the ladder, the >60 and never-traded groups had fewer than 50 scores in the
standard window and borrowed the pooled quantile, which is dominated by recently traded bonds
with smaller scores. Their 90% coverage was 0.83 and 0.84 in baseline. With the ladder it is 0.93
and 0.92 (docs/validation.md).

**Known limitation: the start of the data.** In the first weeks of a dataset every bond counts as
never traded until its first print, and the fits are built on little history. Those scores are
larger than later never-traded scores (calm, seed 20261206: 90% score quantile 2.56 on days 30
to 69, 1.4 to 1.8 later). The 250-day window keeps them for a long time, so the never-traded
intervals are conservative (calm: 90% coverage 0.95 to 0.97 on 3 of 5 seeds). This is accepted
as a known limitation: the error is on the safe side (too wide, never too narrow), and censoring
the warm-up period for the never-traded group is listed as future work (section 16).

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

### 13.5 Volatility filter (`vol_filter`, on by default)

**Why.** sigma_hat has no market-wide volatility term. In a stress period every hold-out score is
larger by a common factor, so scores from a stress period are not exchangeable with scores from a
calm period. Without a filter, a stress episode inside the 60-day window inflates the quantile
for the following calm weeks (measured in Step 4: 98% coverage at the 90% level), and a stress
episode that starts after a calm window gives intervals that are too narrow until the window
refills.

**Daily stress factor.** Model the hold-out scores of observation day d as z_j = m_d |eps_j| with
eps_j exchangeable across days. If eps_j were standard normal, z_j^2 / m_d^2 would be chi-square
with one degree of freedom (median 0.45494), so

    v_d = median_j(z_j^2) / 0.45494                    (robust daily variance estimate)
    m_next^2 = lambda m^2 + (1 - lambda) v_d,  lambda = 0.94

The EWMA runs over observation days in date order. lambda is the RiskMetrics daily value, not
tuned. Only ratios of m over time matter: the conformal quantile absorbs the level, so the normal
assumption only sets the scale.

- A day with fewer than `vol_min_scores` (5) finite scores, or with v_d not positive, carries m
  forward.
- Start: during the first `calib_window_days` business days after the first observation day, m^2
  is the running mean of v over the days processed so far. At the end of that window it equals the
  mean of v over the first calibration window, and the EWMA continues from there. Before any
  usable day m = 1.
- m_t at valuation date t uses only hold-outs from days strictly before t.

**Devolatilised conformal.** Calibration scores are divided by their own day's factor,
z~_j = z_j / m_(day j), each m computed only from days before that day. The conformal quantile q~
of the devolatilised scores gives the interval

    s_hat +/- q~ sigma_hat m_t

Mondrian groups, the finite-sample rule, ACI (on devolatilised scores) and nesting are unchanged
and sit on top. The quote check divides the quote's score by m_t as well.

**Analogy: filtered historical simulation (Barone-Adesi et al. 1999; Hull and White 1998).** FHS
Value-at-Risk divides past returns by the conditional volatility of their own day, takes the
empirical quantile of these standardized returns, and rescales it by today's volatility forecast.
Here the scores play the role of returns, the conformal quantile replaces the empirical quantile,
and m_t replaces the GARCH or EWMA volatility. The exchangeability assumption moves from the raw
scores to the devolatilised scores, which is weaker when volatility clusters.

**Measured behaviour.**

- Synthetic stream whose scale doubles at day 100 (30 scores per day, pooled over 20 streams),
  coverage at 90% on days 15-29 after the shift: filtered 0.917, unfiltered 0.807.
- After a doubling, m reaches m^2 = 1 + 3(1 - 0.94^k) after k days (m = 1.68 after 15 days), so
  recovery is gradual. Then the first post-shift days stay in the window with devolatilised
  scores that are too large, and the filtered version over-covers by about 1.5 to 4 points until
  they leave the 60-day window.
- On a stationary stream filtered and unfiltered coverage agree within 0.01.
- A one-day level jump is first a point-estimate problem, and the level index (6.1) absorbs most
  of it on the day. What remains of the jump-day error raises v_d for a few days. m then decays
  with half-life ln 0.5 / ln 0.94 = 11 observation days.
  - baseline (1x jump): m peaks at 1.55 (3.8 without the level index); 90% coverage on days +1
    to +10 is 0.73 to 0.98.
  - credit_stress (3x jump): m peaks at 3.3 (7.7 without the index) and coverage stays near 100%
    for several weeks, with a mean live 90% yield width of 48 bp (209 bp without the index).
  - Backtest numbers are in docs/validation.md.

### 13.6 Nesting, mapping and grades

**Nesting.** Separate adaptive alphas can produce a narrower interval at a higher level, so the
quantiles are made non-decreasing across levels (cumulative maximum). This only widens intervals,
so every coverage bound above still holds.

**Mapping.** Spread -> eay -> yield is strictly increasing and yield -> clean price is strictly
decreasing. The yield interval is [y(s_lo), y(s_hi)] and the price interval is [P(y_hi), P(y_lo)]. A
spread is inside its interval exactly when its yield is, and exactly when its price is, so
coverage transfers without loss.

A spread bound with curve eay + bound <= -1 has no yield: its yield and price bounds are NaN and
the bond is flagged `INTERVAL_BOUND_INVALID`.

**Grade.** From the half-width of the `grade_level` (90%) yield interval: A, B, C up to
`grade_thresholds_bp` (10, 25, 50 bp); D above, or when no finite interval exists.

### 13.7 Quote check

`engine.check_quote(isin, clean_price, asof)` computes the quote's spread and its score against
the bond's valuation. It then gives the conformal p-value

    p = (1 + #{calibration scores >= score}) / (n + 1)

in the bond's calibration set (group, or pooled). Under exchangeability P(p <= a) <= a, so a
genuine trade is flagged "suspicious" (p <= `check_alpha`) with probability at most `check_alpha`.
A quote at the model price has score 0 and p = 1. With fewer than 1 / check_alpha - 1
calibration scores (19 at 0.05) no quote can reach p <= check_alpha, so the verdict is
"unavailable" rather than "consistent".

### 13.8 What is and is not guaranteed

**Guaranteed:**

- Finite-sample marginal coverage of the next observed trade spread, under exchangeability of
  scores in the calibration window (per staleness group with Mondrian).
- The ACI long-run miss-rate bound, without distributional assumptions.
- Exact transfer of coverage from spread to yield to price.
- Never a finite bound without enough calibration data.

**Not guaranteed:**

- Coverage of the fair-value spread, which is unobservable.
- Coverage for a particular bond or day.
- Coverage when the regime changes inside the calibration window. Measured in Step 4 without the
  volatility filter: a credit stress 10 days before a calm evaluation window inflated the
  quantiles and gave 98% coverage at the 90% level. The filter (13.5) restores exchangeability
  when the change is a change of scale; over the full walk-forward horizon the 90% coverage is
  at nominal (docs/validation.md). Around a one-day level jump the jump day itself is missed, and
  after a very large jump the intervals over-cover for several weeks.
- Independence of misses across bonds and days: misses cluster (Christoffersen's test rejects),
  because bonds share the surface and issuer effects and stress days affect everyone at once.
- Calibration of the baselines beyond what their own scores support.

## 14. Backtest and statistical validation (`backtest/`, `BacktestConfig`)

**Walk-forward.** For each method and each business day t from day 70 (warm-up) to the end of the
horizon: `value(t)` for every live bond and `holdout(t)` for the bonds that traded on t. Days run
in date order, so ACI and the stress factor evolve exactly as in production. The engine never
reads the truth folder; the backtest joins the true fair spreads to the engine output afterwards.
The engine runs with levels 0.05, 0.10, ..., 0.95 and 0.99 (a superset of the report levels) so
that one run also gives the calibration curve.

**Targets.** Hold-out metrics compare with the observed trade spread, the target the intervals
are calibrated for. Fair metrics compare every live bond-day with the simulator's fair spread;
they are reported, not guaranteed.

**Metrics** (overall, per staleness group and per rating bucket AAA, AA, A, BBB, BB and below,
unrated): MAE, median absolute error and RMSE in bp; coverage per level with Wilson 95% intervals
and n (rows without a finite interval are counted separately); mean and median width in bp of
spread and yield and in price points; Winkler interval score
W = (u - l) + (2/alpha)(l - y)1[y < l] + (2/alpha)(y - u)1[y > u].

**Tests** (formulas in `backtest/stats.py`):

- Kupiec POF likelihood ratio per level on the pooled hold-out misses, chi-square(1).
- Christoffersen independence on the time-ordered miss sequence (date, then isin), chi-square(1),
  and conditional coverage LR_pof + LR_ind, chi-square(2). Both treat hold-outs as one sequence;
  same-day misses of different bonds are correlated, so rejections of independence are expected.
- Diebold-Mariano on the daily mean absolute error differential (hier minus baseline, same
  observations), Newey-West variance with floor(4 (T/100)^(2/9)) lags, two-sided normal p-value.
- Circular moving-block bootstrap over days (block length ceil(T^(1/3)), 2,000 draws, seeded) for
  the pooled MAE difference, 95% percentile interval.
- **Day-clustered coverage uncertainty** for every coverage figure. Next to the Wilson interval,
  which assumes independent observations, each figure gets two day-clustered measures:
  - a day-block bootstrap 95% interval of the pooled coverage (the same draws for every group
    and level of a method);
  - a day-level Kupiec-style test: d_t = hits_t - c n_t per day, tested for mean 0 with a
    Newey-West variance over days. Days are the clusters (Driscoll-Kraay), so same-day correlated
    misses widen the variance instead of counting as independent evidence.

**Scenarios** (simulator presets; every stress preset is calm plus exactly one effect, with the
same random streams, so each isolates one stress):

- baseline: the default events (rate shock on day 130, credit stress on day 190, rating actions);
- calm: no rate shock, no credit stress, no rating actions;
- rate_shock: calm plus one +150 bp curve shock;
- credit_stress: calm plus one credit factor jump 3x the baseline jump;
- liquidity_drought: calm plus trading intensity x0.2;
- dirty_data: calm plus 10x fat-finger and duplicate rates;
- downgrade_wave: calm plus 5x the downgrade intensity;
- issuer_repricing: calm plus six persistent issuer-specific spread moves with no rating action
  (+150, -100, +250, +80, -60, +120 bp on business days 60 to 210), one issuer each.

**Robustness.** baseline and calm on 5 fixed seeds; mean and standard deviation of the headline
metrics.

**Ablations** (config switches, baseline, hier only): `level_index.enabled = False`;
`issuer.enabled = False` (every issuer
effect and its variance set to 0, the residual absorbs the issuer component);
`residual.enabled = False` (no bond residual in the point estimate, its variance taken as the
unconditional sigma2_e); `uncertainty.vol_filter`, `uncertainty.mondrian`, `uncertainty.aci` off.

**Width summaries.** Every width figure is labelled mean or median and comes from one function
(`metrics.width_stats`). Hold-out widths are over traded bonds on their trade days; live widths
are over every live bond-day, including stale and never-traded bonds, so live widths are larger.

**Parallelism and determinism.** Scenarios, seeds and ablations are independent tasks; `--jobs N`
runs them in N spawned processes and assembles results in task order. Every random draw comes from
an explicit seed, so `jobs = 1` and `jobs = 4` give byte-identical metrics.json and CSV files (a
test checks this). Wall times go to timings.json only.

**Event series.** Per method and day: hold-out count, hits and coverage per level, the rolling
coverage over the last 10 evaluation days (pooled hits over pooled count) and the stress factor;
windows from 10 days before to 40 days after each rate shock and credit stress. Rating actions are
summarized by business days since the issuer's most recent action (0-5, 6-20, 21-60, none).

## 15. Benchmarks (`bench/`)

`ivengine bench` measures bondmath batch throughput (clean price, analytic risk, yield solving)
at 1k, 10k and 100k bonds against a scalar Python loop, and engine latency on simulated markets of
about 425, 2,000 and 10,000 bonds (120-business-day horizon). Cold is the first `value()` on a
freshly loaded MarketData (every past fit and hold-out); warm repeats the same date; incremental
is the daily cycle `value(t)` then `holdout(t)` after a cold start. p50, p95 and p99 are over
repeated runs. The scaling exponent b is the least-squares slope of log time on log live bonds.
The environment (CPU, cores, RAM, OS, Python, NumPy, BLAS) is recorded with every run.

## 16. Future work

- Scale issuer effects and the last bond residual with the level index (a fully proportional
  model); today they stay additive at their own day's level.
- Censor the start of the data for the never-traded calibration group (13.3), so that the
  warm-up period, when every bond looks never traded, does not widen never-traded intervals.
