# IVE runtime image. Base images are pinned by digest; Python dependencies come from uv.lock.
#
# Two stages: the builder resolves the locked environment into /app/.venv with uv (cache kept in a
# BuildKit cache mount, never in a layer); the runtime stage copies only the finished venv, so
# neither uv nor its cache ships in the final image.

FROM ghcr.io/astral-sh/uv:0.11.26@sha256:3d868e555f8f1dbc324afa005066cd11e1053fc4743b9808ca8025283e65efa5 AS uv

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS builder

COPY --from=uv /uv /usr/local/bin/uv

ENV UV_PYTHON_DOWNLOADS=never \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/app/.venv

WORKDIR /app

# Dependency layer: rebuilt only when pyproject.toml or uv.lock change.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --no-editable

# Project layer: installed into site-packages (non-editable), so the runtime needs no source tree.
COPY README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64 AS runtime

# One BLAS thread per process: the engine's matrices are small, and the demo runs three processes
# at once, so threaded BLAS only adds contention (measured on two cores: demo 47.3 s -> 39.8 s).
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    OPENBLAS_NUM_THREADS=1 \
    OMP_NUM_THREADS=1 \
    PATH="/app/.venv/bin:${PATH}"

# User and writable output directory exist before the venv is copied; no recursive chown.
RUN useradd --create-home --uid 10001 ive \
    && mkdir -p /app/out \
    && chown ive:ive /app/out

WORKDIR /app

# The venv stays root-owned and read-only for the runtime user.
COPY --from=builder /app/.venv /app/.venv

USER ive

# Port of `ivengine serve` (README, "Run as a service"); the default command is still the demo.
EXPOSE 8000

ENTRYPOINT ["/app/.venv/bin/ivengine"]
CMD ["demo"]
