# Build from the repo root:  docker build -f apps/api/Dockerfile .
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.12 /uv /bin/uv
WORKDIR /app/apps/api
COPY apps/api/pyproject.toml apps/api/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY apps/api ./
COPY data /app/data
RUN uv sync --frozen --no-dev
ENV XPLORE_DATA_DIR=/app/data PATH="/app/apps/api/.venv/bin:$PATH"
EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && uvicorn xplore.main:app --host 0.0.0.0 --port 8000"]
