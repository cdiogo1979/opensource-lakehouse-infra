# Functional Design — Glossary stewardship (Glossary Steward, glossary-mcp, glossary setup)

Current design of the data product owner's glossary work in OpenMetadata, delivered by the intent [OpenMetadata glossary stewardship](../../../archive/20261221-openmetadata-glossary-stewardship/intent-summary.md) (2026-12-21 to 2026-12-23). User documentation: `docs/reference/glossary-steward.md`; the glossary model in `docs/reference/openmetadata.md`.

## Responsibility

Help a product owner build the glossary of their domain in OpenMetadata (terms with types, hierarchy and relations), onboard each table (layer, lifecycle, description), map every column to a term, propagate terms over lineage, and change the glossary with its impact on the mapped columns resolved. OpenMetadata is the store and the truth for terms and mappings; Git versioning of the glossary is not part of it.

## Components

| Component | Where | Does |
|---|---|---|
| Glossary setup | `infra/openmetadata/lakehouse_openmetadata/glossary_setup_model.py` (pure), `glossary_setup.py`; run by the access sync as `lakehouse-sync-bot` | The OpenMetadata objects the rules need, idempotently |
| glossary-mcp | `infra/glossary-mcp/` (image `local/lakehouse-glossary-mcp:1.0.0`, service in `compose.librechat.yml`, networks `librechat` and `openmetadata-web`) | The glossary rules as MCP tools, run as the signed-in person with their OpenMetadata token |
| Glossary Steward | `infra/librechat/librechat.yaml` model spec `glossary-steward` (Anthropic `claude-sonnet-5-5`); skills in `infra/librechat/skills/glossary-steward/*.md`, assembled into its `promptPrefix` by `scripts/setup/assemble-agent-instructions.py` | The conversation with the owner; writes through OpenMetadata's own MCP server |
| Certification | `scripts/operations/glossary-certify.py` (`lakehouse.sh glossary-certify <product> [--env] [--include-retired] [--dry-run]`) | Sets and removes `Certification.Certified` as a bot (owners may not) |

