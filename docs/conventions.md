# Bond math conventions

These conventions are binding for `ivengine.bondmath`. QuantLib 1.44 is the reference
implementation: `tests/parity` compares against it, with no exclusions, on 2,400 seeded random
bonds, 600 targeted EOM bonds and 400 bonds whose only coupon period is irregular.

## Units

- Rates, yields and coupons are decimals per annum (`0.0725`).
- Prices, accrued interest and DV01 are per 100 of face. Cash flow amounts are in face currency
  units on `CouponPeriod` and per 100 of face on `SettledFlows`.
- Dates are `datetime.date` values. `datetime.datetime` is rejected.

## Day counts

`DayCount.parse` accepts exactly these names, case-insensitively. Any other string, including one
with surrounding spaces, raises `ValueError` naming the value.

| Name | Year fraction from d1 to d2 |
| --- | --- |
| `ACT/365F` | actual days / 365 |
| `ACT/360` | actual days / 360 |
| `30/360` | ISDA Bond Basis (QuantLib `Thirty360.BondBasis`): D1 = 31 -> 30; if D2 = 31 and D1 (after adjustment) is 30, D2 -> 30. Days = 360 (Y2 - Y1) + 30 (M2 - M1) + (D2 - D1), divided by 360 |
| `30E/360` | Eurobond (QuantLib `Thirty360.European`): D1 = 31 -> 30 and D2 = 31 -> 30, same formula |
| `ACT/ACT-ICMA` | days(d1, d2) / (n * days(ref_start, ref_end)), evaluated inside one reference period, with n the coupons per year implied by the reference period's length (below) |

ACT/ACT-ICMA follows QuantLib 1.44 `ActualActual(ISMA, schedule)`. The number of coupons per year
n is not the bond's frequency but is implied by the reference period:
n = lround(12 / lround(12 * days(ref_start, ref_end) / 365)), where lround rounds halves away from
zero. For every reference period of 12/f months (all regular periods, short stubs and both parts
of a long first period) n = f, so yf = days / (f * reference days). It differs only for the
reference period of a bond with a single irregular period (see Schedule). A reference period
shorter than 16 days would use n = 1 and the days of the year starting at d1, as QuantLib does;
coupon periods never are that short.

An interval must lie inside
its reference period, with one exception: a long first period (see Schedule). For that period, the
part before the quasi-coupon date q is measured in the prior quasi-coupon period (p, q), the rest
in (q, c_1), and the two fractions are added, as QuantLib `ActualActual(ISMA, schedule)` does. Any
other interval outside its reference period raises `ValueError`.

## Schedule

- Dates are unadjusted: no calendar and no business-day adjustment.
- Coupon dates are generated backward from maturity. Date i is maturity minus i * 12/f months,
  computed directly from maturity, not by repeated stepping. f must be 1, 2, 4 or 12.
- EOM rule: if `eom` is true and the maturity is the last day of its month, every generated date
  is a month end. Otherwise the maturity's day of month is kept, clipped to the month length.
- Generation stops at the first date on or before the issue date. The schedule is
  `(issue_date, c_1, ..., c_n = maturity_date)`. These dates are identical to QuantLib's
  `Schedule` with `DateGeneration.Backward`.
- If the issue date is a generated date, the first period is regular. Otherwise it is irregular,
  and its reference period is built from the quasi-coupon date q = c_1 - 12/f months, with
  QuantLib's month-end rule (`Calendar.advance` with `endOfMonth`): if `eom` is true and c_1 is
  the last day of its month, q is a month end; otherwise c_1's day of month is kept, clipped.
  This rule looks at c_1 itself, not at the maturity, so with `eom` set a first coupon that is a
  month end only because of clipping still snaps q. Example: maturity 2030-03-30, first coupon
  2025-09-30, so q = 2025-03-31, not 2025-03-30.
  - If q <= issue_date, the first period is a short stub with reference period (q, c_1).
  - If q > issue_date (possible only through that snap), the first period is long. A prior
    quasi-coupon date p = q - 12/f months (same rule) is added, and the period accrues over
    (p, q) and (q, c_1). Example: maturity 2030-05-28, quarterly, issue 2025-11-29: c_1 =
    2026-02-28, q = 2025-11-30, p = 2025-08-31, yf = 1/(4 * 91) + 90/(4 * 90).
- If the bond has a single coupon period and it is irregular, QuantLib also treats it as an
  irregular last period: the reference end is the notional coupon issue + 12/f months (a month
  end if `eom` is true and the issue date is a month end), not the maturity. The reference period
  (q, issue + 12/f months) is between one and two coupon periods long, so the implied n can differ
  from f. That notional end is never before the maturity (checked over 1,065,844 issue and
  maturity combinations), so this one reference period always covers the coupon. Examples:
  - Issue 2025-04-09, maturity 2026-03-30, annual: reference (2025-03-30, 2026-04-09), 375 days,
    n = 1, yf = 355/375. (Using the maturity as reference end would give 355/365.)
  - Issue 2004-12-21, maturity 2005-01-29, quarterly: reference (2004-10-29, 2005-03-21),
    143 days, lround(12 * 143 / 365) = 5 months, n = lround(12 / 5) = 2, yf = 39 / (143 * 2).

