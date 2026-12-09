# Build and Test Summary: Metabase BI

Date: 2026-12-09. Branch `metabase-bi` (code commit e72c562 plus the Build and Test fixes below), run live in the main checkout.

## Build status
- `start` then `start-metabase`: both images built (`local/lakehouse-metabase:v0.65.6`, `local/lakehouse-metabase-sync:1.0.0`) after a Docker Desktop restart fixed container DNS (AAAA lookups failed, so `apk` couldn't reach the Alpine CDN).
- Final `stop-metabase` and `start-metabase`: exit 0; bootstrap "unchanged (4 connections)"; first sync cycle ok with no changes.
- Code analysis: none configured in CI (only the vulnerability scan), so none run.

## Fixes made in Build and Test
| Finding | Fix |
|---|---|
| The bootstrap couldn't reach Metabase: Docker publishes no port of a container on internal networks only | Network `metabase-web` (bridge, `enable_ip_masquerade: "false"`) for the published port; egress checked blocked (curl to GitHub timed out) |
| `default (uat)` create refused once (HTTP 400, "could not load system variables"), right after the prod connection; the BI user itself worked | A create is retried up to 4 times, 10 s apart, on 400 |
| Every cycle re-sent 2 permission graphs; the bootstrap re-set LDAP each run | Metabase leaves defaults out of its graphs and reads settings at their default as `value: null`: the plans and the drift check use the defaults; the tests' fakes now store graphs and settings as Metabase does (the old code fails 4 of the updated tests) |
| `--sync-now` during the service's own cycle: "shallow file has changed" | Cycles hold an exclusive lock on `cycle.lock` in the state volume |
| Setup added a sample SQLite database, open to native SQL for every person, and an Examples collection; Metabase adds the database again at restart | `MB_LOAD_SAMPLE_CONTENT=false`, and the bootstrap deletes `is_sample` databases and archives `is_sample` collections |

## Test execution summary
- **Host suite**: 1150 passed, 6 skipped, 2 failed, both outside this intent:
  - `tests/airflow/test_workflow_spec.py::test_p5_flat_and_subproject_repositories_round_trip` (macOS case collision, known);
  - `tests/workload_env/test_lakehouse_starrocks.py::test_settings_are_complete_or_refused_without_echoing_values`: Hypothesis found `LAKEHOUSE_STARROCKS_PORT='¹'`, accepted by `str.isdigit()` and then rejected by `int()` with a ValueError instead of a clean refusal; existing code, not changed here.
- **In-image**: `metabase-sync-tests.sh` 135 passed; `semantic-models-mcp-tests.sh` 49 passed.
- **Checks**: docs links clean (28 files); `list-images.py --check` flags only `rustfs/rustfs:1.0.4` (pinned by version, unchanged).
- **PBT (Partial)**: access, compiler, membership, planner and BI user properties pass, with fakes that now store graphs as Metabase does.

## Live scenarios (integration-test-instructions.md)
| # | Scenario | Result |
|---|---|---|
| 1 | LDAP sign-in | joe-developer, peter-analyst, maria-owner and platform-admin sign in; a wrong password gets 401 |
| 2 | Groups and memberships | Set at the cycle after first sign-in (4 created); platform-admin is a Metabase admin, the others are not |
| 3 | Connections | analyst: `default (prod)` only; owner: both default; developer: default and audit; each query runs as `srv-<product>-bi[-uat]@10.250.251.%` |
| 4 | Isolation | The BI users hold exactly their role and see only their database; All Users can query no managed connection; the sample database is gone |
| 5 | Models | 195 objects created by the first cycle; 8 skips (composite relationships) with reasons; revenue, returned_revenue, late_line_items, ordering_customers and urgent_orders cards match the direct SQL exactly |
| 6 | Idempotence | Repeated `--sync-now`: no changes; bootstrap reruns print "unchanged" |
| 7 | Start and stop | `stop-metabase` stops only the module (core's 12 containers keep running); `start-metabase` brings it back with everything kept |
| 8 | Memory | metabase 1.27 GiB of 1.76 GiB, metabase-db 57 MiB of 256 MiB, metabase-sync 26 MiB of 192 MiB |

Not checked live: the `-- Metabase:: userID` comment in the StarRocks audit log (it reaches the audit product hourly).

## Follow-ups
- **Metabase Models** (decided 2026-12-09 at the gate): the sync creates table and field metadata and metric cards, but no Models (cards of type model), so Browse → Models is empty. One Model per dataset, plus joined Models for the composite relationships that are skipped today, is recorded in `docs/future-work.md`, `docs/reference/limitations.md` and `docs/reference/metabase.md`.
- **`lakehouse_starrocks` port check** (outside this intent): `'¹'` raises a ValueError instead of a clean refusal.

## Overall
Build and Test approved 2026-12-09, with the Metabase Models follow-up recorded.
