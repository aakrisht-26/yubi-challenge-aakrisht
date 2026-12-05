"""Print the CHANGELOG.md section of one version, as the body of its GitHub release.

    python tools/release_notes.py 1.2.0                 # the section body, to stdout
    python tools/release_notes.py 1.2.0 --image REF     # plus the pinned container image

The body is every line after the ``## [VERSION] - DATE`` heading up to the next version heading
or the link definitions at the end of the file. A version without a section exits with status 1.
"""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Sequence
from pathlib import Path

CHANGELOG = Path(__file__).resolve().parents[1] / "CHANGELOG.md"


def section(text: str, version: str) -> str:
    """The body of the ``## [version]`` section, without its heading and surrounding blank lines."""
    lines = text.splitlines()
    head = re.compile(rf"^## \[{re.escape(version)}\]( - \d{{4}}-\d{{2}}-\d{{2}})?\s*$")
    starts = [i for i, line in enumerate(lines) if head.match(line)]
    if len(starts) != 1:
        raise KeyError(f"CHANGELOG has {len(starts)} sections for version {version}")
    body = []
    for line in lines[starts[0] + 1 :]:
        if line.startswith("## [") or re.match(r"^\[[^\]]+\]: ", line):
            break
        body.append(line)
    out = "\n".join(body).strip("\n")
    if not out:
        raise KeyError(f"the CHANGELOG section of {version} is empty")
    return out + "\n"


def notes(text: str, version: str, image: str | None = None) -> str:
    out = section(text, version)
    if image:
        out += (
            "\n### Container image\n\n"
            f"    docker pull {image}\n\n"
            "Built from this tag by the release workflow; the wheel and sdist below come from "
            "`uv build` of the same commit.\n"
        )
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    ap.add_argument("version", help="version without the v prefix, e.g. 1.2.0")
    ap.add_argument("--image", default=None, help="image reference pinned by digest")
    ap.add_argument("--changelog", type=Path, default=CHANGELOG)
    args = ap.parse_args(argv)
    try:
        text = args.changelog.read_text(encoding="utf-8")
        sys.stdout.write(notes(text, args.version, args.image))
    except KeyError as e:
        print(f"release_notes: {e.args[0]}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
