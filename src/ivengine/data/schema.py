"""Input data contract: file names, columns, enumerations and the rating scale.

See docs/data-contract.md for the full description with example rows.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

BONDS_FILE = "bonds.csv"
RATING_ACTIONS_FILE = "rating_actions.csv"
TRADES_FILE = "trades.csv"
RISKFREE_FILE = "riskfree_quotes.csv"
INPUT_FILES: tuple[str, ...] = (BONDS_FILE, RATING_ACTIONS_FILE, TRADES_FILE, RISKFREE_FILE)

DATE_FORMAT = "%Y-%m-%d"


class Seniority(Enum):
    SENIOR_SECURED = "senior_secured"
    SENIOR_UNSECURED = "senior_unsecured"
    SUBORDINATED = "subordinated"


RATING_SCALE: tuple[str, ...] = (
    "AAA",
    "AA+",
    "AA",
    "AA-",
    "A+",
    "A",
    "A-",
    "BBB+",
    "BBB",
    "BBB-",
    "BB+",
    "BB",
    "BB-",
    "B+",
    "B",
    "B-",
    "C",
    "D",
)
"""Rating scale, best to worst. The ordinal of a rating is its 1-based position."""

_ORDINAL = {r: i + 1 for i, r in enumerate(RATING_SCALE)}

COUPON_FREQUENCIES: frozenset[int] = frozenset({1, 2, 4, 12})
DEFAULT_RISKFREE_COMPOUNDING = 2


def rating_ordinal(rating: str) -> int:
    """Ordinal 1 (AAA) to 18 (D); higher is riskier. Raises ``ValueError`` for unknown ratings."""
    try:
        return _ORDINAL[rating]
    except KeyError:
        raise ValueError(f"unknown rating {rating!r}; scale: {', '.join(RATING_SCALE)}") from None


def is_investment_grade(rating: str) -> bool:
    """BBB- or better."""
    return rating_ordinal(rating) <= rating_ordinal("BBB-")


@dataclass(frozen=True)
class FileSpec:
    """Required and optional columns of one input file."""

    name: str
    required: tuple[str, ...]
    optional: tuple[str, ...] = ()


FILE_SPECS: dict[str, FileSpec] = {
    BONDS_FILE: FileSpec(
        BONDS_FILE,
        (
            "isin",
            "issuer_id",
            "sector",
            "seniority",
            "coupon_rate",
            "coupon_freq",
            "day_count",
            "issue_date",
            "maturity_date",
            "face_value",
            "issue_size",
        ),
        ("eom",),
    ),
    RATING_ACTIONS_FILE: FileSpec(RATING_ACTIONS_FILE, ("issuer_id", "effective_date", "rating")),
    TRADES_FILE: FileSpec(
        TRADES_FILE, ("trade_id", "trade_date", "isin", "clean_price", "notional")
    ),
    RISKFREE_FILE: FileSpec(
        RISKFREE_FILE, ("quote_date", "tenor_years", "yield"), ("compounding_freq",)
    ),
}
