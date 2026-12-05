# 9. uv lockfile and digest-pinned Docker images for reproducibility

- Status: accepted
- Date: 2026-12-03 (Step 00, project scaffold; floating Dockerfile frontend removed in Step 07c, [PR #9](https://github.com/aakrisht-26/yubi-challenge-aakrisht/pull/9))

## Context

The challenge requires one command that builds and runs the solution end to end in under 3
minutes, cold build included, strict pinning of every dependency, and no network access at run
time. The evaluator runs it on a machine we do not control, so the same commit has to build the
same environment there, in CI and on the development laptop.

## Decision

- Direct dependencies are pinned with `==` in `pyproject.toml` and the full resolution is locked
  in `uv.lock`; CI and the image install with `uv sync --frozen`.
- Both Docker base images (`python:3.12-slim-bookworm` and the uv image) are pinned by digest.
  The build has two stages: the builder syncs the locked environment with a BuildKit cache mount,
  and the runtime stage copies only the finished virtual environment. No floating Dockerfile
  frontend is used.
- GitHub Actions are pinned by commit SHA. CI times a cold `make run` on every push and fails above
  150 s, below the 180 s limit.

## Alternatives considered

- **pip with a requirements file.** Rejected: it needs a second tool to produce the lock, and
  pip-compile resolves for the platform it runs on, while `uv.lock` is one cross-platform file
  next to `pyproject.toml`.
- **Image tags without digests.** Rejected: tags are mutable, so the same Dockerfile could build a
  different image later.
- **conda.** Rejected: a second package manager and a larger base image for no benefit, since all
  dependencies have wheels.
- **A `# syntax=` line for the Dockerfile frontend.** Removed in Step 07c: it fetches an unpinned
  frontend image at build time. The built-in BuildKit frontend runs the cache mounts.

## Consequences

- The same commit gives the same environment locally, in CI and in the image, and the demo needs
  no network once the image is built.
- Known limitation: a cold build is mostly downloading. On GitHub runners `make run` stays far
  inside the limit, but on a residential link of about 70 KB/s a local cold build took 1361 s, of
  which 287 s pulling the uv image and 873 s downloading wheels. The README gives the two
  `docker pull` commands that remove most of that.
- Known limitation: exact pins do not pick up security fixes on their own. The `supply-chain` CI
  job audits the locked set and writes an SBOM on every push, as a report for manual review.

## Evidence

- [README, quick start](../../README.md#quick-start) (CI runtimes and the slow-link measurement)
  and [reproducibility](../../README.md#reproducibility).
- [README, supply-chain checks](../../README.md#supply-chain-checks).
- `Dockerfile` and `.github/workflows/ci.yml` (job `docker-e2e`) in the repository root.
