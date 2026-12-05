"""SUBMISSION.md follows the challenge template and word limit; docs follow the writing rules."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SUBMISSION = ROOT / "SUBMISSION.md"
README = ROOT / "README.md"
CHANGELOG = ROOT / "CHANGELOG.md"
CONTRIBUTING = ROOT / "CONTRIBUTING.md"
ADR_DIR = ROOT / "docs" / "adr"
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
    files = [README, SUBMISSION, CHANGELOG, CONTRIBUTING, *sorted((ROOT / "docs").rglob("*.md"))]
    for f in files:
        text = f.read_text(encoding="utf-8")
        assert all(chr(c) not in text for c in (0x2014, 0x2013)), f.name


def test_readme_relative_links_exist() -> None:
    text = README.read_text(encoding="utf-8")
    for target in re.findall(r"\]\(([^)#\s]+)\)", text):
        if "://" in target:
            continue
        assert (ROOT / target).exists(), target


def github_anchors(path: Path) -> set[str]:
    """Heading anchors as GitHub generates them: lower case, every character other than a letter,
    digit, underscore, hyphen or space removed, spaces turned into hyphens, and -1, -2, ... appended
    to repeats. Headings inside fenced code blocks are skipped."""
    anchors: set[str] = set()
    seen: dict[str, int] = {}
    fenced = False
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("```"):
            fenced = not fenced
            continue
        m = re.match(r"^#{1,6} (.+?)\s*#*\s*$", line)
        if fenced or m is None:
            continue
        slug = re.sub(r"[^\w\- ]", "", m.group(1).lower()).replace(" ", "-")
        n = seen.get(slug, 0)
        seen[slug] = n + 1
        anchors.add(slug if n == 0 else f"{slug}-{n}")
    return anchors


def test_links_in_readme_changelog_and_decision_records_resolve_to_files_and_headings() -> None:
    files = [README, CHANGELOG, CONTRIBUTING, *sorted(ADR_DIR.glob("*.md"))]
    checked = 0
    for f in files:
        text = f.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)\s]+)\)", text):
            if "://" in target:
                continue
            path_part, _, anchor = target.partition("#")
            dest = (f.parent / path_part).resolve() if path_part else f
            assert dest.exists(), f"{f.name}: {target}"
            if anchor:
                assert dest.suffix == ".md", f"{f.name}: {target}"
                assert anchor in github_anchors(dest), f"{f.name}: {target}"
            checked += 1
    assert checked > 50


def test_every_decision_record_has_the_required_sections_and_is_indexed() -> None:
    index = (ADR_DIR / "README.md").read_text(encoding="utf-8")
    records = sorted(ADR_DIR.glob("[0-9][0-9][0-9][0-9]-*.md"))
    assert len(records) >= 9
    for i, record in enumerate(records, start=1):
        assert record.name.startswith(f"{i:04d}-"), record.name
        text = record.read_text(encoding="utf-8")
        assert text.startswith(f"# {i}. "), record.name
        assert re.search(r"^- Status: (accepted|superseded|deprecated|proposed)", text, re.M)
        headings = re.findall(r"^## (.+)$", text, flags=re.MULTILINE)
        assert headings == [
            "Context",
            "Decision",
            "Alternatives considered",
            "Consequences",
            "Evidence",
        ], record.name
        assert f"]({record.name})" in index, record.name
