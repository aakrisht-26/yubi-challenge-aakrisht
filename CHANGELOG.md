# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/), and versions follow
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.2.1] - 2026-12-06

Wording only. The code, the engine, its defaults and every number are unchanged.

### Changed

- SUBMISSION.md section 8: the Tools line now states who approved, planned, implemented and
  checked the work.
- Package version 1.2.0 -> 1.2.1, so the release workflow's tag and version check passes.

## [1.2.0] - 2026-12-06

Distribution and operations on top of v1.1.0: a hosted sample report, a prebuilt image, a dev
container and observability for the REST service. The valuation engine, its defaults and every
validation number are unchanged.

### Added

- GitHub Pages: the `pages` workflow builds the image on every push to main, runs the default
  demo and publishes its `report.html` and `summary.json` with an index page
  (`site/index.html`) at https://aakrisht-26.github.io/yubi-challenge-aakrisht/. Only its deploy
  job has `pages: write` and `id-token: write`. README links the report.
- Release workflow on `v*-submission` tags: checks the tag against the package version, builds
  the image with OCI labels (source, revision, version, licenses), pushes it to
  `ghcr.io/aakrisht-26/yubi-ive` (only that job has `packages: write`), builds the wheel and sdist
  with `uv build`, and creates the GitHub release with this file's section
  (`tools/release_notes.py`, with unit tests), the image digest and both files.
- `.devcontainer/` for VS Code Dev Containers and GitHub Codespaces: the runtime image's
  digest-pinned Python base, uv 0.11.26 from its digest-pinned image, git and make, the Python and
  Ruff extensions, and `uv sync --frozen` after creation. A CI job builds it and runs that command
  and the smoke tests in it. README has an "Open in GitHub Codespaces" badge.
- REST service observability without new dependencies (`src/ivengine/observability.py`): an
  `X-Request-ID` header on every response (a safe client ID is kept, otherwise one is generated),
  a JSON 500 with the ID for unhandled errors, one JSON access line per request on stdout
  (request ID, method, path, route template, status, latency in ms) in place of uvicorn's text
  access log, and `GET /metrics` with request counts and a latency histogram per endpoint in the
  Prometheus text format. Documented in README and docs/outputs.md; the docker-e2e job checks the
  header, the metrics and the access log in the container.
- README "Run without building": docker and PowerShell commands for the published image
  `ghcr.io/aakrisht-26/yubi-ive`, pinned by digest (built by the release workflow from 3a7c271).
- CONTRIBUTING.md: setup with uv on Windows and Linux, fast and slow tests, rendering the docs,
  commit conventions and a pull request checklist.
- Architecture tests for the workflows: every action pinned to a full commit SHA, read-only
  default permissions, and write permissions granted to one job each.

### Changed

- Package version 1.1.0 -> 1.2.0.
- SUBMISSION.md: one line for the hosted report and the image, `/metrics` in the REST line in
  place of `/bonds` and `/health`, and four phrases shortened to stay
  within the word limits.

## [1.1.0] - 2026-12-06

Presentation, decision records and supply-chain checks on top of v1.0.0. The valuation engine,
its defaults and every validation number are unchanged.

### Added

- README: one-line summary, badges (CI status, Python, license, test count, coverage), an
  "At a glance" table, the report screenshot at the top and a table of contents. The new figures
  are rendered from the same registry as the rest of the docs (`tools/doc_registry.py`; the
  coverage figure is read from the CI log and recorded in `tools/ci_runs.json`).
- `docs/adr/`: nine decision records in MADR format with an index, each linking to its evidence
  in docs/validation.md, docs/generalization.md or docs/methodology.md.
- `LICENSE` (MIT) and the `license` field in `pyproject.toml`.
- This changelog.
- `.pre-commit-config.yaml` with local hooks only: `ruff check`, `ruff format --check` and
  `mypy src` through `uv run --frozen`.
- CI job `supply-chain`: exports the locked dependencies, audits them with a pinned pip-audit,
  writes CycloneDX SBOMs with `uv export`, uploads both as an artifact and writes the findings to
  the job summary (`tools/audit_summary.py`, with unit tests). Report only; it never fails the
  build (reason in the README).
