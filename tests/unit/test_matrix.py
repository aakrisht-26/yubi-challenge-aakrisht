"""Rating x tenor-bucket matrix baseline and its fallbacks."""

from __future__ import annotations

import numpy as np
import pytest

from ivengine.models.matrix import fit_matrix, tenor_bucket

EDGES = (1.0, 3.0, 5.0, 10.0)


def test_tenor_buckets_use_left_closed_edges() -> None:
    b = tenor_bucket(np.array([0.5, 1.0, 2.9, 3.0, 9.99, 10.0, 30.0]), EDGES)
    assert b.tolist() == [0, 1, 1, 2, 3, 4, 4]


def test_cells_are_weighted_medians_and_empty_cells_borrow_in_order() -> None:
    ords = np.array([1, 1, 1, 5, 5, 9])
    buckets = np.array([2, 2, 2, 2, 4, 0])
    spreads = np.array([0.010, 0.012, 0.050, 0.030, 0.040, 0.060])
    w = np.array([1.0, 1.0, 0.5, 1.0, 1.0, 1.0])
    m = fit_matrix(ords, buckets, spreads, w, 5)
    assert m is not None
    assert m.table[1, 2] == pytest.approx(0.012)
    val, borrowed = m.lookup(np.array([1, 3, 3, 7, 12, 2]), np.array([2, 2, 4, 4, 1, 1]))
    assert val[0] == pytest.approx(0.012) and not borrowed[0]
    # rating 3, bucket 2: ratings 1 and 5 are both 2 notches away; ties go to the riskier (5).
    assert val[1] == pytest.approx(0.030) and borrowed[1]
    assert val[2] == pytest.approx(0.040)  # only rating 5 has bucket 4
    assert val[3] == pytest.approx(0.040)
    # bucket 1 is empty for every rating: rating-only median of the nearest rating with data.
    assert val[4] == pytest.approx(0.060)  # rating 12 -> nearest rated is 9
    assert val[5] == pytest.approx(0.012)  # rating 2 -> nearest is 1
    assert borrowed[1:].all()


def test_empty_window_gives_no_matrix() -> None:
    assert (
        fit_matrix(
            np.zeros(0, dtype=np.int64), np.zeros(0, dtype=np.int64), np.zeros(0), np.zeros(0), 5
        )
        is None
    )
