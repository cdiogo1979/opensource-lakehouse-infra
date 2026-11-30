# Component Methods — Airflow Audit Exposure

## K1 `postgres_tls.py`
- `TlsTarget(host, prefix, ca_name, label)`: paths derived as `<prefix>-ca-key.pem`, `<prefix>-ca.crt` (mounts), `<prefix>-server.crt`, `<prefix>-server-key.pem`. Polaris uses `TlsTarget("polaris-db", "polaris-db", "Lakehouse Polaris DB CA", "Polaris database")`; Airflow uses `TlsTarget("airflow-postgres", "airflow-db", "Lakehouse Airflow DB CA", "Airflow database")`.
- `extensions(target) -> str`, `validate(tool, target)`, `issue_server(tool, stage, target, ca_key, ca_cert)`, `prepare(target, credentials, mounts) -> "created" | "renewed" | "valid"`, `main(target) -> int`.

## K7 `audit_catalogs.py`
- `CatalogSpec(name, reader, host, database, ca_file, password_file, state_file, export_database="audit_export")`, with `jdbc_uri` built from it. `POLARIS` reproduces today's values exactly; `AIRFLOW = CatalogSpec("airflow_audit", "airflow_audit_reader", "airflow-postgres", "airflow", "airflow-db-ca.crt", …)`. `SPECS = (POLARIS, AIRFLOW)`; `spec_for(source)`.
- Unchanged signatures, plus a leading `spec` argument:
  - `parse_lock`, `render_lock`, `verify_driver`;
  - `catalog_properties(spec, password, lock)`;
  - `fingerprint(spec, password, lock)`, with input `f"{spec.name}\0{password}\0{sha}"` as today;
  - `plan`, `read_state`, `write_state`;
  - `catalog_exists(runner, spec)`, `ensure_catalog(runner, spec, dry_run=False, …)`, `status_line(runner, spec)`.
- `main(argv)`: `--status` prints one line per spec; `--catalog NAME` limits the run to one.

## K8 grants and model
- `data_products.PLATFORM_SOURCES += ("airflow_audit",)`.
- `starrocks_common.Model.catalog_readers: dict[str, tuple[str, ...]]`, keyed by catalog source (`polaris_audit`, `airflow_audit`), replaces `polaris_audit_readers`.
- `bootstrap-starrocks._audit_catalog_grants(role, spec) -> set[Grant]`: `USAGE` on the catalog and `SELECT ON ALL TABLES IN DATABASE audit_export`. `role_grants` loops over the specs. `ensure_roles` skips (with a warning) the grants of each missing catalog.

## K4 `audit-export-init.sh <drop|apply>`
- Wait for `pg_isready`.
- `drop`: `psql -f audit-export-drop.sql`.
- `apply`: wait (60 × 2 s) for `dag_run`, `task_instance`, `task_instance_history` and `log`, else exit 3; then `psql -f audit-export.sql`. The reader password is read from a secret file with a psql backtick `\set`, as for Polaris.

## K9 `lakehouse.sh`
- `airflow_audit_export <mode>`: `"${AIRFLOW_COMPOSE[@]}" --profile airflow-audit-export run --rm airflow-audit-export-init <mode>`, which warns on failure.
