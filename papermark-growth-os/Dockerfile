# Papermark server. Self-contained: build from this folder.
#   docker build -t papermark .
#   docker run -p 8787:8787 -e DATABASE_URL=... -e APP_PASSWORD=... papermark
# All data lives in Postgres (DATABASE_URL), so the container's disk can be thrown away on every deploy.
# bookworm (Debian 12): a distro playwright --with-deps officially supports
FROM python:3.11-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.11.25 /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOST=0.0.0.0 PORT=8787
WORKDIR /app
RUN groupadd --system app && useradd --system --gid app --home /app app
COPY requirements.txt ./
# Chromium in a shared path: the morning 90-Day Plan replan (replan_job.py) and optional page rendering use it
ENV PLAYWRIGHT_BROWSERS_PATH=/ms-playwright
# libatomic1: Playwright's bundled node driver needs it and the slim image lacks it (exit 127 without it)
RUN apt-get update && apt-get install -y --no-install-recommends libatomic1 && rm -rf /var/lib/apt/lists/* \
 && uv pip install --system --no-cache -r requirements.txt && playwright install --with-deps chromium
COPY . .
RUN rm -rf .venv && mkdir -p data && chown app:app data
USER app
EXPOSE 8787
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import os, urllib.request; urllib.request.urlopen('http://localhost:%s/healthz' % os.environ['PORT'])"
# one process on purpose: the scheduler (recurring audits, reports, alerts) runs inside it
CMD ["python", "server.py"]
