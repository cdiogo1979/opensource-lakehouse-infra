# Execution Plan — Airflow Audit Exposure

## Analysis
- **Change**: read-only exposure of four Airflow metadata tables to StarRocks, the same way as the Polaris audit capture, without a capture or purge part.
- **Affected areas**:
  - Airflow module: `airflow-postgres` TLS and `pg_hba`; `start-airflow` drop, migrate and recreate;
  - core: network, certificates, reader password;
  - StarRocks: catalog, grants, FE and BE mounts and network;
  - the product model; docs.
- **Risk: medium.**
  - `airflow-postgres` is recreated with a new entrypoint at the next `start-airflow`;
  - the StarRocks FE and BE are recreated at the next `start` (new network and CA mount);
  - generalizing the Polaris catalog code must not recreate `polaris_audit`: the fingerprint and properties stay identical.
- **Rollback**: revert the PR, then `start` and `start-airflow` (TLS off again; `DROP CATALOG airflow_audit`; the network is removed by `reset` or by hand).

## Stages
| Stage | Decision | Why |
|---|---|---|
| User Stories | SKIP | Platform plumbing for one consumer (paired intent) |
| Application Design | EXECUTE | New components and generalization of shared code |
| Units Generation | SKIP | One unit `airflow-audit-exposure` |
| Functional Design | EXECUTE | View SQL, `pg_hba`, start sequence, catalog spec, rules for tests |
| NFR Requirements, NFR Design | SKIP | Resiliency off (PoC); Security rules are carried as FD business rules, as for Polaris |
| Infrastructure Design | SKIP | Compose changes are specified in FD |
| Code Generation | EXECUTE | |
| Build and Test | EXECUTE | Unit and contract tests; live checks; then the paired product's uat run |
| Deploy | EXECUTE | PR; the user merges and runs `start` and `start-airflow` |

## Sequence with the paired intent
1. Infra Application Design.
2. Functional Design.
3. Code Generation.
4. Live Build and Test: views readable from StarRocks as the audit writer.
5. Audit-dp Functional Design and Code Generation against the live views.
6. uat.
7. Infra PR, then audit-dp PR.
8. Production.
9. Close both intents.
