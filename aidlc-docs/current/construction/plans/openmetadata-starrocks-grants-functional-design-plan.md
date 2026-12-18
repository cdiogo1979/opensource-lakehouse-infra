# Functional Design Plan: openmetadata-starrocks-grants

Unit: one (`openmetadata-starrocks-grants`). Canonical baselines: `knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md`, `starrocks-sql-access.md`. Requirements: FR-1 to FR-9, NFR-1 to NFR-4.

## Plan
- [x] Domain entities: grant row (as read), effective grant row (per object), property row, the custom property, the service user and role
- [x] Business rules: reading (FR-1), object kinds and scopes (FR-2, FR-3), grantee mapping (FR-4), origin (FR-5), refresh and change detection (FR-6), failures (FR-7), write protection (FR-8), status (FR-9)
- [x] Business logic model: the `grants` task flow per environment, pure functions and their inputs and outputs
- [x] PBT-01 property identification
- [x] Trial points carried to Code Generation step 1

## Questions

### Question 1: Grants partly explained by the product files
A product role holds a privilege the product file does not give it (for example an extra `INSERT` granted by hand) on an object where its other privileges are the platform's.
A) Two rows: the platform's privileges as `product`, the extra ones as `manual`
B) One row marked `manual`
X) Other (please describe after [Answer]: tag below)

[Answer]: A (wizard, 2026-12-18): two rows

### Question 2: Metabase connection roles (`bi_<product>_<env>`, one per product and environment, used by the Metabase connections)
A) Origin `product`, grantee shown as the product's Metabase connection (no Keycloak group)
B) Origin `platform`
X) Other (please describe after [Answer]: tag below)

[Answer]: A (wizard): origin `product`, shown as the product's Metabase connection

### Question 3: Roles granted to other roles (role inheritance, `sys.role_edges`)
A) Each row names the role that holds the privilege; a role inheriting it gets its own row with "via <role>"
B) Only the role that holds the privilege
X) Other (please describe after [Answer]: tag below)

[Answer]: A (wizard): `via` rows for inheriting roles

### Question 4: Which catalog-level grants appear
A) A table lists only privileges that act on it (SELECT, INSERT, ALTER, DROP, REFRESH, ALL), from table, schema or catalog-wide scope; a schema also lists `USAGE` on its catalog and schema-level privileges (CREATE TABLE, CREATE MATERIALIZED VIEW, ALL); the `information_schema` metadata grants are left out
B) Everything on the object, its schema and its catalog, including `USAGE` and the metadata grants, on every table
X) Other (please describe after [Answer]: tag below)

[Answer]: A (wizard): only privileges that act on the object; metadata grants left out

## Clarification after the trial (2026-12-18)
Trial GT-1: StarRocks lists schema- and catalog-wide grants per object; scope can't be read without `GRANT` on `SYSTEM`.
Options: infer scope from the product files; drop scope; grant `GRANT` on `SYSTEM`.
[Answer]: Drop scope (wizard). Tables list privileges as reported; schemas show coverage counts.
