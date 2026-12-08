# Semantic-model MCP server: serves the data products' semantic models to the LibreChat agent.
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# git fetches each product's semantic_models/; take the base's distribution fixes as released.
RUN apt-get update \
 && apt-get upgrade --yes --no-install-recommends \
 && apt-get install --yes --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check --upgrade pip==26.3 setuptools==84.1.0 \
 && pip install --no-cache-dir --disable-pip-version-check -r /app/requirements.txt \
 && pip check
COPY semantic_models_mcp /app/semantic_models_mcp

RUN mkdir -p /var/cache/semantic-models && chown 65532:65532 /var/cache/semantic-models
USER 65532:65532
ENV HOME=/tmp
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=30s --retries=20 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"
CMD ["python", "-m", "semantic_models_mcp.server"]
