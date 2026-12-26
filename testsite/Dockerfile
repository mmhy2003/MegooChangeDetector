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
# Browsers only tell some things about themselves over https. The certificate is worthless on purpose.
RUN openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj /CN=testsite -keyout /tmp/key.pem -out /tmp/cert.pem 2> /dev/null
CMD ["sh", "-c", "uv run --no-sync uvicorn testsite.app:create_app --factory --host 0.0.0.0 --port 8443 --ssl-keyfile /tmp/key.pem --ssl-certfile /tmp/cert.pem --log-level warning & exec uv run --no-sync uvicorn testsite.app:create_app --factory --host 0.0.0.0 --port 8000"]
