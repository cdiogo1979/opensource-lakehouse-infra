# Requirements — Broker Run Reconcile (`20261205-broker-run-reconcile`)

**Request:** "open an infra intent for the broker fix": a finished Airflow run must free its broker slot, and the active slots must be visible.

## Cause (measured 2026-12-05)

- Every run of every DAG failed from about 19:00 UTC on 2026-12-04 to 18:41 UTC on 2026-12-05, roughly 23 hours with no audit or TPC-H loads.
- Each run failed at its first task, `create_cluster`. The broker answered `429 capacity_exhausted`, and its metrics showed 126 such rejections.
- The broker allows `AIRFLOW_BROKER_MAX_ACTIVE_RUNS=10` active runs. It frees a slot in two cases only:
  - a `DELETE /v1/runs/{handle}`, sent by `stop_cluster`, by `create_cluster` after a startup error, or by the MV deploy;
  - the expiry, after `AIRFLOW_BROKER_MAX_RUN_SECONDS=86400`.
- On the night of 2026-12-04 the Mac slept repeatedly while runs were in flight, and tasks ran for hours. A run whose task is killed by a heartbeat timeout, or whose `create_cluster` dies after registering and before it pushes the run handle, never sends the `DELETE`. The knowledge base already records this ("a `stop_cluster` killed by a heartbeat timeout leaves the container (and its broker registration until expiry)").
- Ten such registrations filled every slot. Each new registration was refused, so nothing could run again until the expiries, up to 24 hours later.
- Nothing showed the cause:
  - the broker logs no line for a 429;
  - it has no way to list its registrations;
  - its state lives only in memory.

  The fix on 2026-12-05 was restarting the broker, which drops every registration.
- The leftover Spark container `lakehouse-audit-main-airflow_audit-656bc81ddd02` (run `scheduled__2026-12-04T23:35:00+00:00`) came from the same night.

## Functional requirements

- **FR-1: Release when the run is over.** The broker revokes an `ACTIVE` registration when Airflow reports its DAG run in a final state (`success` or `failed`), or no longer has the run (404). It asks the Airflow API: `GET /api/v2/dags/{dag_id}/dagRuns/{run_id}`, with the Viewer token it already uses for the bundle check. A revoked registration behaves exactly like one revoked by `DELETE`:
  - its status is `REVOKED`, with a reason;
  - its capability is wiped;
  - renewal answers 409;
  - a replayed registration for the same `{dag_id, run_id}` answers 409.
- **FR-2: When to check.**
  - **Before a 429:** a registration that would be refused for capacity first reconciles the active registrations, and is refused only if every slot is still held by an unfinished run.
  - **Periodically:** a background sweep runs every `AIRFLOW_BROKER_RECONCILE_SECONDS` (default 300 seconds; 0 turns it off), so slots and the gauge are right between registrations.
- **FR-3: Fail safe.** If Airflow can't be reached, or answers with an error other than 404, the broker keeps the registration. It never revokes on uncertainty. A registration younger than a 60-second grace period is never reconciled, which covers the moment between registering and the run being visible. Expiry stays the backstop.
- **FR-4: Visibility.**
  - (a) A `GET /v1/runs` endpoint, behind the control credential, lists the active registrations: `dag_id`, `run_id`, `created_at` and `expires_at`. It never returns a handle, capability or token.
  - (b) A gauge, `airflow_broker_active_runs`, and a counter, `airflow_broker_reconciled_total{reason}`, with reasons `success`, `failed` and `missing`.
  - (c) A log line for each 429 that names the capacity and the oldest active `dag_id`/`run_id`, and one for each reconciled revocation.
  - (d) The `create_cluster` error for a 429 says the broker's run capacity is full, rather than the generic suppressed message, so the Airflow task log shows the cause.
- **FR-5: Contract and docs.**
  - `openapi.yaml` documents `GET /v1/runs`.
  - The knowledge base and `docs/` describe the release rule, the sweep and how to list active runs.
  - The knowledge note "registration until expiry" is replaced by the reconcile rule.
- **FR-6: Tests.** Broker tests cover:
  - release on `success`, `failed` and 404;
  - no release while the run is `queued` or `running`, on an Airflow error, or inside the grace period;
  - reconcile-before-429, with one finished run among ten, leading to 201;
  - the listing's fields and its required credential;
  - the gauge.

## Out of scope

- Persisting registrations across broker restarts. A restart still drops every registration, which fails safe for runs, and that is how today's outage was cleared.
- Changing `AIRFLOW_BROKER_MAX_ACTIVE_RUNS` or `AIRFLOW_BROKER_MAX_RUN_SECONDS`. With FR-1 the 24-hour lifetime is only the backstop for runs Airflow can't answer about.
- The Airflow 3.3.2 DAG-processor re-parse loop that followed the same sleep. It's a separate upstream issue, and a processor restart cleared it.

## Apply

- Rebuild and recreate `airflow-token-broker` only. That drops the current registrations, so it should be done while no run is in flight (check `GET /v1/runs` or Airflow).
- If `create_cluster`'s error text changes (FR-4d), the scheduler picks the factory up from the main checkout. Recreate the Airflow services with `start-airflow` after fast-forwarding main.

## Extensions

| Extension | Decision | Note |
|---|---|---|
| Security Baseline | Yes | The listing is behind the control credential and returns no handle, capability or token. Reconcile uses the existing Viewer identity, read-only. No new secret. |
| Resiliency Baseline | No (PoC) | — |
| Property-Based Testing | No | — |
