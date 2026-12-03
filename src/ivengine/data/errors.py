"""Validation errors and the data quality report.

Row numbers are CSV line numbers: the header is line 1, so the first data row is line 2.
"""

from __future__ import annotations

from dataclasses import dataclass, field

MAX_PRINTED_ISSUES = 20


@dataclass(frozen=True)
class Issue:
    """One structural problem: where it is and why it is rejected."""

    file: str
    row: int | None
    column: str | None
    reason: str

    def __str__(self) -> str:
        where = self.file
        if self.row is not None:
            where += f", row {self.row}"
        if self.column is not None:
            where += f", column {self.column}"
        return f"{where}: {self.reason}"


class DataValidationError(ValueError):
    """Raised when the input has structural problems. ``issues`` holds every problem found;
    the message prints the first ``MAX_PRINTED_ISSUES``."""

    def __init__(self, issues: list[Issue]) -> None:
        self.issues: tuple[Issue, ...] = tuple(issues)
        shown = [f"  - {i}" for i in self.issues[:MAX_PRINTED_ISSUES]]
        more = len(self.issues) - len(shown)
        if more > 0:
            shown.append(f"  ... and {more} more (see DataValidationError.issues)")
        n = len(self.issues)
        super().__init__(f"{n} input data problem{'s' if n != 1 else ''}:\n" + "\n".join(shown))


@dataclass(frozen=True)
class QuarantinedRecord:
    """A row dropped for a row-level problem; the rest of the input is still usable."""

    file: str
    row: int
    key: str
    reason: str


@dataclass(frozen=True)
class DataQualityReport:
    """Non-fatal findings from loading: quarantined rows and removed exact duplicates."""

    quarantined: tuple[QuarantinedRecord, ...] = ()
    duplicates_removed: dict[str, int] = field(default_factory=dict)

    @property
    def quarantined_count(self) -> int:
        return len(self.quarantined)

    def quarantined_by_reason(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for q in self.quarantined:
            out[q.reason] = out.get(q.reason, 0) + 1
        return dict(sorted(out.items()))

    def summary(self) -> str:
        lines = [f"quarantined rows: {self.quarantined_count}"]
        lines += [f"  {reason}: {n}" for reason, n in self.quarantined_by_reason().items()]
        lines.append(f"exact duplicates removed: {sum(self.duplicates_removed.values())}")
        lines += [f"  {f}: {n}" for f, n in sorted(self.duplicates_removed.items()) if n]
        return "\n".join(lines)
