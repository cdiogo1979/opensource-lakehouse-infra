# Documentation Review (Code Generation Step 4, FR-9)

Reviewed 2026-12-10 against main at 44cd5bc: `README.md` and the 27 pages under `docs/`.

## Method
- **Commands**: every `lakehouse.sh <command>` in the docs matches a command `scripts/lakehouse.sh` handles. All matched, and every command is documented.
- **Paths**: every `scripts/`, `infra/`, `data-products/`, `compose…` path in backticks exists. All exist, except the proposed `compose.observability.yml`, which is correctly described as a proposal.
- **Settings**: the keys in the docs against `.env.example`, and the reverse. The keys in the docs but not in `.env.example` are all real overrides read by the Compose files or code, with defaults: memory limits, intervals, `AIRFLOW_BROKER_*`. That is acceptable. The keys not in the docs are host ports, covered by "ports … are in `.env.example`" (`docs/components.md`).
- **Versions**: the README component versions match the Compose pins and Dockerfiles.
- **Services, networks, volumes**: every Compose network is documented; services and volumes are named where it matters.
- **Memory**: module totals against the Compose `mem_limit` defaults.
- **Navigation**: the README contents and "All documentation" against the files.
- **Content**: the identity, security, operations, scripts, admin journey and components pages read against the code for the modules added in 1.1 and 1.2.
- **Canonical knowledge**: checked for each finding; no functional design states a wrong fact (the application design already has the right `starrocks-oauth2` wording).

## Findings
| # | Page | Finding | Source | Fix |
|---|---|---|---|---|
| R-1 | `README.md` (Quick start), `docs/journeys/platform-admin.md` | "StarRocks needs about 6 GB of memory", but the defaults are FE 3 GiB and BE 4 GiB since 2026-12-03 | `compose.starrocks.yml`, `.env.example` | "about 7 GiB" |
| R-2 | `docs/security.md` (networks) | The list lacks `polaris-audit` (Polaris's database to the StarRocks FE and BE) and `airflow-audit` | `compose.core.yml`, `compose.airflow.yml` | Both added |
| R-3 | `docs/security.md` (risk assumptions) | The published ports omit LibreChat and Metabase, which the risk table covers | `compose.librechat.yml`, `compose.metabase.yml` | Added |
| R-4 | `docs/reference/identity.md` | `starrocks-oauth2` is said to be "created by `start-librechat`"; `start` creates it (realm bootstrap) while StarRocks is enabled | `scripts/lakehouse.sh`, `infra/keycloak/bootstrap-realm.py` | Corrected; `librechat` stays with `start-librechat` |
| R-5 | `docs/reference/operations.md` (reset) | "Deleted" omits Airflow task logs, LibreChat conversations and model cache, and Metabase's database and model copies | `scripts/operations/reset-lakehouse.py` | Listed |
| R-6 | `docs/reference/operations.md` (secrets) | No entries for the data agent and Metabase secrets | `docs/reference/librechat-agent.md`, `docs/reference/metabase.md` | Pointers added (Anthropic key, BI passwords) |
| R-7 | `docs/reference/scripts.md` | `scripts/operations/metabase-sync-status.py` and the in-image test `scripts/verify/metabase-sync-tests.sh` are not mentioned | `scripts/` | Added |
| R-8 | `docs/journeys/platform-admin.md` | The start block lacks `start-librechat`, which the README has; the Operate table has a Metabase row but no LibreChat row and no upgrade row | `README.md`, `CHANGELOG.md` | Added |
| R-9 | `README.md` (All documentation) | No link to Observability (only in the contents) or to the change log | files | Added |
| R-10 | `docs/components.md` | "How the parts fit together" has no row for what the platform records about itself (audit capture, lineage) | `docs/reference/observability.md` | Row added |
| R-11 | `README.md` (architecture) | The diagram lacks LibreChat and Metabase | FR-7 | Step 5 |
| R-12 | `docs/future-work.md`, `README.md` | Follow-ups split, with a stale pointer | FR-8 | Step 6 |

## Code findings (follow-ups in `docs/future-work.md`, not fixed here)
| # | Finding | Source |
|---|---|---|
| C-1 | `reset-lakehouse.py` doesn't delete the volume `starrocks-fe-plugins` (added in 1.1) | `scripts/operations/reset-lakehouse.py` against `compose.starrocks.yml` |
| C-2 | `lakehouse_starrocks` accepts a port such as `'¹'` (`str.isdigit`) and then fails with a ValueError instead of refusing it | Airflow audit exposure and run hygiene (2026-11-30), Metabase BI Build and Test |
| C-3 | Spark redaction (`REDACTION_REGEX`) has no `api_key` term | Airflow run hygiene follow-up (2026-11-30); `infra/workload-python/python/lakehouse_spark.py` |
| C-4 | `test_workflow_spec` fails on macOS (case-insensitive file system) | Airflow run hygiene follow-up |
| C-5 | The Spark runtime image runs as root | Spark base image (2026-11-12) |
