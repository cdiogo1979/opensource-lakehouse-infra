#!/usr/bin/env bash
set -euo pipefail

# Column lineage of a stream foreachBatch MERGE in the Spark runtime image: a local Iceberg
# catalog, the image's OpenLineage listener with a file transport, nothing else. Exits 1 when
# the stream MERGE doesn't map its columns from the bronze table.
cd "$(dirname "$0")/../.."
image="${LAKEHOUSE_SPARK_IMAGE:-local/lakehouse-spark-runtime:3.5.9_1.10.2}"
docker run --rm --tmpfs /work:exec,mode=1777 -v "$PWD/scripts/verify/openlineage_streaming_lineage.py:/check.py:ro" \
  "$image" /opt/spark/bin/spark-submit /check.py 2>&1 | grep -E '^(from_|    |OK|FAILED)'
