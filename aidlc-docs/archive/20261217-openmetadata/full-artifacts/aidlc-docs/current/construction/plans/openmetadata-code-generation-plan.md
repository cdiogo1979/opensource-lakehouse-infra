# Code Generation Plan: `openmetadata`

The single source of truth for Code Generation of intent `20261217-openmetadata` (one unit). Brownfield: existing files are changed in place. Requirements FR-1 to FR-10, NFR-1 to NFR-6; design in `inception/application-design/` (C1 to C10, S1 to S6) and `construction/openmetadata/functional-design/` (BR-1 to BR-11).

## Unit context
- **Depends on**: core (Keycloak, LDAP), StarRocks, Airflow; Metabase optional; the audit product's prod gold tables (read only).
- **"Enabled"** follows the existing module convention: the module's secrets exist (first `start-openmetadata`); the Keycloak clients, the StarRocks users and the Metabase account are created only then, and removed by `reset`.
- **Owned data**: the volumes `openmetadata-db-data`, `openmetadata-search-data`; staged secrets under `.runtime/credentials/openmetadata/` and `.runtime/container-mounts/openmetadata/`.

## Steps

- [x] **Step 1 — Trial (gate)**, throwaway containers on Docker, findings in `construction/openmetadata/trial/trial-findings.md`:
  - T-1 release: OpenMetadata 2.1.x server and ingestion images, OpenSearch version; digests; at least two weeks old;
  - T-2 StarRocks connector on Iceberg external catalogs and MV databases; the table FQN template (BR-6.6);
  - T-3 Keycloak OIDC sign-in; admin mapping (BR-3.4); break-glass admin;
  - T-4 Airflow 3.3.2 REST API connector with a Viewer;
  - T-5 Metabase connector with a non-admin account limited to collections (BR-1.3);
  - T-6 lineage API: add an edge with column lineage and pipeline; source marker; list and delete marked edges (BR-7.3);
  - T-7 policies: default role without sample data and profiles; allow per role on domain and environment tag (BR-4.3); bot rights (BR-4.4);
  - T-8 profiler config (10% sample, 20 rows) against StarRocks;
  - T-9 memory of the module and of one ingestion container.
  Gate: if T-2, T-3, T-6 or T-7 fail, stop, adjust the design and ask the user.
- [x] **Step 2 — Settings and secrets**: `.env.example` (`OPENMETADATA_HOST_PORT`, `OPENMETADATA_INGEST_SUBNET`, image pins); `scripts/setup/prepare-openmetadata.py` (Postgres, OpenSearch, JWT keys, StarRocks, Metabase and Airflow ingestion passwords, `openmetadata-sync` secret; staging, 600); tests.
- [x] **Step 3 — Identity**: `infra/keycloak/bootstrap-realm.py` clients `openmetadata` and `openmetadata-sync` (when their secret files are passed); Airflow Viewer `openmetadata-ingest` in `airflow-init`; tests.
- [x] **Step 4 — StarRocks service users** (BR-9): `infra/starrocks/starrocks_common.py`, `reconcile-starrocks-users.py` (`--create-openmetadata`), grants, kept out of the LDAP, agent and BI plans; tests.
- [x] **Step 5 — Metabase ingestion account** (C9): `infra/metabase/bootstrap-metabase.py` when its password file exists; tests.
- [x] **Step 6 — Compose**: `compose.core.yml` networks `openmetadata-identity`, `openmetadata-ingest` (fixed subnet); Keycloak, StarRocks FE, Airflow API server and Metabase join; new `compose.openmetadata.yml` (C1); contract tests.
- [x] **Step 7 — Runner package** `infra/openmetadata/lakehouse_openmetadata/` (C3, C4, C5): configuration generation (BR-2), runner and exit codes (BR-8.3), access sync (BR-3 to BR-5), lineage publish (BR-6, BR-7), redaction; unit tests and Hypothesis property tests (functional design §6).
- [x] **Step 8 — Platform DAG bundle** (C6, BR-8): `infra/airflow/platform_dags/openmetadata_sync.py`; local bundle `platform` in `scripts/setup/airflow-bundle-config.py` / `data_products.bundle_config` and `validate-bundle-config.py`; mounts in `compose.airflow.yml`; DAG tests.
- [x] **Step 9 — Bootstrap** `infra/openmetadata/bootstrap-openmetadata.py` (C2, S1): bot, services, classification, default-role change, first access sync, unpause; tests with a fake API.
- [x] **Step 10 — Commands** (C10, S1, S2, S4, S6): `scripts/lakehouse.sh` (`OPENMETADATA_COMPOSE`, `start-openmetadata`, `stop-openmetadata`, `openmetadata-status [--sync-now]`, `stop`), `scripts/operations/openmetadata-status.py`, `reset-lakehouse.py`; the images in the vulnerability scan list; tests.
- [x] **Step 11 — Documentation** (FR-10): new `docs/reference/openmetadata.md`; README, `docs/components.md`, `security.md`, `reference/identity.md`, `operations.md`, `scripts.md`, `airflow.md`, `starrocks.md`, `journeys/platform-admin.md`; `CHANGELOG.md` Unreleased; `docs/future-work.md` (semantic models and ontology in OpenMetadata; its MCP server for the agent).
- [x] **Step 12 — Canonical knowledge** (approved inventory): `application-design.md`; new `functional-design/openmetadata-catalog.md`; `airflow-workflows.md`, `starrocks-sql-access.md`, `lakehouse-product-access.md`, `metabase-bi.md`.
- [x] **Step 13 — Self-check**: host test suite, docs links, secret search, no duplicate files; code summary in `construction/openmetadata/code/code-summary.md`.

## Traceability
| Step | Requirements |
|---|---|
| 1 | risks of requirements.md; BR-3.4, BR-4.3, BR-4.4, BR-6.6, BR-7.3 |
| 2 | FR-1, NFR-2 |
| 3 | FR-2, FR-7 |
| 4 | FR-5, FR-8, BR-9 |
| 5 | FR-6 |
| 6 | FR-1, NFR-3 |
| 7 | FR-3, FR-5 to FR-8, NFR-4, NFR-6 |
| 8 | FR-4 |
| 9 | FR-1.3, FR-3 |
| 10 | FR-1.2, FR-9, NFR-1 |
| 11 | FR-10 |
| 12 | execution-plan inventory |
| 13 | NFR-6 |
