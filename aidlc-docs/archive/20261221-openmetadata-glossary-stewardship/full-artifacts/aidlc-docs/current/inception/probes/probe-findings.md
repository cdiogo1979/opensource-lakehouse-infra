# Probe findings: 20261221-openmetadata-glossary-stewardship

Live OpenMetadata 2.1.1 (revision 69b4f42), 2026-12-21. Part 1 is read-only: an admin token minted in memory as `openmetadata-status.py` does, no writes. Probe scripts were kept outside the repository.

## Part 1: read-only (done)

### T-1 OpenMetadata's MCP server: PASS
- App `McpApplication` is installed; endpoint `POST /mcp` (streamable HTTP, protocol 2025-03-26, `openmetadata-mcp-server` 1.0.0). `/api/v1/mcp` does not exist.
- 17 tools: `search_metadata`, `semantic_search`, `find_context`, `company_context`, `get_entity_details`, `get_persona_context`, `get_user_context`, `get_concept_context`, `create_entity`, `describe_entity_type`, `patch_entity`, `get_entity_lineage`, `create_lineage`, `get_test_definitions`, `create_test_case`, `root_cause_analysis`, `ontology_describe`. One prompt, `search_metadata`.
- What the skills need:
  - **Reads**: `get_entity_details` (up to 10 entities per call; custom properties under `extension`; certification with its validity; `include: context` adds attached glossary terms and primary and foreign keys; column paging).
  - **Glossary bindings**: `get_concept_context` (a term's definition, typed attributes, column bindings, profiles and sample values masked by the caller's permissions).
  - **Lineage**: `get_entity_lineage` (per column with `column`, following renames; `includeSql` for transformations).
  - **Writes**: `create_entity` (glossary terms, with `extension`, `owners`, `reviewers`) and `patch_entity` (RFC 6902, for example column tags and descriptions on a table). Both write immediately, and terms in a glossary with reviewers start in review.
  - **Ontology**: `ontology_describe` returns OpenMetadata's platform ontology (Turtle, about 83 kB) or a SPARQL view.
