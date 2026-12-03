"""Check column lineage of a foreachBatch MERGE from an Iceberg stream (run by openlineage-streaming-lineage.sh).

Spark with the image's OpenLineage listener writes events to a file; a batch-read MERGE and a
stream foreachBatch MERGE (plain, and with a Python UDF) of the same bronze table must all map
every target column from bronze (the platform extension lakehouse-openlineage-streaming). Exits 1 otherwise.
"""

import json
from pyspark.sql import SparkSession
spark = (SparkSession.builder.master("local[2]").appName("exp2")
    .config("spark.sql.extensions", "org.apache.iceberg.spark.extensions.IcebergSparkSessionExtensions")
    .config("spark.sql.catalog.c", "org.apache.iceberg.spark.SparkCatalog").config("spark.sql.catalog.c.type", "hadoop")
    .config("spark.sql.catalog.c.warehouse", "file:/work/wh").config("spark.sql.catalog.c.cache-enabled", "false")
    .config("spark.extraListeners", "io.openlineage.spark.agent.OpenLineageSparkListener")
    .config("spark.openlineage.transport.type", "file").config("spark.openlineage.transport.location", "/work/events.jsonl")
    .config("spark.openlineage.facets.disabled", "[spark_unknown]")
    .config("spark.openlineage.namespace", "exp").getOrCreate())
spark.sparkContext.setLogLevel("ERROR")
spark.sql("CREATE NAMESPACE IF NOT EXISTS c.ns")
spark.udf.register("py_upper", lambda value: value.upper() if value else value, "string")
spark.sql("CREATE TABLE c.ns.brz (k INT, name STRING, ts TIMESTAMP) USING iceberg")
spark.sql("INSERT INTO c.ns.brz VALUES (1, 'a', current_timestamp()), (2, 'b', current_timestamp())")
for t in ("from_batch_read", "from_stream", "from_stream_udf"):
    spark.sql(f"CREATE TABLE c.ns.{t} (k INT, name STRING, ts TIMESTAMP) USING iceberg")
MERGE = "MERGE INTO c.ns.{t} t USING (SELECT k, upper(name) AS name, ts FROM {src}) s ON t.k = s.k WHEN MATCHED THEN UPDATE SET * WHEN NOT MATCHED THEN INSERT *"
spark.sql(MERGE.format(t="from_batch_read", src="c.ns.brz"))
def on_batch(batch, _):
    batch.createOrReplaceTempView("b")
    batch.sparkSession.sql(MERGE.format(t="from_stream", src="b"))


def on_batch_udf(batch, _):  # a Python UDF computes name, as the audit product's silver jobs do
    batch.selectExpr("k", "py_upper(name) AS name", "ts").createOrReplaceTempView("u")
    batch.sparkSession.sql(MERGE.format(t="from_stream_udf", src="u").replace("upper(name)", "name"))


for name, function in (("ck", on_batch), ("ck_udf", on_batch_udf)):
    spark.readStream.format("iceberg").load("c.ns.brz").writeStream.foreachBatch(function).option("checkpointLocation", f"/work/{name}").trigger(availableNow=True).start().awaitTermination()
spark.stop()
RESULTS = {}


def leaves(node, out):
    if isinstance(node, dict):
        cls = node.get("class") or node.get("nodeName")
        kids = node.get("children") or []
        if not kids and cls: out.add(str(cls).split(".")[-1])
        for v in node.values(): leaves(v, out)
    elif isinstance(node, list):
        for v in node: leaves(v, out)
for line in open("/work/events.jsonl"):
    e = json.loads(line)
    for o in e.get("outputs", []):
        target = o["name"].split("/")[-1]
        if target in ("from_batch_read", "from_stream", "from_stream_udf") and e["eventType"] == "COMPLETE":
            cl = o.get("facets", {}).get("columnLineage", {}).get("fields", {})
            plan = e["run"]["facets"].get("spark.logicalPlan", {}).get("plan")
            nodes = set(); leaves(plan, nodes)
            print(target, "inputs:", [i["name"].split("/")[-1] for i in e.get("inputs", [])])
            print("   plan leaves:", sorted(nodes)[:12])
            for f, spec in sorted(cl.items()):
                sources = sorted({(x["name"].split("/")[-1], x["field"], "/".join(filter(None, [(x.get("transformations") or [{}])[0].get("type"), (x.get("transformations") or [{}])[0].get("subtype")]))) for x in spec["inputFields"]})
                print("   ", f, "<-", sources)
                RESULTS.setdefault(target, {})[f] = {s[:2] for s in sources}

EXPECTED = {("brz", "k"), ("brz", "name"), ("brz", "ts")}
failed = [t for t in ("from_batch_read", "from_stream", "from_stream_udf") if {s for f in RESULTS.get(t, {}).values() for s in f if s[0] == "brz"} != EXPECTED]
print("FAILED: no bronze column lineage for " + ", ".join(failed) if failed else "OK: bronze column lineage for the batch, stream and stream-with-Python-UDF MERGE")
raise SystemExit(1 if failed else 0)
