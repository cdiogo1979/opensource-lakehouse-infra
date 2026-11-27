# Build Instructions — Polaris Audit Capture

1. `git switch polaris-audit-capture` in `opensource-lakehouse-infra`.
2. `./scripts/lakehouse.sh start` (no separate build step): it runs `prepare-runtime.py` (login passwords, purge pgpass, `polaris-db` certificates, Polaris capture keys), rebuilds the Spark runtime and Jupyter images (`lakehouse_spark` without the reporting override), restarts `polaris-db` with TLS, recreates Polaris when its properties changed, runs `polaris-audit-export-init`, starts `polaris-audit-purge`, and recreates the StarRocks FE and BE (driver and CA mounts, network `polaris-audit`) before the StarRocks bootstrap creates the catalog `polaris_audit`.
3. Apply the product file so the grants follow: `scripts/operations/create-data-product.sh data-products/audit.yaml` (or `python3 infra/starrocks/bootstrap-starrocks.py`); `start` already applies them when it creates the catalog.
4. Airflow: `./scripts/lakehouse.sh start-airflow` picks up the rebuilt Spark runtime image for runs (`start` builds it).

Requirements: Docker, Compose V2, Python 3, OpenSSL, network access to PyPI for the image builds (a PyPI read timeout failed the first build on 2026-11-26; rerun).
