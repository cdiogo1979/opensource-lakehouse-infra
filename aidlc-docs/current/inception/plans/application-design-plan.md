# Application Design Plan — Airflow Audit Exposure

Requirements decisions (Q1–Q3) fix the network, upgrade handling and code reuse. The remaining design choices, answered with the recommended option under the user's standing instruction ("consider recommended actions approved and proceed"), listed in the approval message:

## Q1 How the export SQL reaches the database
A) A one-shot service `airflow-audit-export-init` (Postgres image, `airflow-internal`, connects as `airflow` with a pgpass), run with `docker compose run --rm` in mode `drop` before migration and `apply` after. Fresh mounts every run, as `polaris-audit-export-init` does.
B) `docker exec` into `airflow-postgres` with the SQL mounted in it
X) Other

[Answer]: A (B mounts single files into a long-running container, and a file replaced by git leaves the container with the old copy)

## Q2 Postgres TLS entrypoint
A) A separate `infra/airflow/airflow-postgres-entrypoint.sh` (20 lines, same steps as `polaris-db-entrypoint.sh`), so `polaris-db` isn't recreated
B) One shared entrypoint for both (recreates `polaris-db`)
X) Other

[Answer]: A

## Q3 Shared catalog code shape
A) `infra/starrocks/audit_catalogs.py`: a `CatalogSpec` per source (`POLARIS`, `AIRFLOW`) and the lifecycle functions taking a spec. `polaris_audit_catalog.py` is removed; the bootstrap and `status` loop over the specs. The Polaris fingerprint input and properties are unchanged, so no recreate.
B) Keep `polaris_audit_catalog.py` and import it from a new Airflow module
X) Other

[Answer]: A

## Q4 Shared certificate code shape
A) `scripts/setup/postgres_tls.py`: a `TlsTarget` (host, file prefix, CA name, label) and `prepare(target)`. `prepare-polaris-db-certificates.py` and the new `prepare-airflow-db-certificates.py` become 10-line wrappers. Polaris file names are unchanged.
B) One script with a `--target` flag
X) Other

[Answer]: A

## Plan
- [x] Components and responsibilities (`components.md`)
- [x] Methods (`component-methods.md`)
- [x] Services and orchestration (`services.md`)
- [x] Dependencies and data flow (`component-dependency.md`)
- [x] Consolidated design and Security compliance (`application-design.md`)
