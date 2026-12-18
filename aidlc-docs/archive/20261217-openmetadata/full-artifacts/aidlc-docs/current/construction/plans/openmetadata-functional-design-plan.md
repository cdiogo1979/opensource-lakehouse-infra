# Functional Design Plan: `openmetadata`

## Steps
- [x] Read the unit context: requirements, execution plan inventory, application design; canonical baseline (product access, StarRocks SQL access, Airflow workflows, Metabase BI) and the audit product's gold contracts (`lineage_table_latest`, `lineage_column_latest`)
- [x] Answer the functional design questions below (question wizard)
- [x] Generate `domain-entities.md` (product, environment, domain, team, policy, asset, lineage row and edge, task result)
- [x] Generate `business-rules.md` (access derivation, data-value visibility, asset assignment, configuration generation, lineage mapping and stale edges, DAG order and skips, service users, secrets and logs, status)
- [x] Generate `business-logic-model.md` (DAG run, access sync, lineage publish, bootstrap; failures and edge cases; testable properties for PBT partial)
- [x] Check every FR and NFR is covered and that the trial points are listed as such

## Questions

## Question 1: Sample rows per table
How many sample rows does OpenMetadata keep per table?

A) 20 (recommended: enough to see the shape of the data, less data copied)

B) 50 (OpenMetadata's default)

C) 100

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2: Profiler sampling
How much of each table does the profiler read?

A) The whole table, with a per-table timeout (10 minutes) so a large table can't hold the run (recommended for the current data sizes)

B) A 10% sample of each table

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 3: People who haven't signed in yet
OpenMetadata creates a user at first sign-in. How are team memberships set for product members who haven't signed in yet?

A) The access sync creates their OpenMetadata user from Keycloak (username, name, email), so teams and permissions are right from their first sign-in (recommended)

B) Only people who have signed in get memberships; others get them at the next daily sync after their first sign-in

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 4: Metabase content in scope
Which Metabase content is ingested?

A) Only the products' collections (the closed per-product, per-environment collections the Metabase sync manages), assigned to the product's domain; personal collections are left out (recommended)

B) Every collection the ingestion account can see, including shared collections that people create outside the products' collections

X) Other (please describe after [Answer]: tag below)

[Answer]: A
