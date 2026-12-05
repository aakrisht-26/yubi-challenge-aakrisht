"""Distribution files: workflows pin every action by commit SHA and grant write permissions only to
the job that needs them, and the Pages site links only to pages and README sections that exist."""

from __future__ import annotations

import re
from pathlib import Path

from test_docs import github_anchors

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"
SITE = ROOT / "site" / "index.html"
REPO_URL = "https://github.com/aakrisht-26/yubi-challenge-aakrisht"


def jobs(path: Path) -> dict[str, str]:
    """The text of each job of a workflow, keyed by job id (two-space indented keys under
    ``jobs:``). The repository has no YAML parser, and the workflows keep this layout."""
    lines = path.read_text(encoding="utf-8").splitlines()
    start = lines.index("jobs:")
    out: dict[str, list[str]] = {}
    current = None
    for line in lines[start + 1 :]:
        m = re.match(r"^  ([A-Za-z0-9_-]+):\s*$", line)
        if m:
            current = m.group(1)
            out[current] = []
        elif current is not None:
            out[current].append(line)
    return {k: "\n".join(v) for k, v in out.items()}


def top_level(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    return text[: text.index("\njobs:\n")]


def test_every_workflow_action_is_pinned_to_a_full_commit_sha() -> None:
    files = sorted(WORKFLOWS.glob("*.yml"))
    assert {f.name for f in files} >= {"ci.yml", "pages.yml"}
    checked = 0
    for f in files:
        for ref in re.findall(r"^\s*(?:-\s*)?uses:\s*(\S+)", f.read_text(encoding="utf-8"), re.M):
            assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", ref), f"{f.name}: {ref}"
            checked += 1
    assert checked > 20


def test_workflows_default_to_read_only_contents() -> None:
    for f in sorted(WORKFLOWS.glob("*.yml")):
        assert "\npermissions:\n  contents: read\n" in top_level(f) + "\n", f.name


def test_pages_write_and_oidc_token_are_granted_to_the_deploy_job_only() -> None:
    pages = WORKFLOWS / "pages.yml"
    assert "pages: write" not in top_level(pages)
    j = jobs(pages)
    granted = {name for name, body in j.items() if "pages: write" in body}
    assert granted == {"deploy"}
    assert {name for name, body in j.items() if "id-token: write" in body} == {"deploy"}
    assert "branches: [main]" in top_level(pages)
    assert "actions/deploy-pages@" in j["deploy"]
    assert "actions/upload-pages-artifact@" in j["build"]


def test_pages_site_links_to_the_report_and_to_existing_readme_sections() -> None:
    html = SITE.read_text(encoding="utf-8")
    hrefs = re.findall(r'href="([^"]+)"', html)
    assert "report.html" in hrefs
    assert REPO_URL in hrefs
    anchors = github_anchors(ROOT / "README.md")
    readme_links = [h for h in hrefs if h.startswith(f"{REPO_URL}#")]
    assert len(readme_links) >= 5
    for h in readme_links:
        assert h.split("#", 1)[1] in anchors, h
    for h in hrefs:
        if h.startswith(f"{REPO_URL}/blob/main/"):
            assert (ROOT / h.removeprefix(f"{REPO_URL}/blob/main/")).is_file(), h
    assert any(h.endswith("docs/adr/README.md") for h in hrefs)
    # The page is self-contained: no scripts, stylesheets or images from elsewhere.
    assert not re.search(r"<(script|link|img)\b", html)
    assert all(chr(c) not in html for c in (0x2014, 0x2013))


def test_pages_workflow_publishes_the_site_page_and_the_demo_report() -> None:
    body = jobs(WORKFLOWS / "pages.yml")["build"]
    assert "cp site/index.html _site/index.html" in body
    assert "cp out/report.html _site/report.html" in body


def test_release_grants_package_and_release_writes_to_one_job_each() -> None:
    release = WORKFLOWS / "release.yml"
    top = top_level(release)
    assert 'tags: ["v*-submission"]' in top
    assert "write" not in top
    j = jobs(release)
    assert {n for n, b in j.items() if "packages: write" in b} == {"image"}
    assert {n for n, b in j.items() if "contents: write" in b} == {"release"}
    assert "if: github.ref_type == 'tag'" in j["release"]


def test_release_image_carries_the_oci_labels_and_checks_the_tag_against_the_version() -> None:
    body = jobs(WORKFLOWS / "release.yml")["image"]
    for key in ("source", "revision", "version", "licenses"):
        assert f'--label "org.opencontainers.image.{key}=' in body, key
    assert '"v${version}-submission"' in body
    assert "uv build" in jobs(WORKFLOWS / "release.yml")["dist"]


def _from_lines(path: Path) -> list[str]:
    return re.findall(r"^FROM (\S+)", path.read_text(encoding="utf-8"), flags=re.MULTILINE)


def test_dev_container_uses_the_runtime_base_images_and_the_ci_uv_version() -> None:
    import json

    runtime = set(_from_lines(ROOT / "Dockerfile"))
    dev = _from_lines(ROOT / ".devcontainer" / "Dockerfile")
    assert dev and set(dev) <= runtime
    assert all(re.search(r"@sha256:[0-9a-f]{64}$", ref) for ref in dev)
    ci_uv = re.search(r'UV_VERSION: "([^"]+)"', (WORKFLOWS / "ci.yml").read_text(encoding="utf-8"))
    assert ci_uv is not None
    assert any(ref.startswith(f"ghcr.io/astral-sh/uv:{ci_uv.group(1)}@") for ref in dev)
    cfg = json.loads((ROOT / ".devcontainer" / "devcontainer.json").read_text(encoding="utf-8"))
    assert cfg["postCreateCommand"] == "uv sync --frozen"
    assert {"ms-python.python", "charliermarsh.ruff"} <= set(
        cfg["customizations"]["vscode"]["extensions"]
    )
    assert "devcontainer" in jobs(WORKFLOWS / "ci.yml")


def test_readme_pulls_the_published_image_only_by_one_digest() -> None:
    text = (ROOT / "README.md").read_text(encoding="utf-8")
    refs = re.findall(r"ghcr\.io/aakrisht-26/yubi-ive[^\s`\"']*", text)
    pulls = [r for r in refs if "@" in r or ":" in r.split("/")[-1]]
    assert pulls, "README has no pull command for the published image"
    for ref in pulls:
        assert re.fullmatch(r"ghcr\.io/aakrisht-26/yubi-ive@sha256:[0-9a-f]{64}", ref), ref
    assert len(set(pulls)) == 1
