# Contributing

This file covers the development setup, the tests, the rendered documentation, and the commit and
pull request rules. The design and the numbers are described in [README.md](README.md) and
[docs/](docs/methodology.md); the decisions behind them are in [docs/adr/](docs/adr/README.md).

## Development setup

The project uses Python 3.12 and [uv](https://docs.astral.sh/uv/) 0.11.26 (the version CI and the
Docker image use). Every dependency is pinned with `==` in `pyproject.toml` and locked in
`uv.lock`; always install with `--frozen`, so the lockfile is used exactly and never rewritten.

Windows (PowerShell):

```powershell
powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/0.11.26/install.ps1 | iex"
git clone https://github.com/aakrisht-26/yubi-challenge-aakrisht.git
cd yubi-challenge-aakrisht
uv sync --frozen
uv run ivengine --version
```

Linux and macOS:

    curl -LsSf https://astral.sh/uv/0.11.26/install.sh | sh
    git clone https://github.com/aakrisht-26/yubi-challenge-aakrisht.git
    cd yubi-challenge-aakrisht
    uv sync --frozen
    uv run ivengine --version

`uv sync` installs Python 3.12 if it is missing and creates `.venv` with the runtime and
development dependencies (pytest, Hypothesis, ruff, mypy, QuantLib for the parity tests).

Without a local setup, open the repository in GitHub Codespaces or in VS Code Dev Containers:
`.devcontainer/` uses the same digest-pinned Python base as the Docker image, installs uv 0.11.26
from its digest-pinned image and runs `uv sync --frozen` after the container is created.

The Docker image needs only Docker: `make run` builds it and runs the demo (README, Quick start).

## Tests

    uv run pytest -q -m "not slow"     # fast set, about 2 minutes (CI job "tests")
    uv run pytest -q -m slow           # backtest, bench, demo and long properties, about 4 minutes
    uv run pytest tests/parity -q      # QuantLib parity only
    uv run pytest -q tests/unit/test_service_observability.py   # one file

Tests live in `tests/unit`, `tests/invariants` (Hypothesis), `tests/edge`, `tests/adversarial`,
`tests/parity` and `tests/architecture` (layering, docs, workflows). A test name states the
property it proves. CI runs Hypothesis with the derandomized `ci` profile; to reproduce a CI run
locally, set `HYPOTHESIS_PROFILE=ci`. CI combines the coverage of the three test jobs and fails
under 95%.

## Quality gates

Run these before every push; CI runs the same commands:

    uv run ruff check .
    uv run ruff format --check .
    uv run mypy src
    uv run pytest -q -m "not slow"

`.pre-commit-config.yaml` defines the first three as local hooks (`pre-commit install` enables them
if you have pre-commit; it is not a project dependency).

## Rendered documentation

Every number in README.md, SUBMISSION.md, docs/validation.md and docs/generalization.md is written
by `tools/render_docs.py` from one set of output files. Do not edit those numbers by hand:

- README.md and SUBMISSION.md are rendered from `tools/templates/*.tmpl`. Edit the template, then
  render. Section 8 of SUBMISSION.md is the exception: it is written by hand and copied through.
- In docs/validation.md and docs/generalization.md only the blocks between
  `<!-- BEGIN GENERATED: name -->` and `<!-- END GENERATED: name -->` are rewritten.

To regenerate the outputs and render (about 10 minutes on a laptop):

    uv run ivengine backtest --jobs 6 --out out/backtest
    uv run ivengine generalize --jobs 6 --out out/generalization
    uv run ivengine bench --out out/bench
    uv run python tools/render_docs.py
    uv run python tools/render_docs.py --check    # exit 1 if any doc is out of date

The README test counts come from `pytest --collect-only`, so adding a test changes README.md:
render again before committing. CI wall-clock times and coverage come from the CI logs and are
recorded in `tools/ci_runs.json`.

The docs tests (`tests/architecture/test_docs.py`) also check that SUBMISSION.md follows the
challenge template and stays within its word limits, that no Markdown file uses em or en dashes,
and that every relative link and heading anchor resolves.

## Commits

- Branch from the latest `main`; name the branch after the change (`step-NN-<slug>`).
- [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/): `feat:`, `fix:`,
  `test:`, `docs:`, `refactor:`, `ci:`, `chore:`, `build:`, then a summary in the imperative
  ("add", not "added"). Keep commits small and about one thing.
- Plain, specific language in commits, comments and docs: no em or en dashes, no marketing
  adjectives, no emojis.
- Never commit generated output (`out/`, `data/generated/`), virtual environments or caches.
- Do not skip hooks (`--no-verify`) and do not rewrite history that is on `main`.

## Pull request checklist

- [ ] The branch is up to date with `main`, and the title says what the change does.
- [ ] The four quality gates pass locally (ruff check, ruff format, mypy, fast tests); the slow
      tests pass if the change touches the engine, the backtest, the demo or the bench.
- [ ] New behaviour has tests that state the property they prove; a fixed bug has a test that
      failed before the fix.
- [ ] `uv run python tools/render_docs.py --check` exits 0.
- [ ] A dependency change uses an exact `==` pin and updates `uv.lock` with `uv lock`; Docker
      images are pinned by digest and GitHub Actions by full commit SHA.
- [ ] The engine still estimates everything from its input data: no market levels, lookup tables
      or constants outside `config.py`, and no data dated after the valuation date.
- [ ] CHANGELOG.md has an entry under the next version.
- [ ] The PR description lists the changes and the test evidence; CI is green before merging.
