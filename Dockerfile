FROM python:3.11-slim
COPY --from=ghcr.io/astral-sh/uv:0.11.25 /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd --system sve && useradd --system --gid sve --home /app sve
COPY pyproject.toml uv.lock alembic.ini ./
COPY sve ./sve
COPY migrations ./migrations
COPY docs ./docs
RUN uv sync --locked --no-dev --extra reports --no-cache
ENV PATH="/app/.venv/bin:$PATH"
USER sve
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8000/healthz')"
CMD ["uvicorn", "sve.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-proxy-headers", "--no-access-log"]
