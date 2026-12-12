FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PYTHONPATH=/app/src DEBIAN_FRONTEND=noninteractive
WORKDIR /app
# The base image lags behind Debian security fixes (found by the Trivy scan in CI).
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY migrations migrations
COPY src src
# Named volume inherits this owner on first mount, so the unprivileged app can write worklist files.
RUN mkdir /worklists && chown nobody /worklists
USER nobody
HEALTHCHECK --interval=10s --timeout=3s --retries=10 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/health')" || exit 1
CMD ["python", "-m", "usgis", "serve"]
