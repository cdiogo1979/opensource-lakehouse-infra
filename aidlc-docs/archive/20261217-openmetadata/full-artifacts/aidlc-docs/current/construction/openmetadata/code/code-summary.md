# Code Summary: `openmetadata`

Code Generation steps 1 to 13 of `../../plans/openmetadata-code-generation-plan.md`. The trial (step 1) is in `../trial/trial-findings.md`.

## New files
| Path | Component | What |
|---|---|---|
| `compose.openmetadata.yml` | C1 | Server, schema migration, Postgres, OpenSearch; networks `openmetadata`, `openmetadata-web`; volumes |
| `scripts/setup/prepare-openmetadata.py` | C1 | Secrets, RSA token key pair, staged copies, `openmetadata.env` |
| `infra/openmetadata/bootstrap-openmetadata.py` | C2 | Admin token (openssl-signed, 10 min), bot `lakehouse-sync-bot`, bot tokens, default-rule narrowing, `--admin-token-file` |
| `infra/openmetadata/lakehouse_openmetadata/configs.py` | C3 | Workflow configurations (StarRocks metadata, profiler, samples; Metabase; Airflow) |
| `infra/openmetadata/lakehouse_openmetadata/access_model.py` | C4 | Pure access model: tags, value conditions, default rules, asset targets and patches |
| `infra/openmetadata/lakehouse_openmetadata/access.py` | C4 | Keycloak reader, current-state reader, `AccessSync` |
| `infra/openmetadata/lakehouse_openmetadata/lineage.py` | C5 | Gold read, edge building, publish with stale-edge removal |
| `infra/openmetadata/lakehouse_openmetadata/om_client.py` | C3–C5 | OpenMetadata REST client (retries, JSON patch, cursor paging) |
| `infra/openmetadata/lakehouse_openmetadata/__main__.py` | C3 | Task runner, exit codes 0/1/3 |
| `infra/airflow/platform_dags/openmetadata_sync.py` | C6 | DAG `platform-openmetadata_sync` |
| `scripts/operations/openmetadata-status.py` | C10 | Status: DAG, runs, catalog counts |
| `docs/reference/openmetadata.md` | FR-10 | Reference page |
| `tests/openmetadata/test_configs.py`, `test_runtime.py` | — | Unit and property tests (Hypothesis) |
| `aidlc-docs/knowledge/.../functional-design/openmetadata-catalog.md` | — | Canonical design |

## Changed files
| Path | Change |
|---|---|
| `compose.core.yml` | Networks `openmetadata-identity` (Keycloak alias `keycloak.localhost`), `openmetadata-ingest` (fixed subnet) |
| `compose.starrocks.yml`, `compose.metabase.yml` | FE and Metabase join `openmetadata-ingest` |
| `compose.airflow.yml` | API server joins `openmetadata-ingest`; `LAKEHOUSE_HOST_ROOT`; platform DAG mount in scheduler and DAG processor |
| `infra/products/data_products.py`, `scripts/setup/airflow-bundle-config.py`, `infra/airflow/validate-bundle-config.py` | Local bundle `platform`, first in the list |
| `infra/keycloak/bootstrap-realm.py` | Clients `openmetadata`, `openmetadata-sync` |
| `infra/starrocks/starrocks_common.py`, `bootstrap-starrocks.py`, `reconcile-starrocks-users.py` | Roles and users `srv-openmetadata`, `srv-openmetadata-lineage`; `--create-openmetadata` |
| `infra/metabase/bootstrap-metabase.py` | Step 6: OpenMetadata ingestion group and API key |
| `scripts/lakehouse.sh` | `start-openmetadata`, `openmetadata-status [--sync-now]`, `stop-openmetadata`; `stop` stops it |
| `scripts/operations/reset-lakehouse.py` | Volumes, networks, runtime role |
| `scripts/verify/list-images.py` | Images from `infra/airflow/platform_dags/*.py` |
| `.env.example` | `OPENMETADATA_HOST_PORT`, `OPENMETADATA_INGEST_SUBNET` |
| Docs | README, components, security, identity, operations, scripts, airflow, starrocks, limitations, platform-admin journey, future work, CHANGELOG |
| Canonical knowledge | `application-design.md`, `airflow-workflows.md`, `starrocks-sql-access.md`, `lakehouse-product-access.md`, `metabase-bi.md` |

## Deviations from the design
- BR-8.7: `max_active_tasks=1` on the DAG instead of an Airflow pool (no pool to create or remove); business rules updated.
- Bootstrap step 3 ("run the access sync once before unpausing"): `start-openmetadata` triggers the first DAG run instead; profiler and samples run only after `access` succeeded in that run, so values are never visible before the policies exist.

## Self-check (step 13)
- Host suite: 1239 passed, 7 skipped (`tests/jupyterhub/test_unit2_token_broker.py` excluded: the local venv has no jupyterhub; it runs in its image).
- `scripts/verify/docs-links.py`: 29 files, no broken links.
- `bash -n scripts/lakehouse.sh`; `docker compose ... config` over core, StarRocks, Airflow, Metabase and OpenMetadata with every profile: valid.
- Secret search over changed and new files: none (only a pre-existing driver checksum).
- Not yet run live: the module start through `start-openmetadata`, the DAG on the platform's Airflow, the access sync payloads (team users and default roles, domain names), the `!matchAnyTag` value condition, Metabase API-key ingestion as a non-admin, MV database ingestion as `srv-openmetadata`, `ensure-broker-viewer` through `airflow-init`. These are Build and Test items.
