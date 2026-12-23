# The service. The SYRTH wheel is built from a pinned commit of the public
# repository and copied into the build context (it is not on PyPI).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SYRTH_WEB_DATA=/data \
    SYRTH_WEB_HOST=0.0.0.0 \
    SYRTH_WEB_PORT=8765 \
    SYRTH_WEB_TRUST_PROXY=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Runtime analyzer dependencies, then the service's own (Sentry), then SYRTH
# itself. Every install is hash-checked.
COPY requirements-syrth.lock requirements-web.lock ./
RUN pip install --no-cache-dir --require-hashes -r requirements-syrth.lock \
 && pip install --no-cache-dir --require-hashes -r requirements-web.lock

COPY syrth-*.whl ./
RUN pip install --no-cache-dir --no-deps syrth-*.whl

COPY syrth_web ./syrth_web

RUN useradd --uid 1001 --create-home app \
 && mkdir -p /data \
 && chown app /data
USER app

EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=5s CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=4)"
CMD ["python", "-m", "syrth_web.server"]
