# Requirement Verification Questions: OpenMetadata StarRocks grants

Intent: show the live StarRocks access grants on schemas and on tables, views and materialized views in OpenMetadata (StarRocks only; read from StarRocks, hand-made grants included).

## Question 1: Where the grants appear
A) On schemas and on tables, views and MVs (a custom property on each)
B) On tables, views and MVs only
C) On databases (catalogs) too, plus A
X) Other (please describe after [Answer]: tag below)

[Answer]: A (wizard, 2026-12-18)

## Question 2: Grants that cover a table through its schema
Most product grants are database-scoped (`SELECT ON ALL TABLES IN DATABASE d`).
A) Effective: a table lists the grants on itself and those reaching it through its schema and catalog, each with its scope
B) Direct only: a table lists grants naming that table; schema-wide grants appear only on the schema
X) Other (please describe after [Answer]: tag below)

[Answer]: A (wizard)

## Question 3: How grantees are shown
A) The StarRocks role, with the Keycloak group and OpenMetadata team it maps to; users holding a privilege directly listed by name
B) StarRocks roles and users only
C) A, and every user holding the role expanded
X) Other (please describe after [Answer]: tag below)

[Answer]: A (wizard)

## Question 4: Grants not made by the platform
A) Listed and marked (for example "manual") when the product files do not explain them
B) Listed without marking
X) Other (please describe after [Answer]: tag below)

[Answer]: A (wizard)

## Question 5: Platform and service grantees
(`role_platform_admin`, built-in roles such as `root`, `db_admin`, and service users such as `srv-openmetadata`)
A) Included and marked as platform
B) Left out
X) Other (please describe after [Answer]: tag below)

[Answer]: A (wizard)

## Question 6: When the grants are refreshed
A) Each daily OpenMetadata sync and each product script run
B) Daily sync only
X) Other (please describe after [Answer]: tag below)

[Answer]: B (wizard): daily sync only; product changes show at the next daily run or with `openmetadata-status --sync-now`

## Question: Security Extensions
Should security extension rules be enforced for this project?

A) Yes — enforce all SECURITY rules as blocking constraints (recommended for production-grade applications)

B) No — skip all SECURITY rules (suitable for PoCs, prototypes, and experimental projects)

X) Other (please describe after [Answer]: tag below)

[Answer]: B (wizard)

## Question: Property-Based Testing Extension
Should property-based testing (PBT) rules be enforced for this project?

A) Yes — enforce all PBT rules as blocking constraints

B) Partial — enforce PBT rules only for pure functions and serialization round-trips

C) No — skip all PBT rules

X) Other (please describe after [Answer]: tag below)

[Answer]: B (wizard): Partial

## Question: Resiliency Extensions
Should the resiliency baseline be applied to this project?

A) Yes — apply the resiliency baseline as directional best practices and design-time guidance

B) No — skip the resiliency baseline

X) Other (please describe after [Answer]: tag below)

[Answer]: B (wizard)
