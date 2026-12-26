FROM python:3.13-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./

FROM base AS test
RUN uv sync --frozen
COPY . .
CMD ["uv", "run", "--no-sync", "pytest", "-q"]

FROM base AS production
RUN uv sync --frozen --no-dev
COPY testsite testsite
CMD ["uv", "run", "--no-sync", "uvicorn", "testsite.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000"]
