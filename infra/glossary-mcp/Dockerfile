# Glossary MCP server: the platform's glossary rules as read-only tools for the Glossary Steward agent.
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Take the base's distribution fixes as released; nothing else is installed from apt.
RUN apt-get update \
 && apt-get upgrade --yes --no-install-recommends \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt /app/requirements.txt
RUN pip install --no-cache-dir --disable-pip-version-check --upgrade pip==26.3 setuptools==84.1.0 \
 && pip install --no-cache-dir --disable-pip-version-check -r /app/requirements.txt \
 && pip check
COPY glossary_mcp /app/glossary_mcp

USER 65532:65532
ENV HOME=/tmp
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=20 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4).status == 200 else 1)"
CMD ["python", "-m", "glossary_mcp.server"]
