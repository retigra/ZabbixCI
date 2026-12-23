FROM ghcr.io/astral-sh/uv:python3.13-bookworm-slim AS builder

ENV UV_COMPILE_BYTECODE=1
ENV UV_LINK_MODE=copy

RUN apt-get update && apt-get install -y git && apt-get clean

WORKDIR /app

# Install dependencies before copying source for better layer caching
RUN --mount=type=cache,target=/root/.cache/uv \
    --mount=type=bind,source=uv.lock,target=uv.lock \
    --mount=type=bind,source=pyproject.toml,target=pyproject.toml \
    uv sync --frozen --no-install-project --no-dev

# Copy the full repository, setuptools_scm resolves the version from .git and
# reports a development version when tracked files are missing
COPY . /app

# Install the project non-editable, the runtime stage only receives the .venv
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable


FROM python:3.13-slim

LABEL org.opencontainers.image.source=https://github.com/retigra/ZabbixCI
LABEL org.opencontainers.image.title="ZabbixCI"
LABEL org.opencontainers.image.description="Source control for Zabbix templates in Git"
LABEL org.opencontainers.image.documentation=https://retigra.github.io/ZabbixCI/
LABEL org.opencontainers.image.licenses=AGPL
LABEL org.opencontainers.image.vendor="Retigra"
LABEL org.opencontainers.image.authors="info@retigra.nl"

RUN apt-get update && apt-get install -y git imagemagick && apt-get clean

COPY --from=builder /app/.venv /app/.venv

ENV PATH="/app/.venv/bin:$PATH"

ENTRYPOINT ["zabbixci"]
