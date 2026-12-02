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
