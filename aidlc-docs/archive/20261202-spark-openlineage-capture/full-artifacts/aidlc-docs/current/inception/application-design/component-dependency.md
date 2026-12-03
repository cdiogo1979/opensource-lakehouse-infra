# Component Dependencies — Spark OpenLineage Capture

```text
L1 jars ─▶ L2 settings ◀─ L3 Airflow (key mount, parent conf) / L4 Jupyter (key mounts)
L6 keys ─▶ L3, L4 (staged credentials files)       L5 bucket ◀─ L6 policies
Spark run ──(S3 put, internal HTTP)──▶ L5 bucket ──(S3 list/get, reader key)──▶ audit product (paired intent)
L7 product model ─▶ L6 reader keys and L4 mounts
```

| Contract | Producer → consumer | Content |
|---|---|---|
| Object key | L2 → audit product | `<product>/<environment>/<yyyy-mm-dd>/<run>/<epoch-ms>.json`, one OpenLineage event (JSON) per object |
| Job namespace | L2 | `lakehouse.<product>.<environment>` |
| Parent | L3 → events | job `<dag_id>.<task_id>` in `lakehouse.<product>.<environment>`, run UUID v5 of (dag, run, task, try) |
| Application id | Spark → events | `spark_applicationDetails.applicationId` = Polaris reports' `app-id` |
| Retention | L5 | 30 days, versioned |
