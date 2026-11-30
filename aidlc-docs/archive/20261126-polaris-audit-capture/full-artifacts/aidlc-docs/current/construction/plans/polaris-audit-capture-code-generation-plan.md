# Code Generation Plan — Polaris Audit Capture (U2, U3, U1, docs)

Intent `20261126-polaris-audit-capture`. Single source of truth for Code Generation. Design: [application design](../../inception/application-design/application-design.md) (K1–K14, PD-1–PD-9), [functional design](../polaris-audit-capture/functional-design/) (F1–F9, BR-1–BR-23). Branch `polaris-audit-capture`. Approved under the user's standing instruction "proceed and considered recommended actions approved" (2026-11-26).

## Context
- Patterns followed: `prepare-starrocks-certificates.py` (TLS material), `merge_managed_properties` / `stage_readonly_mount` (runtime files), `polaris-schema-init` (one-shot Postgres service), the scheduled reconciler (loop service with a last-success health check), `audit_capture.py` (vendored artifact with a lock, non-fatal bootstrap step), `platform_sources` and `plan_grants` (declared grants).
- Driver: PostgreSQL JDBC **42.7.14** (Maven Central, 2026-10-07, BSD-2-Clause; SHA-1 checked against Maven Central; SHA-256 `73914527…512332c`). 42.7.15 (3 days old) not taken.
- Not in this stage: live checks, image rebuilds (Build and Test); pushing (Deploy).

## Steps
### U2 `polaris-db-export`
- [ ] **1** `scripts/setup/prepare-polaris-db-certificates.py` (F4, BR-6); called from `prepare-runtime.py` with the other TLS scripts.
- [ ] **2** `prepare-runtime.py`: reader and purge passwords (K7); their pgpass-style files for the purge service and the export init.
- [ ] **3** `infra/polaris/polaris-db-entrypoint.sh`, `infra/polaris/pg_hba.conf` (F5, BR-7, BR-8); `compose.core.yml` polaris-db: entrypoint, command, mounts.
- [ ] **4** `infra/polaris/audit-export.sql`, `infra/polaris/audit-export-init.sh`; service `polaris-audit-export-init` (profile `audit-export-init`) (F6, BR-9–BR-13, BR-17).
- [ ] **5** `infra/polaris/audit-purge.sql`, `infra/polaris/audit-purge.sh`; service `polaris-audit-purge` with health check (F7, BR-14–BR-16).
- [ ] **6** `scripts/lakehouse.sh`: export init after Polaris (warn and continue), purge up, stop and status (F9, BR-22).
- [ ] **7** Tests: certificate script (fake openssl paths: modes, refusal of partial material), `pg_hba` order, SQL contract (realm variable, no `realm_id` exposed, grants, one transaction, no secret literal), compose contract (mounts read-only, networks, profiles, health), purge SQL bounds.

### U3 `starrocks-polaris-catalog`
- [ ] **8** `infra/starrocks/drivers/postgresql-42.7.14.jar` + `postgresql.lock`; `compose.starrocks.yml`: driver directory and `polaris-db-ca.crt` mounted read-only in FE and BE; `polaris-db` joins network `starrocks` (PD-1, BR-23).
- [ ] **9** `infra/starrocks/polaris_audit_catalog.py`: lock parsing and verification, catalog properties, fingerprint, `ensure_polaris_audit_catalog`, `--status` (F8, BR-18–BR-20); called from `bootstrap-starrocks.py` in runtime and full runs (non-fatal), grants re-applied after a create or recreate when the products load.
- [ ] **10** `data_products.py`: `PLATFORM_SOURCES += ("polaris_audit",)`; `starrocks_common.Model.polaris_audit_readers`; `bootstrap-starrocks.py` `role_grants` (`USAGE ON CATALOG polaris_audit`); `template.yaml` comment; `data-products/audit.yaml` source with justification (BR-21).
- [ ] **11** Tests: lock and checksum, properties render/parse round trip, fingerprint, ensure decisions with a fake runner (create, unchanged, recreate, mismatch skipped), grants (`none`/`read`, other catalogs untouched), product parsing, Hypothesis properties (PBT-01 table).

### U1 `polaris-capture`
- [ ] **12** `prepare-runtime.py`: `POLARIS_AUDIT_PROPERTIES` with `RECORDED_EVENT_TYPES` (128 types), removal of `polaris.event-listener.type` (F1, BR-1–BR-3).
- [ ] **13** `scripts/lakehouse.sh`: `restart_polaris_if_changed` in `start` and `start-airflow` (F2, BR-4).
- [ ] **14** `infra/workload-python/python/lakehouse_spark.py`: drop the reporting override (F3, BR-5); test updated.
- [ ] **15** Tests: managed-property merge with the capture keys (idempotent, removal), event list (exactly two types left out).

### Docs and verification
- [ ] **16** Docs: `docs/reference/polaris.md` (capture, events, buffer, allowlist and upgrade procedure), `docs/security.md` (TLS on `polaris-db`, logins, exceptions), `docs/reference/data-products.md` (`polaris_audit`), `docs/reference/starrocks.md` (catalog, driver), `docs/reference/operations.md` (purge, rotation, driver update, Polaris upgrade), `docs/reference/workload-python.md` (reporting), `docs/components.md`, `docs/reference/limitations.md`.
- [ ] **17** Verify: full unit `pytest`, the repository's lint and scan steps, `bash -n`, `docker compose config` for the changed modules.
- [ ] **18** Code summary `construction/polaris-audit-capture/code/summary.md`; commit on the branch (local).
