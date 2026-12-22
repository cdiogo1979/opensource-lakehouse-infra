#!/usr/bin/env bash
set -euo pipefail

# Run the glossary MCP server's tests inside its own image, which holds the pinned
# MCP SDK (the server-level tests skip without it). pytest and Hypothesis (pinned as
# in tests/requirements-pbt.txt) go to a throwaway directory in the container; the
# repository is mounted read-only. Extra arguments go to pytest.
cd "$(dirname "$0")/../.."
image="${GLOSSARY_MCP_IMAGE:-local/lakehouse-glossary-mcp:1.0.0}"
pins="$(grep -E '^(pytest|hypothesis)==' tests/requirements-pbt.txt | tr '\n' ' ')"
docker run --rm --network bridge -v "$PWD:/src:ro" -w /src \
  -e PYTHONDONTWRITEBYTECODE=1 -e HOME=/tmp -e PINS="$pins" "$image" sh -c '
    pip install --quiet --disable-pip-version-check --target /tmp/deps $PINS >/dev/null &&
    cd /tmp && PYTHONPATH=/tmp/deps python -m pytest -q -p no:cacheprovider --rootdir /src \
      /src/tests/glossary_mcp "$@"' sh "$@"
