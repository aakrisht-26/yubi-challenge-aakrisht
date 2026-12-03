"""Rating x tenor-bucket matrix baseline.

Cell value = weighted median spread of the window's observations in that (rating, tenor bucket).
An empty cell takes the nearest rating (smallest ordinal distance, ties to the riskier rating)
with data in the same tenor bucket; if the bucket is empty for every rating, the rating-only
weighted median; if the rating itself has no data, the nearest rating's rating-only median.
Any borrowed value is flagged RATING_EXTRAPOLATED.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from numpy.typing import NDArray

from ivengine.models.observations import group_weighted_median

FloatArray = NDArray[np.float64]
IntArray = NDArray[np.int64]
BoolArray = NDArray[np.bool_]

N_RATINGS = 18


def tenor_bucket(tenor: FloatArray, edges: tuple[float, ...]) -> IntArray:
    out: IntArray = np.searchsorted(np.asarray(edges), np.asarray(tenor), side="right").astype(
        np.int64
    )
    return out


def _nearest(o: int, available: BoolArray) -> int:
    best, dist = -1, 99
    for cand in np.flatnonzero(available):
        d = abs(int(cand) - o)
        if d < dist or (d == dist and cand > best):
            best, dist = int(cand), d
    return best


@dataclass(frozen=True)
class MatrixFit:
    table: FloatArray  # (19, B), NaN where empty
    rating_only: FloatArray  # (19,)

    def lookup(self, ord_: IntArray, bucket: IntArray) -> tuple[FloatArray, BoolArray]:
        """Spread per point and whether it was borrowed from another rating or bucket."""
        out = np.full(len(ord_), np.nan)
        borrowed = np.zeros(len(ord_), dtype=bool)
        for i, (o, b) in enumerate(zip(ord_.tolist(), bucket.tolist(), strict=True)):
            v = self.table[o, b]
            if np.isfinite(v):
                out[i] = v
                continue
            borrowed[i] = True
            col = np.isfinite(self.table[:, b])
            if col.any():
                out[i] = self.table[_nearest(o, col), b]
            elif np.isfinite(self.rating_only[o]):
                out[i] = self.rating_only[o]
            elif np.isfinite(self.rating_only).any():
                out[i] = self.rating_only[_nearest(o, np.isfinite(self.rating_only))]
        return out, borrowed


def fit_matrix(
    ord_: IntArray, bucket: IntArray, spread: FloatArray, w: FloatArray, n_buckets: int
) -> MatrixFit | None:
    if len(spread) == 0:
        return None
    table = np.full((N_RATINGS + 1, n_buckets), np.nan)
    cell = ord_ * n_buckets + bucket
    uniq, gid = np.unique(cell, return_inverse=True)
    med = group_weighted_median(gid.astype(np.int64), spread, w)
    table[uniq // n_buckets, uniq % n_buckets] = med
    rating_only = np.full(N_RATINGS + 1, np.nan)
    uo, go = np.unique(ord_, return_inverse=True)
    rating_only[uo] = group_weighted_median(go.astype(np.int64), spread, w)
    return MatrixFit(table, rating_only)
