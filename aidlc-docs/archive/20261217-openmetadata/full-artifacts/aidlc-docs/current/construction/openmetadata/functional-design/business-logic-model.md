# Business Logic Model: `openmetadata`

## 1. DAG run (`platform-openmetadata_sync`)

```mermaid
flowchart TD
    SMP[starrocks_metadata_prod]
    SMU[starrocks_metadata_uat]
    AF[airflow]
    MB[metabase: skip if not running]
    AC[access: when no upstream failed]
    PP[starrocks_profiler_prod]
    PU[starrocks_profiler_uat]
    LN[lineage]
    SMP --> MB
    SMU --> MB
    SMP --> AC
    SMU --> AC
    AF --> AC
    MB --> AC
    AC --> PP
    AC --> PU
    SMP --> LN
    SMU --> LN
    AF --> LN
```

Text alternative: StarRocks metadata (prod and uat) and Airflow run first. Metabase runs after the StarRocks metadata and may be skipped. The access sync runs when none of those failed. The profilers run only after the access sync succeeded. The lineage publish runs after the StarRocks metadata and Airflow succeeded.

Each task: start the container (BR-8.5) → the runner reads secrets and product files → builds its configuration (BR-2) or runs its platform module → reports a TaskResult → exit code (BR-8.3).

## 2. Access sync (`access`)
1. Read product files; read Keycloak groups and members (`openmetadata-sync`).
2. `desired_access` (BR-3); read `current_access` from OpenMetadata (platform-managed entities only).
3. `plan_access` → changes; apply in order: users, domains, teams, roles, memberships, admins; then removals (reverse order).
4. `assign_assets` (BR-5) for tables, views, MVs, dashboards, pipelines.
5. Report counts and removals.

## 3. Lineage publish (`lineage`)
1. Connect to StarRocks as `srv-openmetadata-lineage` (TLS verified); check the two tables have the expected columns (fail with the missing ones).
2. Read both tables (BR-7.4 safety on empty or failed reads).
3. `to_edges` (BR-6) → latest edges; `resolve` against OpenMetadata → resolved and missing.
4. Read the platform-published edges currently in OpenMetadata (by source marker); `stale_edges` (BR-7).
5. Add or update the latest edges; remove the stale ones; report added, updated, removed, missing, ignored.

## 4. Bootstrap (`start-openmetadata`)
1. Wait for health; ensure the bot and its token file; ensure the services (BR-1).
2. Ensure the `LakehouseEnvironment` classification and the default-role change for data values (BR-4.3).
3. Run the access sync once (so policies exist before any profiler run).
4. Unpause the DAG.

## 5. Failures and edge cases
| Case | Behaviour |
|---|---|
| OpenMetadata down during a run | Every task fails at its first API call; nothing partial is removed |
| StarRocks down | Metadata tasks fail; profiler, access and lineage don't run |
| Metabase stopped | `metabase` skipped; others run |
| A product added | Next run: its assets, domain, teams and service-user grants (reconciler at `create-data-product.sh`) |
| A product removed | Its assets disappear at the next metadata run (OpenMetadata marks deleted); then BR-3.6 |
| Gold table schema changed by the audit product | `lineage` fails listing missing columns; nothing changed |
| Gold returns zero rows (reset of the audit product) | `lineage` fails; existing edges kept (BR-7.4) |
| Target or input table not yet ingested | Edge skipped and reported; retried next run |
| Person removed from a Keycloak group | Membership removed at the next run; loses edit and value rights |
| Ingestion container left from a killed task | Removed at the next attempt (BR-8.5) |
| Two runs at once | Prevented (`max_active_runs` 1) |

## 6. Testable properties (PBT partial: PBT-02, -03, -07, -08, -09 enforced)
| Function | Properties |
|---|---|
| Configuration generation (BR-2) | Round trip: generated YAML/JSON parses back equal; determinism: product order doesn't change the output; filters match exactly the BR-1.2 names and no other generated product name (prefix products included) |
| `desired_access` (BR-3, BR-4.3) | Value roles never wider than the access levels: a role team gets `<product>-values-<env>` iff its access for `<env>` isn't `none`; membership equals the group's enabled members |
| `plan_access` | Idempotence: applying the plan to `current` gives `desired`, and planning again gives no changes; removals only touch platform-managed entities |
| `to_edges` (BR-6) | Permutation invariance; every edge's endpoints are in scope; column pairs only reference columns of the edge's own input table; no self edges |
| `stale_edges` (BR-7) | `latest ∩ stale = ∅`; `stale ⊆ published`; with `published = latest`, nothing is stale; only marked edges appear |
| Name parsing of `input_tables` / `input_columns` | Round trip with the gold join format for names without `, ` |
