# Metabase sync (compose.metabase.yml): pushes the data products' semantic models and the
# Keycloak-derived groups and permissions into Metabase. Built from the repository root so
# it installs the semantic models package shared with the LibreChat agent; the context is
# limited by Dockerfile.dockerignore next to this file.
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# git fetches each product's semantic_models/; take the base's distribution fixes as released.
RUN apt-get update \
 && apt-get upgrade --yes --no-install-recommends \
 && apt-get install --yes --no-install-recommends git ca-certificates \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY infra/metabase/sync/requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check --upgrade pip==26.3 setuptools==84.1.0 \
 && pip install --no-cache-dir --disable-pip-version-check -r /app/requirements.txt \
 && pip check
COPY infra/semantic-models-mcp/semantic_models_mcp /app/semantic_models_mcp
COPY infra/metabase/sync/metabase_sync /app/metabase_sync

RUN mkdir -p /var/lib/metabase-sync && chown 65532:65532 /var/lib/metabase-sync
USER 65532:65532
ENV HOME=/tmp
CMD ["python", "-m", "metabase_sync"]
