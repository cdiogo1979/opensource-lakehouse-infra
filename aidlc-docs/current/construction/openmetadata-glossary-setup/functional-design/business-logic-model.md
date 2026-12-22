# Business Logic Model: `openmetadata-glossary-setup`

## Where it runs
In the access sync (`AccessSync.run`, task of `platform-openmetadata_sync` and the product scripts), right after `ensure_classifications`, as the sync bot (an OpenMetadata admin). Not in the bootstrap: `coreOf` needs the product files, which only the access sync reads; the bootstrap is followed by an access sync anyway. This refines FR-14 ("bootstrap and access sync").

## Flow (pure plan, then apply)
1. **Desired** `desired_setup(products) -> Setup`: E1 relation types, E2 properties (with `coreOf` values = sorted product names), E3 classifications and tags.
2. **Current** (I/O, `glossary_setup.py`): read `/v1/system/settings/glossaryTermRelationSettings`, `/v1/metadata/types/name/glossaryTerm?fields=customProperties`, classifications and tags by name, and, only when a `coreOf` value would go, the terms that use it (`/v1/glossaryTerms?fields=extension`, paged).
3. **Plan** `plan_setup(desired, current, used_core_values) -> list[SetupChange]`:
   - relation type missing → create; managed and different → update; same name not managed or system defined → conflict (left alone);
   - property missing → create; managed with a different type → conflict (a type cannot change in place); managed enum with missing values → update (values added); values no product has: removed if unused, else `keep` with the term count;
   - classification or tag missing → create; tags are never removed (they may be on columns and tables).
4. **Apply**: one `PUT /v1/system/settings` with the whole relation list (built-ins and other types kept as read, managed ones replaced or added); one `PUT /v1/metadata/types/{id}` per property to create or update; `PUT /v1/classifications` and `PUT /v1/tags` as `ensure_classifications` does.
5. **Report**: `report["glossary_setup"] = {"changes": n, "conflicts": [...], "kept": [...]}`; `--dry-run` lists the planned lines under `glossary_setup_changes` and `glossary_setup_notes`.

Read also: `GlossaryTermApprovalWorkflow` (`/v1/governance/workflowDefinitions/name/…`); planned by `workflow_change` (create, update, conflict or nothing) and written by `workflow_body` (SR-10).

## Status
`openmetadata-status.py` adds one line: `glossary setup: ok` or what is missing or in conflict (read only, from the same plan).

## Failure behaviour
- An OpenMetadata error stops the run with the error (as the rest of the access sync); nothing is half-written within one request, and the next run completes the plan (idempotent).
- A conflict is reported, not fixed: the run continues and exits 0; status shows it.
