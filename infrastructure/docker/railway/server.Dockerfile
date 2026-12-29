# Build with the repository root as context. No Docker daemon runs inside the web service.
FROM node:24-bookworm-slim AS reader
WORKDIR /reader
COPY app/tools/document_reader/node/package*.json ./
RUN npm ci --omit=optional --ignore-scripts --no-audit --no-fund

FROM python:3.12-slim-trixie
COPY --from=ghcr.io/astral-sh/uv:0.11.26 /uv /usr/local/bin/uv
COPY --from=reader /usr/local/bin/node /usr/local/bin/node
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates chromium fonts-noto-cjk git tini util-linux \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --uid 10001 --create-home --shell /usr/sbin/nologin staging
WORKDIR /app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 ANONYMIZED_TELEMETRY=false
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project --no-cache

COPY app/ app/
COPY --from=reader /reader/node_modules/ app/tools/document_reader/node/node_modules/
RUN uv sync --locked --no-dev --no-cache && mkdir /app/data
COPY --chmod=755 infrastructure/docker/railway/start.sh /usr/local/bin/start-staging
ENV HOME=/home/staging PATH="/app/.venv/bin:${PATH}"
ENTRYPOINT ["/usr/bin/tini", "--", "/usr/local/bin/start-staging"]