- What it lacks for this intent: a table profile and sample rows by table (it gives them only through a term's bindings), and the platform rules (GR-3 to GR-8, change sets, uat copy, certification from a score). These stay with glossary-mcp (C2), which reads profiles and sample rows through the REST API (`/v1/tables/{fqn}/tableProfile/latest?includeColumnProfile=true`, `/v1/tables/{id}/sampleData`).

### Search backend: DOWN (found, not changed)
- `lakehouse-local-openmetadata-search-1` (OpenSearch) had exited with code 137 about an hour before the probe; `/v1/search/query` returned 500 ("openmetadata-search: Name or service not known"). `search_metadata`, `semantic_search`, `find_context` and term search depend on it. It must be running for the agent; the out-of-memory risk (`OPENMETADATA_SEARCH_MEMORY_LIMIT`, default 2g) goes to Build and Test and to the docs.

### T-3 (read part) Term properties and relations
- Glossary terms have no custom properties today (`/v1/metadata/types/name/glossaryTerm`: `customProperties: []`).
- Glossary term fields include `relatedTerms` (typed relations), `synonyms`, `parent` and `children`, `conceptMappings` (SKOS alignments), `iri`, `mutuallyExclusive`, `entityStatus` (Draft, In Review, Approved, Archived, Deprecated, Rejected, Unprocessed) and `reviewers`.
- Relation types are a system setting (`glossaryTermRelationSettings`) with `domain`, `range`, `cardinality`, inverse, transitivity and RDF predicate. The built-in ones are `relatedTo`, `synonym`, `antonym`, `broader`/`narrower` (transitive), `partOf`/`hasPart`, `calculatedFrom`/`usedToCalculate` and `seeAlso`.
- Consequence for design: the relations in GR-1 can be relation types rather than custom properties: `identifies` (identifier → entity), the measure's home entity, `replacedBy` (deprecation), and `calculatedFrom` for derivatives (built in). Custom properties are then needed only for the term type, core flag, aggregation, formula and allowed values. To try in part 2.

### T-5 (read part) Certification
- Setting `assetCertificationSettings`: classification `Certification` (system, mutually exclusive) with tags `Bronze`, `Silver` and `Gold`; validity `P30D`, so a certification expires after 30 days unless it is set again. `get_entity_details` shows an expired badge as expired.
- Consequence: `certify` must run at least every 30 days (the sync DAG later), and GR-8 needs a mapping to one or more of the three levels.

### T-6 Column lineage transformation types: PARTLY
- Spark edges (`source: SparkLineage`, pipeline `default-main-tpch_medallion`) keep the OpenLineage type per column: `tpch_orders_db_brz → tpch_orders` has 11 column mappings, all `DIRECT IDENTITY`.
- View and MV edges (`source: ViewLineage`) carry no function: `tpch_orders → mv_tpch_day_nation_segment` maps `o_orderkey → orders` (probably a count, so a derivative) and `o_orderdate → order_date`; `tpch_orders → mv_tpch_current` renames `bronze_ingestion_timestamp → order_loaded_at`. For these edges the decision falls back on the view's SQL (`includeSql`) and the profiles.
- The silver tables have columns with no lineage: Iceberg's metadata columns `_file` and `_pos`, which OpenMetadata lists as table columns (13 columns on `tpch_orders`).

### Data values (for the profile comparison)
- Profiles are computed on a 10% static sample: `tpch_orders` has `rowCount` 15000, but `o_orderkey` shows `distinctCount` 1481 and `uniqueCount` 1519. Distinct and unique counts are sample-based and approximate, so the GR-6 check of a unique key can only give "likely unique" from profiles; that limit goes into the skill's `unknowns`.
- For strings, min and max are lengths (`o_clerk` 15 to 15). Columns have `nullProportion`, `distinctCount`, `uniqueCount`, `min`, `max` and `mean` (no median or histogram, as configured).
- Sample rows: 20 rows with all 13 columns.

### Catalog scope for tpch (prod)
- 18 prod tables: 8 silver (`tpch_customer` 12 columns, `tpch_lineitem` 20, `tpch_nation` 8, `tpch_orders` 13, `tpch_part` 13, `tpch_partsupp` 9, `tpch_region` 7, `tpch_supplier` 11: 93 columns), their 8 bronze tables `*_db_brz` (same column counts), and 2 MVs (`mv_tpch_current` 30 columns, `mv_tpch_day_nation_segment` 9). None is certified today.
- Glossaries: `sales-supply-chain` (domain of `default`, owner `maria-owner`) and `platform-observability`. `sales-supply-chain` has one term, `supplier` ("description for supplier"), created by `maria-owner` on 2026-12-18, before this intent; it was left alone. (Corrected in part 2: part 1 had said the glossaries have no terms without listing them.)

### T-2 (read part) OAuth
- OpenMetadata's MCP server is an OAuth 2.1 authorization server: `/.well-known/oauth-protected-resource` and `/.well-known/oauth-authorization-server` exist, with dynamic client registration (`/mcp/register`), authorization code with PKCE (S256), refresh tokens and revocation; tokens are verified against OpenMetadata's JWKS. Without a token, `/mcp` answers 401 with `WWW-Authenticate: Bearer resource_metadata=...`.
- The metadata advertises `http://localhost:8585/...`. The browser reaches that, but the LibreChat server, inside its container, cannot reach `localhost:8585` for the token endpoint. Part 2 must show how LibreChat (v0.8.9) completes the flow, and whether glossary-mcp can accept the same token (as a resource server whose authorization server is OpenMetadata's) and use it on OpenMetadata's REST API as the person.

## Part 2: live writes (approved 2026-12-21, done unless marked)

Users: `maria-owner` (member of `default-owner`, glossary owner of `sales-supply-chain`) and `joe-developer` (member of `default-developer` and `audit-developer`). Edits ran with short-lived OpenMetadata tokens for those users, signed with the server key in memory, so OpenMetadata applied their own permissions. There is no owner of another domain (`audit-owner` has no users), so T-4 made `joe-developer` a glossary owner of `sales-supply-chain` for the test and restored the owners afterwards.

### Search backend restarted
- `lakehouse-local-openmetadata-search-1` had been OOM-killed (`OOMKilled=true`, limit 2 GiB, heap 768 MiB) at 14:36Z. Started again; healthy; search answers. After start it used 1.29 of 2 GiB. Risk for Build and Test: search must stay up for the agent's term search.

### T-3 Custom properties and relation types: PASS, with two notes
- A custom property of type `enum` on `glossaryTerm` (`PUT /v1/metadata/types/{id}`) works; a term created with `extension: {probeTermType: ["entity"]}` keeps it (enum values are lists).
- A new relation type added to `glossaryTermRelationSettings` (`probeIdentifies`, cardinality, RDF predicate, not system defined) also creates a `relationshipType` entity.
- **Note 1**: creating a term with a typed relation in `relatedTerms` was refused (400 "Invalid request format"); creating it with a plain related term (`relatedTo`) and then patching `/relatedTerms/0/relationType` to `probeIdentifies` worked. glossary-mcp or the skill must create, then patch.
- **Note 2**: with no inverse relation defined, both terms show the same label (`probeIdentifies`), so direction is unreadable. Each relation type the platform adds needs an inverse (for example `identifies` / `identifiedBy`).
- Cleanup: both test terms hard-deleted; relation settings restored to the ten built-in types (the `relationshipType` entity went with them); the custom property removed by a JSON patch on the type (`customProperties: []` again). Undo works for all three.

### T-4 Term owners restricting edits: FAIL (as specified)
- A term created in the glossary gets the glossary's owners as inherited owners. Setting the term's owner to team `default-owner` works with a patch `add /owners` (`replace` was refused while the owners were inherited).
- `maria-owner` (in the owner team) can edit the term; `joe-developer` without glossary ownership is refused (403, `EditDescription`).
- **But** `joe-developer` as a glossary owner could still edit the term whose explicit owner is the `default-owner` team, and terms with inherited owners. The role `lakehouse-glossary-owner` (`isOwner()` on the glossary) lets every glossary owner edit every term. Term owners don't protect core terms (C4, option A as written).
- Possible ways (for the owner to decide): a deny rule on `glossaryTerm` for terms marked core of a product (tag or custom property) unless the user is in that product's owner team; or core terms in a glossary owned only by that product's owners (C4, option B).

### T-5 Certification: PASS for the platform, not for owners
- `PATCH add /certification` with tag `Certification.Bronze` on `tpch_orders` as `admin` works; OpenMetadata sets `appliedDate` and `expiryDate` (30 days). `remove /certification` clears it.
- As `maria-owner` (owner of the table through `default-owner`) it is refused: 403 `EditCertification`. So `certify` runs as a platform bot, never as the owner. NFR-3 already allows that.
- Cleanup: certification removed; the table's certification is `null` again.

### T-7 Term and description on a column in one patch: PASS
- One JSON patch on the table (`add /columns/{i}/tags/-` with a `Glossary` label, plus the column description) works as `maria-owner` (owner) and as `joe-developer` (developer, role `default-editor`).
- `o_custkey` had no description and no tags before; StarRocks column comments are not set today, so every column description in tpch comes from the term once mapped.
- Cleanup: reverted after each run; the table compared equal to its saved state (certification, the column's tags and description).

| Probe | Writes | Cleanup |
|---|---|---|
| T-2 | LibreChat: a test MCP entry for OpenMetadata's `/mcp` with OAuth (config change, LibreChat restarted); one sign-in as a product owner | Remove the entry, restart LibreChat; revoke the token |
| T-3 | One custom property on `glossaryTerm`; one test relation type (`identifies`); one test term in `sales-supply-chain` using both | Delete the term, the relation type and the property |
| T-4 | Owner of the test term set to the `default` owner group; edit tried as that owner and as another domain owner | Deleted with the term |
| T-5 | `Certification.Bronze` set on one tpch silver table, then removed | Removed in the probe |
| T-7 | One patch putting the test term and its description on one column of the same table, as owner and as developer | Reverted in the probe |

### T-2 OAuth from LibreChat to OpenMetadata's MCP server: PASS (sign-in and identity), chat not completed
- Set up (all temporary): a public OAuth client registered through `/mcp/register` (`token_endpoint_auth_method: none`); LibreChat connected to network `lakehouse-local_openmetadata-web`; `librechat.yaml` (main checkout) edited in place with an MCP server `openmetadata-probe` (`url: http://openmetadata:8585/mcp`, `requiresOAuth: true`, `oauth.authorization_url: http://localhost:8585/mcp/authorize` for the browser, `oauth.token_url: http://openmetadata:8585/mcp/token` for the server, the client id, scopes, `redirect_uri: http://127.0.0.1:3080/api/mcp/openmetadata-probe/oauth/callback`) and a probe model spec.
- Findings:
  1. LibreChat checks both OAuth URLs against `mcpSettings.allowedDomains`: the first attempt failed ("Failed to initiate OAuth flow") until `http://localhost:8585` was listed next to `http://openmetadata:8585`.
  2. LibreChat's MCP server titles must match `^[\p{L}\p{N}][\p{L}\p{N}\p{M}'’ -]*$`; a title with parentheses made LibreChat refuse its configuration and exit (down 16:03:22Z to 16:05:51Z).
  3. With both URLs allowed, the person's sign-in went LibreChat → OpenMetadata `/mcp/authorize` → Keycloak (realm `lakehouse`) → OpenMetadata consent page → LibreChat callback; the token exchange used PKCE; LibreChat connected and listed the 17 tools for that person (16:12:17Z).
  4. Identity: OpenMetadata's `oauth_access_tokens` and `oauth_refresh_tokens` rows for the client name `user_name = maria-owner`, so OpenMetadata treats the calls as the person, not a bot. Access token about 10 minutes, refresh token one year.
  5. The chat itself never got an answer, for a reason outside this probe: LibreChat cannot reach Anthropic. Rancher Desktop's DNS in the VM (`192.168.5.2`, through Docker's `127.0.0.11`) fails AAAA lookups (SERVFAIL or timeout) while A lookups work; Node's `getaddrinfo` then fails the whole name with `EAI_AGAIN`. Python containers and the host resolve fine. Seen with and without the probe network, so not caused by it; it blocks every model call in LibreChat, including the Lakehouse Data Agent. Not fixed (outside the intent).
- Cleanup: `librechat.yaml` restored in place from the backup (`git diff` empty), LibreChat restarted (two MCP servers again); the extra network disconnected; LibreChat's three token records for the probe deleted (MongoDB `tokens`); OpenMetadata has no API to delete a registered MCP client, so the client row was deleted in OpenMetadata's database (`oauth_clients`, cascading to its tokens and codes; 0 clients, tokens and codes left).
- Consequences for design: LibreChat needs a network path to OpenMetadata (`openmetadata:8585`) and both URLs in `allowedDomains`; each person signs in once and refreshes for a year (revocation and expiry belong in the design); OpenMetadata has no client management API, so the platform registers one client per environment once and keeps its id.

## Summary

| Probe | Result | Design consequence |
|---|---|---|
| T-1 OpenMetadata MCP server | Pass | Reads, lineage, term and table writes through it; profiles and sample rows by table through glossary-mcp (REST) |
| T-2 OAuth from LibreChat | Pass (sign-in, identity) | Network path and `allowedDomains`; one registered client; glossary-mcp to accept the same OpenMetadata token (to be designed and tested in Build and Test) |
| T-3 Term properties and relations | Pass | Relation types for `identifies`, home entity, `replacedBy` (with inverses); `calculatedFrom` for derivatives; custom properties for type, core, aggregation, formula, allowed values; create then patch for typed relations |
| T-4 Term owners protect core terms | Fail | C4 needs a new decision |
| T-5 Certification | Pass for a bot | `certify` as a platform bot; Bronze, Silver or Gold; 30-day expiry |
| T-6 Lineage transformation types | Partly | Spark edges `DIRECT IDENTITY`; view and MV edges need SQL and profiles |
| T-7 Term and description on a column | Pass | One patch per change set entry; owner and developer can both do it |

Found and handled: OpenSearch OOM-killed (restarted). Found, not handled: LibreChat cannot reach Anthropic because of AAAA lookups in Rancher Desktop's DNS.

## T-8 Move and delete of glossary terms (change request 2026-12-22): move PASS through `patch_entity`; delete not in MCP and not guarded

Live OpenMetadata 2.1.1, 2026-12-22, as `maria-owner` (owner of `sales-supply-chain`, token signed in memory as for T-4 and T-7). Temporary terms `T8 Probe Parent A`, `T8 Probe Parent B` and `T8 Probe Child` in `sales-supply-chain`; the child mapped to the unmapped bronze uat column `tpch_region_db_brz.r_comment`.

- **OpenMetadata's MCP server has no move and no delete tool.** Its write tools are `create_entity`, `patch_entity`, `create_lineage` and `create_test_case`. The REST API has `PUT /v1/glossaryTerms/{id}/moveAsync` (an async job) and `DELETE /v1/glossaryTerms/{id}`.
- **Move: PASS with one `patch_entity`** on the term: `replace` (or `add`) `/parent` with `{id, type: glossaryTerm}`, allowed for the owner. The term's name path changes at once (`…Parent A.T8 Probe Child` to `…Parent B.T8 Probe Child`); the mapped column's tag follows the new name path; moving a term with a child moves the child, and the child's column follows too; the search index finds the table by the new column tag.
- **Assets:** `GET /v1/glossaryTerms/{id}/assets` lists the term's tables and columns (as the owner), a direct read for the term's impact.
- **Delete: OpenMetadata does not guard it.** The owner's soft delete of the term in use was accepted without a warning and removed the tag from the column; restoring the term (`PUT /v1/glossaryTerms/restore`) did not bring the column's tag back. A hard delete of an unused leaf term works for the owner. A non-recursive delete of a term with a child is refused (400).
- **Consequence for GR-11:** the move needs no new write path (a `move_term` kind plans one `patch_entity`); "delete only if unused" must be enforced by glossary-mcp and the skill, and the delete call is not available through OpenMetadata's MCP server (unit design decision).
- **Cleanup:** the three terms hard-deleted (none left in search); the table's columns and tags compared equal to the saved state (version 0.4 to 0.5 in its history).

## T-9 Deprecation through OpenMetadata's approval workflow (Build and Test, 2026-12-22): PASS

Found by the tool-level live check of acceptance 8: `patch_entity` of `/entityStatus` to `Deprecated` by `maria-owner` (the glossary's owner) is refused with 403, "The lifecycle stage of glossaryTerm '…' is managed by the workflow 'GlossaryTermApprovalWorkflow' and changes only through it". OpenMetadata 2.1.1 lets only an active workflow that sets the status write it (`EntityRepository.checkEntityStatusNotOwnedByWorkflow`; the workflow's own writes are made as `governance-bot`). The workflow has no Deprecated stage. The owner chose to add one ("Workflow deprecates").

- **Trial:** a copy of the workflow with three nodes after the start event (`GlossaryTermCreated`): a `checkEntityAttributesTask` with rule `{"and":[{"some":[{"var":"relatedTerms"},{"==":[{"var":"relationType"},"replacedBy"]}]}]}`; on true a `setEntityAttributeTask` (`status` = `Deprecated`) and an end event; on false the workflow's first node as before. Temporary terms `T9 Old`, `T9 New`, `T9 Plain` in `sales-supply-chain`.
- **First run failed:** the check node threw a `NullPointerException` for every term (read from `/v1/governance/workflowInstanceStates`): a node needs `input: [relatedEntity]` and `inputNamespaceMap: {relatedEntity: global}` (and the set node `updatedBy` too), as every node OpenMetadata ships has.
- **With the inputs mapped: PASS.** New terms are still Approved; `maria-owner` adding `replacedBy T9 New` to `T9 Old` (one patch) set `T9 Old` to `Deprecated` within the first poll (about 2 s); a later description change kept it Deprecated; `T9 New` (with the inverse `replaces`) and `T9 Plain` (description changed) stayed Approved. The trigger excludes `entityStatus` changes, so the workflow's own write does not start it again.
- **Cleanup:** the workflow restored to the saved one (nodes and edges equal) after each run; the T9 terms hard-deleted (none left in search).
- **Consequences:** unit 1 adds the step to `GlossaryTermApprovalWorkflow` at each access sync and puts it back if lost (SR-10); unit 2's `deprecate_term`, `replace_term` and `split_term` add only the `replacedBy` relation, a term with that relation counts as deprecated at once (the workflow is asynchronous), and a `relate_terms` of type `replacedBy` is refused in favour of `deprecate_term`. Applied live from the worktree (workflow version 1.0, a second plan empty); the tool-level check of acceptance 8 then passed 19 of 19.
