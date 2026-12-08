#!/usr/bin/env bash
set -euo pipefail

# Run the agent's StarRocks MCP tests inside its image, where the upstream
# server is importable, so the tool list check runs too. pytest and Hypothesis
# (pinned as in tests/requirements-pbt.txt) go to a throwaway directory; the
# repository is mounted read-only. No StarRocks is contacted. Extra arguments go
# to pytest.
cd "$(dirname "$0")/../.."
image="${STARROCKS_MCP_IMAGE:-local/lakehouse-starrocks-mcp:058051b}"
pins="$(grep -E '^(pytest|hypothesis)==' tests/requirements-pbt.txt | tr '\n' ' ')"
docker run --rm --network bridge -v "$PWD:/src:ro" -w /tmp --entrypoint sh \
  -e PYTHONDONTWRITEBYTECODE=1 -e HOME=/tmp -e PINS="$pins" -e STARROCKS_HOST=starrocks-fe "$image" -c '
    pip install --quiet --disable-pip-version-check --target /tmp/deps $PINS >/dev/null &&
    PYTHONPATH="/tmp/deps:$PYTHONPATH" python -m pytest -q -p no:cacheprovider --rootdir /src \
      /src/tests/starrocks_mcp "$@"' sh "$@"
