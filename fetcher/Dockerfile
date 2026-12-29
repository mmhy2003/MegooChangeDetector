FROM python:3.13-slim AS base
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY pyproject.toml uv.lock ./

FROM base AS test
RUN uv sync --frozen
COPY . .
CMD ["pytest", "-q", "-n", "8"]

FROM base AS production
RUN uv sync --frozen --no-dev --compile-bytecode
COPY server.py unpack.py ./
RUN useradd --system --no-create-home megoo
USER megoo
CMD ["python", "server.py"]
