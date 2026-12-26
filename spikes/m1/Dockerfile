FROM python:3.13-slim
# Playwright's bundled Node needs libatomic, which the slim image leaves out.
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.13.7 /uv /bin/uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 HOME=/tmp
WORKDIR /deps
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen
WORKDIR /spike
