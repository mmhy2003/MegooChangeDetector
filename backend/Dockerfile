FROM python:3.13-slim AS base
# Playwright's bundled Node needs libatomic, which the slim image leaves out.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY pyproject.toml uv.lock ./

FROM base AS test
RUN uv sync --frozen
COPY . .
CMD ["pytest", "-q", "-n", "8", "--ignore", "tests/pages", "--ignore", "tests/solver"]

FROM base AS production
RUN uv sync --frozen --no-dev
COPY alembic.ini ./
COPY migrations migrations
COPY app app
RUN useradd --system --no-create-home megoo && install -d -o megoo /data/pictures
USER megoo
# Only Caddy can reach this port, so its word on the visitor's address can be trusted.
# No access log: it would bury the setup code, and says little about a one-person app.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips='*' --no-access-log --timeout-graceful-shutdown 5"]
