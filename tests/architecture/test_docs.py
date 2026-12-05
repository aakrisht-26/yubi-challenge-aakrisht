"""SUBMISSION.md follows the challenge template and word limit; docs follow the writing rules."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUBMISSION = ROOT / "SUBMISSION.md"
README = ROOT / "README.md"
MAX_WORDS = 800
"""The PDF's limit. It does not say how words are counted, so SUBMISSION.md keeps a margin under
both counts below."""
MAX_TOKENS_WITH_TEXT = 760
MAX_WHITESPACE_TOKENS = 780

HEADER_FIELDS = (
    "Submission Header:",
    "Candidate Name:",
    "Institution & Roll Identifier:",
    "GitHub Repository Link:",
    "Target Commit Hash:",
)
SECTIONS = (
    "1. Problem Definition",
    "2. Solution Approach with usecase",
    "3. User Interface Design wherever applicable",
    "4. System Architecture & Technical Approach",
    "5. Invariants, Concurrency & Edge Conditions",
    "6. Empirical Benchmarks & Performance Metrics",
    "7. Trade-Off Analysis & Scalability Limits",
    "8. AI Assistance Audit Log (Mandatory)",
)


def word_count(text: str) -> int:
    """Conservative count: whitespace-separated tokens containing a letter or digit, tables and
    markup included."""
    return sum(1 for token in text.split() if re.search(r"[A-Za-z0-9]", token))


def test_word_count_rule_counts_table_cells_and_skips_pure_punctuation() -> None:
    text = "| a | b |\n| --- | --- |\n- x, y 1.5 ± `value()`"
    assert word_count(text) == 6  # a, b, x, y, 1.5, `value()`


def test_submission_is_within_the_word_limit_by_either_count() -> None:
    text = SUBMISSION.read_text(encoding="utf-8")
    assert word_count(text) <= MAX_TOKENS_WITH_TEXT < MAX_WORDS
    # Plain whitespace splitting, as `wc -w` counts: table pipes and bullet dashes included.
    assert len(text.split()) <= MAX_WHITESPACE_TOKENS < MAX_WORDS


def test_submission_has_every_header_field_in_order_with_a_value() -> None:
    text = SUBMISSION.read_text(encoding="utf-8")
    positions = []
    for field in HEADER_FIELDS:
        m = re.search(rf"^\*\*{re.escape(field)}\*\*\s*(\S.*)$", text, flags=re.MULTILINE)
        assert m is not None, field
        positions.append(m.start())
    assert positions == sorted(positions)
    assert positions[-1] < text.index(f"## {SECTIONS[0]}")


def test_submission_target_commit_hash_is_a_lowercase_hex_commit_id() -> None:
    text = SUBMISSION.read_text(encoding="utf-8")
    m = re.search(r"^\*\*Target Commit Hash:\*\*\s*(\S+)\s*$", text, flags=re.MULTILINE)
    assert m is not None
    assert re.fullmatch(r"[0-9a-f]{7,40}", m.group(1)), m.group(1)


def test_submission_has_the_eight_sections_in_template_order() -> None:
    text = SUBMISSION.read_text(encoding="utf-8")
    headings = re.findall(r"^## (.+)$", text, flags=re.MULTILINE)
    assert tuple(headings) == SECTIONS


def test_docs_use_no_em_or_en_dashes() -> None:
    files = [README, SUBMISSION, *sorted((ROOT / "docs").glob("*.md"))]
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert all(chr(c) not in text for c in (0x2014, 0x2013)), f.name


def test_readme_relative_links_exist() -> None:
    text = README.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)#\s]+)\)", text):
        if "://" in target:
            continue
        assert (ROOT / target).exists(), target