## Bond

`FixedRateBond(coupon_rate, freq, day_count, issue_date, maturity_date, face=100.0, eom=True)` is
frozen and validated: maturity after issue, finite `coupon_rate >= 0`, finite `face > 0`, `eom`
a bool. A zero-coupon bond has `coupon_rate = 0`; `freq` still sets the yield compounding.

## Cash flows and accrued interest

- Coupon amount = face * rate * yf(accrual_start, accrual_end, ref_start, ref_end). The redemption
  (face) is paid on maturity, the last coupon date.
- Settlement must satisfy `issue_date <= settlement < maturity_date`. Flows dated on the settlement
  date are excluded.
- Accrued = face * rate * a, where a = yf(accrual_start, settlement) uses the reference period of
  the current coupon. Accrued is 0 on the issue date and on coupon dates.

## Yield convention

Compounded at the bond's frequency f, equivalent to QuantLib `BondFunctions` with `Compounded`:

    DF_k = (1 + y/f)^(-f T_k),   dirty = sum_k c_k DF_k,   clean = dirty - accrued

Valid yields satisfy y > -f.

Discounting times accumulate year fractions coupon by coupon:

- First segment, from settlement to the next coupon c_1: T_1 = yf(accrual_start, c_1) - a. This
  is the remaining part of the current coupon period ("E minus A").
- Later segments: T_k = T_(k-1) + yf(c_(k-1), c_k), each with that coupon's reference period.
- The redemption on the last coupon date adds no time.

For ACT/365F, ACT/360 and ACT/ACT-ICMA the first segment equals yf(settlement, c_1). For 30/360
and 30E/360 the two can differ by a day when a 31st is adjusted. For example, with an accrual
start of Oct 17, a settlement on May 31 and a coupon on Oct 17, T_1 is (360 - 224)/360 = 136/360,
while yf(May 31, Oct 17) is 137/360. E minus A is what QuantLib 1.44 computes and is the street
convention. It keeps the time to the next coupon consistent with the accrued interest.

Consequence: on a coupon date with y equal to the coupon rate, the price is exactly par only if
every remaining period's year fraction is exactly 1/f. That holds for ACT/ACT-ICMA, and for
30/360 and 30E/360 when the coupon day of month is 28 or less and the EOM rule is off. It does not
hold for 30/360 with month-end coupons: for example, Aug 31 to Feb 28 is 178/360 under Bond
Basis.

Effective annual yield: eay = (1 + y/f)^f - 1, inverse y = f ((1 + eay)^(1/f) - 1). Yields with
different compounding are compared only after conversion to eay.

## Risk measures (analytic, on the dirty price P, b = 1 + y/f)

| Measure | Formula |
| --- | --- |
| Macaulay duration | sum_k T_k c_k DF_k / P |
| Modified duration | Macaulay / b = -(dP/dy) / P |
| Convexity | sum_k c_k DF_k T_k (f T_k + 1) / (f b^2) / P = (d2P/dy2) / P |
| DV01 | modified duration * P * 1e-4 (per 100 face, positive for a fall in yield) |

## Yield solver

The solver works in x = log1p(y/f), so DF_k = exp(-f T_k x). It runs Newton on
h(x) = ln P(x) - ln P_target. h is a log-sum-exp of linear functions of x, so it is convex and
strictly decreasing. A Newton step therefore lands on or left of the root, and from the left the
iterates rise monotonically to it. ln P is evaluated shifted by the largest exponent, so it never
overflows.

The start is one Newton step from x = 0, clipped to [-1, 1]. A Newton step is kept if it lies in
the closed bracket [lo, hi]. Otherwise the solver bisects, or, while one end is still unknown,
expands by doubling steps. It stops when the yield changes by at most 1e-12.

A price no valid yield can produce raises `ValueError` in the scalar path, or returns NaN with
status `STATUS_OUT_OF_RANGE` in the batch path. Two cases trigger this:

- The target dirty price is not above the sum of flows with zero discounting time (the limit as
  y goes to infinity).
- No flow has positive time, so the price does not depend on yield. One example is 30/360 settled
  on the 30th before a maturity on the 31st.

## Batch path

`FlowMatrix` holds padded `(n_bonds, max_flows)` arrays of amounts and times, plus a mask. The
kernels compress to the real, non-zero flows in row-major order and reduce per bond with
`np.bincount`. That sums each bond's terms in the same order as the scalar loop and skips the
padding: in a mixed book of 100,000 bonds with up to 30-year monthly bonds, only 9% of the padded
cells are real flows. Results match the scalar path to 1e-12.
