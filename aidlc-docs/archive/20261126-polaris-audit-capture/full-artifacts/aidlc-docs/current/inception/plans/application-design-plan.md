# Application Design Plan — Polaris Audit Capture

Intent `20261126-polaris-audit-capture`. Inputs: [requirements.md](../requirements/requirements.md), [execution-plan.md](execution-plan.md), the paired AD-1 contract, canonical `knowledge/opensource-lakehouse-infra/`.

## Facts checked (2026-11-26)
- Networks: `polaris-db` on `core`; StarRocks FE on `core`, `data-access`, `starrocks`; **StarRocks BE on `data-access`, `starrocks` only**. A JDBC catalog's scans run on the BE, so the BE must reach `polaris-db`.
- Start order (`scripts/lakehouse.sh start`): `polaris-db` → one-shot `polaris-schema-init` (Postgres image, pgpass) → Polaris → Keycloak realm bootstrap → StarRocks certificates and bootstrap. Polaris's own tables exist only after the Polaris realm bootstrap.
- Certificates: one local CA per TLS service (`prepare-starrocks-certificates.py`, `prepare-ldap-certificates.py`), CA public file in `.runtime/container-mounts/`, keys in `.runtime/credentials/` (0600).
- StarRocks bootstrap manages catalogs (create, compare `SHOW CREATE CATALOG`, recreate) and declared grants (`plan_grants`, revoking undeclared ones on managed roles); `platform_sources` exists with one source.
- Postgres views depend on the tables they read: a Polaris schema migration that alters or drops those tables fails while the views exist.

## Plan
- [x] Answer the design questions below
- [x] Analyze the answers; follow-ups if needed
- [x] Generate `components.md`, `component-methods.md`, `services.md`, `component-dependency.md`, `application-design.md` (with Security and Resiliency compliance for this stage)
- [x] Validate against FR-1 to FR-6 and NFR-1 to NFR-5

## Question 1
How should the StarRocks BE reach `polaris-db`?

A) Attach `polaris-db` to the existing `starrocks` network (FE and BE only): the BE gains no access to Keycloak, Polaris or RustFS on `core`; `pg_hba` limits the new logins to TLS

B) Attach the StarRocks BE to `core`

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2
How should the views coexist with Polaris schema upgrades (a migration fails while views depend on its tables)?

A) The export bootstrap re-creates the views at every start (`CREATE OR REPLACE`); the Polaris upgrade procedure (documented in operations) drops schema `audit_export` first, and the next start re-creates it. A view that no longer matches the tables fails the bootstrap loudly, not Polaris

B) No views: the bronze task reads the three tables directly through a login with column-level grants (realm filter and names move to the product)

C) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 3
Where should the export bootstrap (TLS check, schema, views, logins) run?

A) A one-shot Compose service `polaris-audit-export-init` (same Postgres image as `polaris-schema-init`), run by `lakehouse.sh start` after Polaris is healthy; SQL in a versioned file, login passwords read from mounted secret files with `psql` variables (quoted by `psql`, never concatenated)

B) A Python script on the host using `docker exec … psql`

C) Other (please describe after [Answer]: tag below)

[Answer]: A
