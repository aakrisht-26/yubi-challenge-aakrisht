# Development container (VS Code Dev Containers, GitHub Codespaces). Same digest-pinned Python base
# and uv image as the runtime Dockerfile; the project environment is created by postCreateCommand
# (uv sync --frozen) in the workspace, so this image holds only the tools.

FROM ghcr.io/astral-sh/uv:0.11.26@sha256:3d868e555f8f1dbc324afa005066cd11e1053fc4743b9808ca8025283e65efa5 AS uv

FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

COPY --from=uv /uv /uvx /usr/local/bin/

# git for source control inside the container, make for the Makefile targets.
RUN apt-get update \
    && apt-get install -y --no-install-recommends git make \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --create-home --shell /bin/bash --uid 1000 vscode

ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy

USER vscode
