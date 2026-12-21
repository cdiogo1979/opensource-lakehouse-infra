# Services (the owner's flows)

Every flow ends with the agent's four-part answer (FR-16). "Run the change set" means: the agent shows the preview from `plan_changes`, waits for the owner's approval, runs the listed C3 calls in order, then calls `verify_changes` and reports what applied.

## S1 Map a table (skill `column-mapping`)
1. `table_overview(table)`; C3 `get_entity_details(table, include: context)` for keys and attached terms.
2. For each unmapped column: C3 `search_metadata` / `find_context` for candidate terms (core terms of the product first), sample rows and profile from step 1, the Ossie field when the product has one, and the Spark code when the owner points to it.
3. Proposal: term per column (existing or new), not relevant with reason (for example Iceberg `_file`, `_pos`) or obsolete, the table's entity term (`check_entity`) and its layer.
4. `plan_changes`; GR-5 conflicts and missing terms come back as findings; run the change set.
5. `validate_table`, `score` for the table.

## S2 Propagate (skill `lineage-propagation`)
1. `propagation_candidates(table, both, 1..3)`.
2. For view and MV edges without a function, C3 `get_entity_lineage(includeSql)` and `compare_profiles`.
3. Proposal per candidate: same term, or a new derived term related by `calculatedFrom`; several upstream columns: the real upstream or a new term. Candidates in another product: reported only (GR-7).
4. `plan_changes`; run the change set.

## S3 Describe or change a term (skill `glossary-terms`)
1. C3 `get_concept_context(term)` (definition, relations, column bindings, masked profiles and samples).
2. Draft (on request, FR-5) or change; duplicates against existing and core terms; a core term of another product: refuse and propose reuse (GR-2).
3. `plan_changes` with `update_term`; `plan_refresh_descriptions(term, both)` for GR-4; run both change sets.

## S4 Health (skill `glossary-health`)
1. `score(product, env)`, `work_queue(product, env)`.
2. Report coverage, meaningful coverage, eligibility and expiry; recommend the next actions; tell the owner when an admin should run `glossary-certify`.

## S5 Copy to uat (any skill, after prod changes)
`plan_copy_to_uat(table or product)`; run the change set; `score(product, uat)`.

## S6 Certify (admin, outside the chat)
`lakehouse.sh glossary-certify <product> --env prod --dry-run`, then without `--dry-run`; repeated within 30 days (expiry).

## S7 Sign-in (first use)
The first call to either MCP server starts LibreChat's OAuth flow: OpenMetadata `/mcp/authorize`, Keycloak sign-in, OpenMetadata consent, LibreChat callback. The refresh token keeps the person signed in (one year in 2.1.1).
