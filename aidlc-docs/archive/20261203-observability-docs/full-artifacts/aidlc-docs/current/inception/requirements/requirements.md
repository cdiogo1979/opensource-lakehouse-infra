# Requirements — Observability Docs (`20261203-observability-docs`)

User: "create a small intent, to focus on updating the documentation of the platform focusing on the observability. also enrich the documentation of the observability data product as needed". Paired with opensource-lakehouse-audit-dp `20261203-observability-product-docs`.

Today each signal is documented where its component is (StarRocks, Polaris and Airflow audit sections, Spark lineage, run hygiene, `status`), and "Observability" appears only as a proposed metrics and logging stack in Future work. No page says what the platform records about itself, how long, who can read it, and how the signals connect.

## FR-1 Observability reference page
A new `docs/reference/observability.md`, linked from the README, operations and the platform admin journey:
1. **Signals**: one table of everything recorded: StarRocks statements and logins, Polaris catalog events and Iceberg scan and commit reports, Airflow DAG runs, task tries and audit log, Spark lineage (OpenLineage), Airflow task logs, container health and `status` lines. For each: what it holds, where it lands, retention, who can read it (platform source grants), and the data product that loads it (`audit`).
2. **How the signals connect**: the keys that join them: Spark application ID (lineage events and Polaris reports), Airflow DAG and task (lineage root, `LAKEHOUSE_JOB_NAME`, `copy_task`, task tries), user and service principals (StarRocks, Polaris, Airflow), tables (catalog, namespace, table).
3. **Investigating common problems**: short runbooks from the incidents met so far: slow or retried runs (API stalls, killed attempts, CPU), runs failing after the machine slept (expired storage credentials), RustFS credential refusals and disk-permit waits, lineage missing or too large, views not refreshing.
4. **Health and status**: what `./scripts/lakehouse.sh status` and `airflow-status` report, line by line.

## FR-2 Existing pages
- README: an Observability entry under the reference list; Future work's "Observability" states what already exists and keeps the proposed metrics, dashboards, logs and traces as future work.
- `docs/future-work.md`: the same distinction.
- Platform admin journey: an "investigate a problem" step pointing to FR-1.
- Component pages (StarRocks, Polaris, Airflow, Spark lineage, RustFS, operations, limitations): link to FR-1; correct anything stale found while writing it.

## Non-functional
- Documentation only; no behaviour change.
- Facts (retention, schedules, names, status lines) checked against the code and the running platform.
- No secrets, passwords, keys or private endpoints in examples.
- Style as the existing docs (who it's for, back link, short sections).

## Out of scope
A metrics, dashboards, central logs or traces stack (stays future work).
