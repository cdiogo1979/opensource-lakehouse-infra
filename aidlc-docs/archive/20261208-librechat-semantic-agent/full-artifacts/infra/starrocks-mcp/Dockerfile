# StarRocks MCP server for the LibreChat data agent: the upstream server at a
# pinned commit, started by lakehouse_starrocks_mcp.py (OAuth2 per person,
# read tools only, guarded read_query). See docs/reference/librechat-agent.md.
FROM python:3.12-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ARG UPSTREAM_COMMIT=058051be37b06dbe702cd34b86f18120318aa9a2
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

RUN apt-get update \
    && apt-get upgrade --yes --no-install-recommends \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /opt/lakehouse/requirements.txt
RUN pip install pip==26.3 setuptools==84.1.0 \
    && pip install -r /opt/lakehouse/requirements.txt \
    && pip check

ADD --keep-git-dir=false https://github.com/StarRocks/mcp-server-starrocks.git#${UPSTREAM_COMMIT} /opt/upstream
COPY sql_guard.py lakehouse_starrocks_mcp.py /opt/lakehouse/

ENV PYTHONPATH=/opt/lakehouse:/opt/upstream/src \
    HOME=/tmp \
    STARROCKS_AUTH_MODE=oauth2 \
    STARROCKS_MCP_MAX_ROWS=500 \
    STARROCKS_MCP_OUTPUT_DIR=/tmp/starrocks-mcp-output \
    STARROCKS_CHART_OUTPUT_DIR=/tmp
USER 65532:65532
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --retries=12 --start-period=20s \
  CMD ["python", "-c", "import socket; socket.create_connection(('127.0.0.1', 8000), 2).close()"]
CMD ["python", "-m", "lakehouse_starrocks_mcp", "--mode", "streamable-http", "--host", "0.0.0.0", "--port", "8000"]
