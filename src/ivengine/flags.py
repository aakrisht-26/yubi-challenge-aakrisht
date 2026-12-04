"""Valuation flags. A flag marks a claim the data cannot fully support; it never hides a number
that is silently wrong: where no defensible value exists the value is NaN and a flag says why."""

from __future__ import annotations

NO_CURVE = "NO_CURVE"
"""No risk-free quotes within the curve staleness limit: no valuation."""
CURVE_STALE = "CURVE_STALE"
"""The curve comes from an earlier quote date (within the staleness limit)."""
NO_RATING = "NO_RATING"
"""The issuer has no rating as of the valuation date: no surface value."""
RATING_EXTRAPOLATED = "RATING_EXTRAPOLATED"
"""The bond's rating had no observations in the window; its effect was interpolated or
extrapolated from neighbouring ratings."""
UNSEEN_SECTOR = "UNSEEN_SECTOR"
"""The bond's sector had no observations in the window; its effect is 0."""
NEVER_TRADED = "NEVER_TRADED"
"""The bond has no clean observation on or before the valuation date."""
STALE = "STALE"
"""The bond's last observation is older than the staleness threshold."""
SPARSE_BUCKET = "SPARSE_BUCKET"
"""Little effective weight for the bond's rating in the surface window."""
DEFAULTED = "DEFAULTED"
"""The issuer is rated D."""
NO_MARKET_DATA = "NO_MARKET_DATA"
"""No usable spread observations in the window: no valuation."""
RHO_DEFAULT = "RHO_DEFAULT"
"""Too few same-bond observation pairs to estimate the residual decay; default used."""
FALLBACK_MATRIX = "FALLBACK_MATRIX"
"""A carry-forward baseline had no observation for the bond and used the matrix instead."""

GROUP_POOLED = "GROUP_POOLED"
"""The bond's staleness group had too few calibration scores; the pooled set was used."""
INSUFFICIENT_CALIBRATION = "INSUFFICIENT_CALIBRATION"
"""Too few calibration scores for a finite quantile: interval bounds are NaN."""
ALPHA_CLIPPED = "ALPHA_CLIPPED"
"""The adaptive alpha hit its configured bound."""

ALL_FLAGS: tuple[str, ...] = (
    NO_CURVE,
    CURVE_STALE,
    NO_RATING,
    RATING_EXTRAPOLATED,
    UNSEEN_SECTOR,
    NEVER_TRADED,
    STALE,
    SPARSE_BUCKET,
    DEFAULTED,
    NO_MARKET_DATA,
    RHO_DEFAULT,
    FALLBACK_MATRIX,
    GROUP_POOLED,
    INSUFFICIENT_CALIBRATION,
    ALPHA_CLIPPED,
)


def join_flags(flags: set[str] | list[str]) -> str:
    """Canonical ``|``-joined flag string in ``ALL_FLAGS`` order."""
    present = set(flags)
    return "|".join(f for f in ALL_FLAGS if f in present)
