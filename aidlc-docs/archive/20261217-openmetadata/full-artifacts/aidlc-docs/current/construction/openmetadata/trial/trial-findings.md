# Trial Findings: `openmetadata` (Code Generation step 1)

Throwaway stack `om-trial` (server, OpenSearch, Postgres; published on 127.0.0.1:8599) beside the running platform on 2026-12-17, torn down afterwards with its volumes. Ingestion ran as one-off containers of the pinned ingestion image. The temporary Keycloak client `openmetadata-trial` and the throwaway Metabase question, GUI question and dashboard were deleted after use; copied secret files were removed.

**Gate**: T-2, T-3, T-6 and T-7 pass, with the mechanisms below. No design change needs the user's decision; the adjustments are recorded in the functional design (BR rules marked "(trial)" now name the mechanism).

## T-1 Release
| Image | Pin |
|---|---|
| Server | `docker.getcollate.io/openmetadata/server:2.1.1@sha256:ea4869d6f36129ede1d33f2090c011bd436181718d70e8bbc061c075dd61d0bc` |
| Ingestion | `docker.getcollate.io/openmetadata/ingestion:2.1.1@sha256:2aaf4e034268d3ba35fdc6996ee96b85c1ffc02c1ce9a1e6c94077148571212e` (6.81 GB, Python 3.12) |
| Search | `opensearchproject/opensearch:3.4.0@sha256:1647ce2e07371f1ac8bbad28890a64ef77c5a694a61f656120f0ace09e66bf48` |
| Database | `postgres:17.11-alpine3.24@sha256:1bcc18d81671b02906296aad470ec9778a6b71016ce953092024b680bad007b0` (the platform's pin) |

2.1.1 (2026-11-24) is the newest release at least two weeks old; 2.1.2 (2026-12-16) is too new.

## T-2 StarRocks connector — pass
- One workflow per catalog: `databaseName` = the catalog, `connectionArguments.init_command` = ``SET CATALOG `<catalog>` ``, TLS against the StarRocks CA with `check_hostname`.
- 18 Iceberg tables of `lakehouse.default_lh` ingested with columns.
- **FQN template (BR-6.6)**: `<service>.<catalog>.<namespace>.<table>`, for example `starrocks_prod.lakehouse.default_lh.tpch_orders`.
- The test-connection step `GetQueries` fails (it reads `starrocks_audit_db__`); it isn't mandatory and the workflow succeeds. Harmless.
- MV databases in `default_catalog`: not testable with the trial's BI user (no MV grants); checked in Build and Test with `srv-openmetadata`.

## T-3 Keycloak OIDC — pass
- Settings: `AUTHENTICATION_PROVIDER=custom-oidc`, `CUSTOM_OIDC_AUTHENTICATION_PROVIDER_NAME=Keycloak`, `AUTHENTICATION_CLIENT_TYPE=confidential`, `AUTHENTICATION_AUTHORITY` and `OIDC_DISCOVERY_URI` under the canonical issuer `http://keycloak.localhost:8080/realms/lakehouse`, `AUTHENTICATION_PUBLIC_KEYS=[<server>/api/v1/system/config/jwks, <issuer>/protocol/openid-connect/certs]`, `AUTHENTICATION_JWT_PRINCIPAL_CLAIMS=[preferred_username,email,sub]`, `OIDC_TYPE=custom`, `OIDC_CALLBACK=http://localhost:<port>/callback`, `OIDC_SERVER_URL=http://localhost:<port>`, `AUTHORIZER_PRINCIPAL_DOMAIN=lakehouse.local`, `AUTHENTICATION_ENABLE_SELF_SIGNUP=true`.
- **`OIDC_TENANT` must be non-empty** (any value; unused by Keycloak). With it empty the security configuration is invalid and the server silently keeps the stored basic configuration.
- The server reaches Keycloak under the issuer host through a network where Keycloak carries the alias `keycloak.localhost` (as for LibreChat). The browser reaches it on loopback.
- Keycloak client: confidential, standard flow only, redirect URIs `http://localhost:<port>/callback` and `http://127.0.0.1:<port>/callback`.
- The login's `redirectUri` must be one of the server's trusted targets (`/callback`, `/auth/callback`); others are refused with 400.
- Scripted sign-in (bootstrap users): `joe-developer` → user created on first sign-in with name and email from Keycloak, not admin; `platform-admin` (listed in `AUTHORIZER_ADMIN_PRINCIPALS`) → admin.
- **Admin mapping (BR-3.4)**: an admin token can set and clear `isAdmin` on a user (JSON patch `/isAdmin`). The ingestion bot can't (403). A separate bot `lakehouse-sync-bot` with `isAdmin=true` can, and can read and patch policies. Decision: the access sync and lineage tasks use `lakehouse-sync-bot`; connectors use `ingestion-bot`; the admin flag follows `role-platform-admin`.
- **Bootstrap and break-glass admin** (checked on a fresh database with SSO on from the first start): the basic `admin` login doesn't exist under OIDC, but the user `admin` (from `AUTHORIZER_ADMIN_PRINCIPALS=[admin]`) does. The platform generates the server's RSA signing key (`RSA_PRIVATE_KEY_FILE_PATH`, `RSA_PUBLIC_KEY_FILE_PATH`, `JWT_KEY_ID`). A JWT signed with it for `sub=admin`, issuer `open-metadata.org`, `tokenType OM_USER`, 10 minutes, is accepted (200); `PERSONAL_ACCESS` and `BOT` token types aren't. With it the bootstrap reads `ingestion-bot`'s token (expiry Unlimited) and creates `lakehouse-sync-bot`. The same minting, from the host with the key file (600), is the break-glass path. The key never leaves `.runtime/credentials/openmetadata/` and the server's read-only mount.
- The stored authentication setting can be replaced from the environment with `./bootstrap/openmetadata-ops.sh adopt-deployment-config --type=authenticationConfiguration`; on a fresh database the environment applies at start.

## T-4 Airflow connector — pass
- Connection `type RestAPI`, `apiVersion v2`, `authConfig {username, password}` (basic auth exchanged for a JWT at `/auth/token`, Airflow 3.3.2 with the FAB auth manager), `hostPort http://airflow-api-server:8080`.
- With a Viewer account: 36 DAGs, their tasks and the latest run status ingested; 0 errors; 45 s.
- Pipeline links (`sourceUrl`) use the internal host name; acceptable (documented).

## T-5 Metabase connector — pass
- Connection `username`/`password` (an `apiKey` is also accepted), `hostPort http://metabase:3000`; `projectFilterPattern` `^<product>$` per product.
- Dashboards and charts of the product collection ingested; a dashboard in a personal collection was filtered out.
- `lineageInformation.dbServicePrefixes` = the StarRocks service names gives table → chart → dashboard lineage for both native SQL questions and GUI questions.
- Ran as the break-glass admin in the trial; the non-admin ingestion account (C9, view on product collections) is checked in Build and Test.

## T-6 Lineage API — pass
- `PUT /api/v1/lineage` with `edge.lineageDetails {source: "SparkLineage", description: "lakehouse-latest-lineage; ...", pipeline, columnsLineage [{fromColumns: [<fqn>.<col>], toColumn: <fqn>.<col>, function}]}`.
- `GET /api/v1/lineage/table/{id}?upstreamDepth=1&downstreamDepth=0` returns each edge's `source` and `description`: the marker identifies platform edges.
- `DELETE /api/v1/lineage/table/{fromId}/table/{toId}` removes an edge. The bot token can add and delete.

## T-7 Policies — pass
- Default access is wider than required: `OrganizationPolicy-ViewAll-Rule` (all views, including sample data and profiles) and `DataConsumerPolicy-EditRule` (every user edits descriptions and tags).
- Mechanism (patched by the bootstrap, checked by the access sync):
  - `OrganizationPolicy-ViewAll-Rule` operations → `[ViewBasic, ViewUsage, ViewTests, ViewQueries, ViewCustomFields, ViewProfilerGlobalConfiguration]`.
  - `OrganizationPolicy-Owner-Rule` operations → the same views plus `EditDescription, EditTags, EditOwners, EditGlossaryTerms` (owners only).
  - `DataConsumerPolicy-EditRule` operations → the views only.
  - Asset owners: the `<product>-owner` and `<product>-developer` teams.
  - Per product and environment, policy and role `<product>-values-<env>`: allow `[ViewSampleData, ViewDataProfile]` on `table` with condition `matchAllTags('LakehouseEnvironment.<env>', 'LakehouseProduct.<product>')`, given to the role teams through `defaultRoles`.
- `hasDomain()` lets assets without a domain through, so it can't scope values; the product is a tag instead: **new classification `LakehouseProduct`** (mutually exclusive), one tag per product, applied by the access sync with the environment tag.
- Checks (`GET /permissions/table/{id}?user=`): owner-team member edits but sees no values and can't delete; value-role member sees values and can't edit; others see basics only; a table with only the environment tag or another product's tag gives no values.

## T-8 Profiler and sample rows — pass (config changed)
- The 2.1 profiler source has no `generateSampleData`, `sampleDataCount` or top-level `profileSample` (rejected as extra fields). Now:
  - Profiler: `profileSampleConfig {sampleConfigType: STATIC, config: {profileSample: 10, profileSampleType: PERCENTAGE}}`, `computeTableMetrics`, `computeColumnMetrics`, `timeoutSeconds 600`, and an explicit `metrics` list.
  - Sample rows: a separate **AutoClassification** workflow `{storeSampleData: true, sampleDataCount: 20, enableAutoClassification: false}`.
- The median, quartile, inter-quartile range and histogram metrics fail on StarRocks ("No database selected": their SQL names the table without database, and `USE <catalog>.<db>` needs a database privilege readers don't have). The explicit list leaves them out: row and column counts, null/distinct/unique/duplicate counts and proportions, min, max, mean, sum, stddev, min/max length.
- Result on `default_lh` (18 tables): profiler 76 s, row count and 13 column profiles on `tpch_orders` (profile sample 10%); sample rows 11 s, 20 rows × 13 columns.
- Read back with `GET /tables/{fqn}/tableProfile/latest` and `GET /tables/{id}/sampleData` (the `fields=` parameter of the table doesn't return them).
- So each environment has three StarRocks tasks: metadata, profiler, samples. Samples run with the profiler (after `access`).

## T-9 Memory — risk, mitigated
| | Measured |
|---|---|
| Module at idle | 2.77 GiB (server 1.16 with heap 1 GiB; OpenSearch 1.55 with heap 768 MiB; Postgres 0.12) |
| Platform (core, StarRocks, Airflow) | 8.3 GiB |
| Metabase | 1.35 GiB |
| Audit product's hourly runs | up to ~2.6 GiB extra |
| VM | 15.6 GiB, 2.1 GiB available with all of the above idle |

Limits that worked: server 2560m, OpenSearch 2g, Postgres 512m, one ingestion container 1500m. Lower limits (OpenSearch 1.5g, server 2g) were OOM-killed. Mitigation in the design: the DAG runs one ingestion container at a time (Airflow pool `openmetadata`, 1 slot), each limited to 1536m; the docs recommend at least 20 GiB for the Docker VM with the module on, and say the module is optional.

## Other findings
- **Disk**: the Docker VM disk was 92% used (8.1 GB free). OpenSearch's default watermarks (85/90/95%) then block index creation and the server logs "Forbidden access" for search updates. Decision: the module sets absolute watermarks (low 3gb, high 2gb, flood 1gb). The ingestion image adds 6.8 GB. Docker's build cache held 42.6 GB (20.8 GB reclaimable); pruning is the user's choice.
- Without a pipeline service client (`PIPELINE_SERVICE_CLIENT_ENABLED=false`) the server runs fine; ingestion is driven only by the platform DAG.
