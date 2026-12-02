"""Check that a job reading the lineage bucket writes small events (run by openlineage-streaming-lineage.sh).

A file stream over 200 files laid out like the bucket (<product>/<env>/<day>/<run>/<ms>.json), with
the platform's transformer (LineageBucketInputs) around the file transport: each event of the read
must list one input and one column-lineage source per field, not one per file. Exits 1 otherwise.
"""

import json
import os
import uuid

from pyspark.sql import SparkSession

EVENTS = "/work/events.jsonl"

for _ in range(20):
    run = str(uuid.uuid4())
    os.makedirs(f"/work/src/audit/uat/2026-12-02/{run}", exist_ok=True)
    for ms in range(10):
        with open(f"/work/src/audit/uat/2026-12-02/{run}/{1796220335529 + ms}.json", "w") as handle:
            handle.write('{"eventType": "START"}')

spark = (
    SparkSession.builder.master("local[2]")
    .appName("lineage-bucket-inputs")
    .config("spark.sql.extensions", "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions")
    .config("spark.sql.catalog.c", "org.apache.iceberg.spark.SparkCatalog")
    .config("spark.sql.catalog.c.type", "hadoop")
    .config("spark.sql.catalog.c.warehouse", "file:/work/wh")
    .config("spark.extraListeners", "io.openlineage.spark.agent.OpenLineageSparkListener")
    .config("spark.openlineage.namespace", "check")
    .config("spark.openlineage.transport.type", "transform")
    .config("spark.openlineage.transport.transformerClass", "local.lakehouse.spark.lineage.LineageBucketInputs")
    .config("spark.openlineage.transport.transformerProperties.namespace", "file")
    .config("spark.openlineage.transport.transport.type", "file")
    .config("spark.openlineage.transport.transport.location", EVENTS)
    .getOrCreate()
)
spark.sparkContext.setLogLevel("ERROR")
spark.sql("CREATE NAMESPACE IF NOT EXISTS c.ns")
spark.sql("CREATE TABLE c.ns.brz (payload STRING, path STRING) USING iceberg")
query = (
    spark.readStream.format("text")
    .option("wholetext", "true")
    .load("file:/work/src/*/*/*/*/*.json")
    .selectExpr("value AS payload", "_metadata.file_path AS path")
    .writeStream.format("iceberg")
    .option("checkpointLocation", "/work/ck")
    .trigger(availableNow=True)
    .toTable("c.ns.brz")
)
query.awaitTermination()
spark.stop()

largest, reads = 0, []
with open(EVENTS) as handle:
    for line in handle:
        largest = max(largest, len(line))
        event = json.loads(line)
        if event["eventType"] != "COMPLETE":
            continue
        for output in event.get("outputs", []):
            if output["name"].endswith("brz") and event.get("inputs"):
                fields = output.get("facets", {}).get("columnLineage", {}).get("fields", {})
                reads.append((len(event["inputs"]), sum(len(field["inputFields"]) for field in fields.values())))
print("inputs, column-lineage sources per read event:", reads, "| largest event %.1f kB" % (largest / 1000))
ok = bool(reads) and all(inputs == 1 and sources <= 2 for inputs, sources in reads)
print("OK: lineage-bucket reads merged into one input" if ok else f"FAILED: per-file inputs remain {reads}")
raise SystemExit(0 if ok else 1)
