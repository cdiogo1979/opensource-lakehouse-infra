# Component Dependencies — Airflow Audit Exposure

```text
prepare-runtime (K6 reader pw, K1 certs) ──> StarRocks FE/BE mounts (CA) + K7 catalog airflow_audit ──> K8 grants
start-airflow (K9): K6 pgpass, K1 ──> airflow-postgres (K2, K5) ──> K4 drop ──> airflow-init migrate ──> K4 apply (K3)
audit-dp bronze ──> airflow_audit.audit_export.* ──(K5, TLS)──> airflow-postgres views (K3)
```

| From | To | Contract |
|---|---|---|
| K3 views | audit-dp C3 bronze | AD-1 of the audit-dp intent: names, columns, types (UTC `timestamp`, text, `bigint` ms) |
| K1 | K2, K7 | file names `airflow-db-server.crt`, `airflow-db-server-key.pem`, `.runtime/container-mounts/airflow-db-ca.crt` |
| K6 | K3, K7 | `airflow-audit-reader-password` (both); `airflow-audit-pgpass` (K4 only) |
| K7 | K8 | catalog exists before grants; grants re-applied after a (re)create |
| K5 | K2, StarRocks | network `lakehouse-local_airflow-audit`, internal |
| Airflow schema | K3 | Airflow 3.3.2 (alembic `d2f4e1b3c5a7`); an upgrade that changes a used column fails `apply` with a warning until the view SQL is updated |
