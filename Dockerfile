FROM python:3.12-slim

LABEL org.opencontainers.image.source=https://github.com/tdshaw2000/commute-helper

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Install the exact locked runtime dependencies (no dev tools), then the app itself.
COPY pyproject.toml uv.lock ./
RUN pip install "uv>=0.11,<0.12" \
    && uv export --frozen --no-dev --no-emit-project --format requirements-txt -o /tmp/req.txt \
    && pip install --require-hashes -r /tmp/req.txt \
    && pip uninstall -y uv && rm /tmp/req.txt
COPY commute_helper ./commute_helper
RUN pip install --no-deps .

USER 10001:10001

EXPOSE 8000

# The pull deploy (deploy/pull_deploy.py) waits for this before keeping a new image.
# /healthz never calls an upstream, so a slow RTT or TfL can't fail a deploy.
HEALTHCHECK --interval=10s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"]

# One worker: the cache and the RTT request budget live in this process (design §7).
CMD ["uvicorn", "--factory", "commute_helper.web:create_app_from_env", "--host", "0.0.0.0", "--port", "8000", "--workers", "1"]
