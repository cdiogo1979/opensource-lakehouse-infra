#!/usr/bin/env bash
set -euo pipefail

# The platform's OpenLineage extension in the Spark runtime image (local Iceberg catalog, file
# transport): column lineage of stream foreachBatch MERGEs, and small events for a job reading the
# lineage bucket. Exits 1 when either check fails.
cd "$(dirname "$0")/../.."
image="${LAKEHOUSE_SPARK_IMAGE:-local/lakehouse-spark-runtime:3.5.9_1.10.2}"
docker run --rm --tmpfs /work:exec,mode=1777 -v "$PWD/scripts/verify/openlineage_streaming_lineage.py:/check.py:ro" \
  "$image" /opt/spark/bin/spark-submit /check.py 2>&1 | grep -E '^(from_|    |OK|FAILED)'
docker run --rm --tmpfs /work:exec,mode=1777 -v "$PWD/scripts/verify/openlineage_bucket_inputs.py:/check.py:ro" \
  "$image" /opt/spark/bin/spark-submit /check.py 2>&1 | grep -E '^(inputs, |OK|FAILED)'
