"""Spark lineage wiring (intent 20261202-spark-openlineage-capture): image, Compose, start, status, product scripts."""

import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
DOCKERFILE = (ROOT / "infra/spark-runtime/Dockerfile").read_text()
LOCK = (ROOT / "infra/spark-runtime/openlineage.lock").read_text()
LAKEHOUSE = (ROOT / "scripts/lakehouse.sh").read_text()
AIRFLOW = yaml.safe_load((ROOT / "compose.airflow.yml").read_text())


def test_the_image_fetches_exactly_the_locked_openlineage_jars_and_checks_them():
    entries = [line.split() for line in LOCK.splitlines() if line and not line.startswith("#")]
    assert [name for _, name in entries] == ["openlineage-spark_2.12-1.55.0.jar", "transports-s3-1.55.0.jar"]
    assert all(re.fullmatch(r"[0-9a-f]{64}", sha) for sha, _ in entries)
    for artifact in ("io.openlineage:openlineage-spark_2.12:1.55.0", "io.openlineage:transports-s3:1.55.0"):
        assert f"-Dartifact={artifact}" in DOCKERFILE
    assert "sha256sum --check --strict" in DOCKERFILE and "--strict-checksums" in DOCKERFILE.split("io.openlineage:openlineage-spark")[0].rsplit("RUN", 1)[1]
    assert "COPY --from=token-provider-build /build/openlineage/openlineage-spark_2.12-1.55.0.jar /build/openlineage/transports-s3-1.55.0.jar /opt/spark/jars/" in DOCKERFILE


def test_the_scheduler_sees_the_staged_lineage_folders():
    scheduler = AIRFLOW["services"]["airflow-scheduler"]
    assert "${LAKEHOUSE_LINEAGE_KEYS_HOST_DIR:?Set by scripts/lakehouse.sh}:/run/secrets/lineage-keys:ro" in scheduler["volumes"]
    assert "${LAKEHOUSE_LINEAGE_READER_KEYS_HOST_DIR:?Set by scripts/lakehouse.sh}:/run/secrets/lineage-reader-keys:ro" in scheduler["volumes"]
    assert scheduler["environment"]["LAKEHOUSE_LINEAGE_KEYS_HOST_DIR"] == "${LAKEHOUSE_LINEAGE_KEYS_HOST_DIR:?Set by scripts/lakehouse.sh}"


def test_start_sets_up_lineage_after_rustfs_and_warns_on_failure():
    start = LAKEHOUSE[LAKEHOUSE.index("start_stack() {"):]
    rustfs = start.index("wait_for_services keycloak-db polaris-db rustfs ldap")
    step = start.index("python3 infra/rustfs/bootstrap-lineage.py ||")
    assert rustfs < step < start.index("polaris-schema-init")
    assert "WARNING: Spark lineage storage was not set up" in start
    assert start.index("prepare_lineage_dirs") < start.index('"${COMPOSE[@]}" build jupyterhub')


def test_status_rotation_and_product_scripts():
    assert "python3 infra/rustfs/bootstrap-lineage.py --status" in LAKEHOUSE
    assert "rotate-lineage-keys) require_tools; python3 infra/rustfs/bootstrap-lineage.py --rotate" in LAKEHOUSE
    assert "python3 infra/rustfs/bootstrap-lineage.py\n" in (ROOT / "scripts/bootstrap-default-product.sh").read_text()
    assert 'python3 infra/rustfs/bootstrap-lineage.py "${product[@]}"' in (ROOT / "scripts/operations/create-data-product.sh").read_text()
    assert 'python3 infra/rustfs/bootstrap-lineage.py --remove "${product[@]}"' in (ROOT / "scripts/operations/remove-data-product.sh").read_text()


# --- Column lineage extension (infra/spark-openlineage-streaming) ------------------------

EXTENSION = ROOT / "infra/spark-openlineage-streaming"


def test_the_image_builds_and_installs_the_column_lineage_extension():
    assert "AS openlineage-extension-build" in DOCKERFILE and "COPY infra/spark-openlineage-streaming/src ./src" in DOCKERFILE
    assert "COPY --from=openlineage-extension-build /build/target/lakehouse-openlineage-streaming.jar /opt/spark/jars/lakehouse-openlineage-streaming.jar" in DOCKERFILE
    service = (EXTENSION / "src/main/resources/META-INF/services/io.openlineage.spark.api.OpenLineageEventHandlerFactory").read_text().strip()
    assert service == "local.lakehouse.spark.lineage.StreamingLineageEventHandlerFactory"


def test_the_extension_compiles_against_the_image_versions_and_provides_nothing_else():
    pom = (EXTENSION / "pom.xml").read_text()
    spark = re.search(r"FROM apache/spark:(\d+\.\d+\.\d+)-", DOCKERFILE).group(1)
    assert f"<spark.version>{spark}</spark.version>" in pom and "<openlineage.version>1.55.0</openlineage.version>" in pom
    assert "openlineage-spark_2.12-1.55.0.jar" in LOCK and "<iceberg.version>1.10.2</iceberg.version>" in pom
    assert pom.count("<scope>provided</scope>") == pom.count("<dependency>") == 3


def test_the_visitor_covers_streaming_reads_and_python_udfs_and_never_throws():
    source = (EXTENSION / "src/main/java/local/lakehouse/spark/lineage/StreamingRelationColumnLineageVisitor.java").read_text()
    for node in ("StreamingDataSourceV2Relation", "LogicalRDD", "BaseEvalPython", "SparkInputPartition", "PlanUtils3.getDatasetIdentifier"):
        assert node in source
    assert source.count("catch (Exception | LinkageError error)") == 2


def test_the_transformer_merges_lineage_bucket_inputs_and_is_the_s3_transports_wrapper():
    source = (EXTENSION / "src/main/java/local/lakehouse/spark/lineage/LineageBucketInputs.java").read_text()
    assert "implements EventTransformer" in source and "catch (Exception | LinkageError error)" in source and "return event;" in source
    spark = (ROOT / "infra/workload-python/python/lakehouse_spark.py").read_text()
    assert '"spark.openlineage.transport.type": "transform"' in spark and '"spark.openlineage.transport.transport.type": "s3"' in spark
    assert 'LINEAGE_TRANSFORMER = "local.lakehouse.spark.lineage.LineageBucketInputs"' in spark