- REST service ([#11](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/11)):
  `ivengine serve --data DIR [--host] [--port]`, a FastAPI application over the same engine
  functions as the CLI, with `GET /health`, `GET /bonds`, `POST /value`, `GET /explain/{isin}`
  and `POST /check-quote`, Pydantic response models following docs/outputs.md, 404 and 422 errors
  with the field and reason, the data loaded once and only read, engine calls serialized by a
  lock, and OpenAPI documentation at `/docs`. New runtime dependencies fastapi 0.165.2, uvicorn
  0.55.0 and pydantic 2.14.4, and httpx 0.29.0 for tests, all pinned exactly. The docker-e2e job
  starts the service on the fixture with a read-only mount and checks its endpoints, and the image
  size limit in CI is lowered from 680 to 500 MB. `make run` and the demo are unchanged.
- Docs tests: no em or en dashes in CHANGELOG.md and docs/adr/, and every relative link and
  heading anchor in README.md, CHANGELOG.md and docs/adr/ resolves.

### Changed

- Package version 0.1.0 -> 1.1.0, so `ivengine --version` matches the release.

## [1.0.0] - 2026-12-06

The challenge submission, frozen at commit e7ac31f (tag `v1.0-submission`).

### Added

- Project scaffold: uv packaging with exact pins and `uv.lock`, a two-stage Dockerfile with base
  images pinned by digest, `make run`, CI with actions pinned by commit SHA and a timed cold
  `make run`.
- Bond math core ([#1](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/1)): day counts, unadjusted schedules with end-of-month rules and stubs, cash
  flows, accrued interest, price and yield, duration, convexity and DV01, scalar and vectorized
  batch paths; parity with QuantLib 1.44 on generated bonds; property-based invariants.
- Data contract and market simulator ([#2](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/2)): validation of the four input files with file, row,
  column and reason; quarantine of bad trades; point-in-time views; a seeded synthetic market
  with ground truth and stress presets; the layering rule that the engine never imports the
  simulator.
- Curve and spread model ([#3](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/3)): daily Nelson-Siegel or Svensson fit with Huber weights, spread
  observations on an effective-annual basis, two-stage outlier filter, rating-monotone surface,
  empirical-Bayes issuer effects, bond residual decay, the last-trade and matrix baselines, and
  `engine.value` / `engine.holdout`.
- Uncertainty layer ([#4](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/4)): AR(1)-plus-noise residual dynamics, the predictive scale sigma_hat,
  split conformal calibration with Mondrian staleness groups, adaptive conformal inference,
  nested levels, exact spread to yield to price mapping, grades, flags and the conformal
  quote check.
- Backtest and benchmarks ([#5](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/5)): volatility-filtered conformal, the daily market level index,
  walk-forward backtest with Kupiec, Christoffersen, Diebold-Mariano and day-block bootstrap,
  isolated stress scenarios, 5 seeds, ablations and latency benchmarks.
- CLI, demo and report ([#6](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/6)): `validate`, `value`, `check-quote`, `demo`, `simulate`, `backtest`
  and `bench`; CSV, JSON and an offline `report.html`; the calibration ladder and rating-band
  level indices; docker-e2e and combined coverage gates in CI.
- Documentation ([#7](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/7)): README, SUBMISSION.md, docs/architecture.md and the docs tests.
- Generalization and hardening ([#8](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/8)): the study on 12 unseen simulator variants, Hypothesis
  fuzzing of malformed input files, `--set` overrides, `ivengine config show` and
  `ivengine explain`.
- Fixes from the independent review ([#9](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/9)): corroborated outlier rejection with the
  `issuer_repricing` scenario and variant, call-order independence of hold-outs, the
  `INTERVAL_BOUND_INVALID` flag, PowerShell commands, and every doc number rendered from one set
  of output files by `tools/render_docs.py`.

[1.2.1]: https://github.com/aakrisht-26/yubi-challenge-aakrisht/compare/v1.2.0-submission...v1.2.1-submission
[1.2.0]: https://github.com/aakrisht-26/yubi-challenge-aakrisht/compare/v1.1.0-submission...v1.2.0-submission
[1.1.0]: https://github.com/aakrisht-26/yubi-challenge-aakrisht/compare/v1.0-submission...v1.1.0-submission
[1.0.0]: https://github.com/aakrisht-26/yubi-challenge-aakrisht/tree/v1.0-submission