LibreChat reaches two MCP servers, `openmetadata` (OpenMetadata's `/mcp`) and `glossary` (glossary-mcp), each with its own OAuth sign-in client registered with OpenMetadata by `start-librechat` (`scripts/setup/register-openmetadata-mcp-client.py`, ids in `.runtime/credentials/openmetadata-librechat-oauth-client.json`). One client per server, because OpenMetadata revokes all of a client's refresh tokens for a person at each refresh.

## Glossary rules

- **GR-1 Types**: `entity`, `identifier` (`identifies` an entity), `attribute`, `code` (allowed values), `measure` (`measureOf` its home entity, default aggregation), `metric` (formula over terms), `technical`.
- **GR-2 Core terms**: a `coreOf` marker names the product; a label only (OpenMetadata lets every glossary owner edit every term, trial T-4). The agent changes a core term only for that product's owner.
- **GR-3 Column state**: one term, or `NotRelevant` (reason in the description, `Not relevant: <reason>`) or `Obsolete` (classification `LakehouseColumnStatus`); a column with a term never has a status tag.
- **GR-4** A mapped column's description is its term's; a term's description change refreshes its columns.
- **GR-5** No two live columns of one table share a term (an obsolete one may share with its replacement).
- **GR-6 Entity table**: has the entity's identifier columns (unique by profile when one exists) and is not a rollup.
- **GR-7 Propagation** up and down column lineage, within the product, always a proposal; identity or rename keeps the term, a cast, rescale or aggregation gets a derived term; profiles decide only when the edge does not.
- **GR-8 Coverage** = (mapped + not relevant + obsolete) ÷ counted columns (`_file`, `_pos` not counted); meaningful coverage = mapped ÷ (counted − not relevant − obsolete). Certified when coverage ≥ 90%, GR-5 holds and GR-6 holds for an entity table.
- **GR-9 Onboarding first**: layer (`LakehouseLayer` Bronze, Silver, Gold; proposed from name and lineage), lifecycle (`LakehouseLifecycle` Active, EOL, Obsolete; stated by the owner, never guessed) and a short description in the owner's words, one question at a time, in one change set.
- **GR-10 Active focus**: EOL and Obsolete tables are out of the queue, mapping, propagation targets, scores and certification unless the owner names them; a table not onboarded counts as Active and is queued first.
- **GR-11 Glossary changes with mapping impact**: before any change to an existing term (description, move, remove, replace, combine, split) the impact is shown (`term_impact`), conflicts block until resolved, and only the owner's own tables are written.

## Glossary setup (access sync)

- Relation types with inverses in `glossaryTermRelationSettings`, next to the built-ins: `identifies`/`identifiedBy`, `measureOf`/`hasMeasure`, `replacedBy`/`replaces`; written in one request from the list just read.
- Custom properties on `glossaryTerm`: `termType`, `coreOf` (values: product names, plus values still in use), `defaultAggregation`, `formula`, `allowedValues`.
- Classifications `LakehouseColumnStatus`, `LakehouseLayer`, `LakehouseLifecycle` (mutually exclusive); the tag `Certified` in OpenMetadata's own `Certification`.
- **Deprecation step** in `GlossaryTermApprovalWorkflow`: three `Lakehouse…` nodes right after the start event (check for a `replacedBy` relation; on true set status `Deprecated` and end; on false the workflow's first node as before), each with its inputs mapped (`relatedEntity`, `updatedBy`). OpenMetadata 2.1.1 lets only that workflow change a term's status (an owner's patch gets 403), so this is how a term becomes Deprecated, within seconds of the relation (trial T-9).
- Everything carries the managed marker; built-ins and hand-made objects of the same name are left alone and reported as conflicts; a lost workflow step is added again, a stale one updated, an unexpected workflow (not one start edge) is a conflict. A second run writes nothing. `openmetadata-status` shows a `Glossary setup` line.

## glossary-mcp

- **Tools**: `table_overview`, `validate_table`, `validate_product`, `check_entity`, `compare_profiles`, `propagation_candidates`, `term_impact`, `plan_changes`, `plan_refresh_descriptions`, `plan_copy_to_uat`, `verify_changes`, `score`, `work_queue`, `delete_unused_term`.
- **As the caller**: every read uses the person's OpenMetadata token, so their roles apply; profiles and sample rows only when their value roles allow.
- **No writes but one**: plans are change sets of items for OpenMetadata's MCP tools (`create_entity`, `patch_entity`), with versions and a digest; the agent runs the items after approval and `verify_changes` reports each as applied, missing or changed. The one write is `delete_unused_term`: it checks the term's impact and version again and hard-deletes it only when nothing depends on it (OpenMetadata deletes a term in use without a warning and drops its column tags, which a restore does not bring back; T-8).
- **Change kinds**: `create_term`, `update_term`, `relate_terms`, `deprecate_term`, `map_column`, `unmap_column`, `set_column_status`, `set_table_entity`, table onboarding, and the management kinds `move_term`, `replace_term`, `split_term`, `delete_term`, `unrelate_terms`.
- **Management rules**: move within the same glossary only, as one `/parent` patch (columns and child terms follow); replace and combine deprecate each old term with `replacedBy` and move the owner's prod columns to the term that stays, with its description; split needs, for each own column, a new term or not relevant (`unassigned` blocks); the terms that stay or that a split creates must already exist (created in an earlier change set); delete only when unused, else blocked with its impact (`in_use`, `dangling_relation`). Deprecation is the `replacedBy` relation only (no status op); a term with that relation counts as deprecated at once; `relate_terms` of type `replacedBy` is blocked in favour of `deprecate_term`.
- **Conflicts** (`conflict <kind>: …`) block: `one_live_term` (GR-5 after the moves), `unassigned`, core term of another product, other changes on a moved subtree. Other owners' tables are reported (`other_owner`, with owners), never written; uat follows with `plan_copy_to_uat`.
- **Scores and queue**: coverage, meaningful coverage and eligibility per table; the queue orders onboarding first, then tables just under 90%, then columns one propagation away.

## Glossary Steward

- Skills, in name order: `00-contract` (answer contract: Result, Analysis plan, Unknowns, Recommendations, then the same as JSON; tool map; the approval flow), `01-table-onboarding`, `column-mapping`, `glossary-health`, `glossary-management`, `glossary-terms`, `lineage-propagation`. Every step of a process is in its skill file; the assembler's `--check` (run by the tests) fails when `librechat.yaml` differs.
- **Approval**: a change set ends with a preview and `Approval code: <8 hex>`; only `apply <code>` approves; a blocked set has no code. After applying, the Steward verifies and offers the next step.
- **Working glossary**: confirmed with the owner before creating or changing terms (the glossary of the product's domain proposed).
- **Glossary management**: impact summary first, decisions one at a time, conflicts resolved with the owner, deletes only through `delete_unused_term` (never OpenMetadata's screens), other owners listed with a message to send.
- Starters: work queue, onboarding, mapping, "Change the glossary: improve, move, combine, split or remove terms".

## Failure behavior

- A blocked change set has no items and no approval code; a change made in OpenMetadata after the preview shows as `changed` at verification.
- A table the person cannot read is reported as unreadable in an impact, which then cannot allow a delete.
- Without OpenMetadata at `start-librechat`, the sign-in clients are not registered (`not-registered`); start OpenMetadata and run it again.

## Testable properties (Hypothesis; partial PBT)

Setup: a second run plans no writes; unmanaged objects are unchanged; used enum values stay; the workflow step settles in one run and comes off as it went on. glossary-mcp: column patch round trip; coverage bounds; GR-5 against a brute-force oracle; verify after apply gives applied; idempotent apply; stable digest; blocked sets have no items; onboarding oracle; retired tables out of scores and queue; replace leaves no own column on a replaced term; split needs complete assignments; delete planned only when the impact is empty; move round trip; no management set writes another owner's table. Steward: assembly is deterministic and round-trips through the YAML block; every skill appears once in name order.

## Verification and limits

- Verified (2026-12-22): host suite 1425 passed, 6 skipped; glossary-mcp in its image 83 passed, 1 skipped; the setup applied live (second plan empty); the Steward live through LibreChat for term creation, mapping, OpenMetadata check and uat copy; acceptance 8 (glossary management) at tool level against OpenMetadata as an owner, 19 of 19.
- **Not verified live through LibreChat** (no model credits at the time; accepted at closure): batch onboarding, propagation, the reply without the approval code, integration steps 10 to 12 and glossary management in conversation. A follow-up in `docs/future-work.md`.
- OpenMetadata 2.1.1 limits: no move or delete tool in its MCP server (move via `/parent` patch); one owning team per glossary (owners are users); core terms are not protected by OpenMetadata.
