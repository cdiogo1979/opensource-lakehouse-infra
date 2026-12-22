# Code Generation Plan: change request 2026-12-22 (glossary management with mapping impact)

Requirements: GR-11, FR-1, FR-4, FR-22, FR-23, acceptance 8, trial T-8 (`../../inception/requirements/requirements.md`, `../../inception/probes/probe-findings.md`). Designs: unit 2 BR-24 (amended), BR-25 to BR-32; unit 3 AR-22 to AR-26 (amendments in the unit 2 and unit 3 functional design plans). Unit 1 is unchanged.

Delivery: local commits on `om-glossary` after `0678ab3`. Nothing is pushed before the deploy handoff.

## Before: the pending unit 1 fix (commit 1)
- [x] 0. Commit the uncommitted status-line fix from the live run (`glossary_setup_model.py`: "Glossary setup: ok (relation types, term properties, column status, layer, lifecycle and certified tags)", and its test).

## Unit 2: glossary-mcp (commit 2)
- [x] 1. `catalog.py`: `Term` gains its parent, children and glossary (name path); a `TermImpact` (columns with table, environment, product, owners, `own`; children; relations; core marker; `can_delete` and reasons; unreadable assets) built from the term's assets and the tables named (BR-25); the caller's ownership of a table (directly or through a team).
- [x] 2. `changes.py`:
  - `move_term` (BR-27): one `patch_entity` on `/parent`; blocks for another glossary, the term itself or one of its children, a name already used under the new parent, other changes on the moved subtree in the same set, BR-8;
  - `replace_term` (BR-28, combine with two or more terms): deprecation with `replacedBy`, one table patch per own prod table moving the columns and their descriptions (GR-4); `by` created in the same set allowed;
  - `split_term` (BR-30): deprecation with `replacedBy` all new terms; per own column its assigned term or `not_relevant` with a reason; `unassigned` and outside-`into` assignments block;
  - `delete_term` (BR-31): one item with tool `delete_unused_term` and the term's version; blocks unless `can_delete`, with `dangling_relation`, column and child findings;
  - conflicts (BR-26, BR-29): `other_owner` (warn, not written), `one_live_term` (block for that table), `core`; description refresh limited to own tables, others as `other_owner`;
  - verification (BR-17, BR-32): a move by name paths, a delete by the term's absence.
- [x] 3. `service.py`, `server.py`: tool `term_impact(term)`; tool `delete_unused_term(term, version)` (re-reads the impact as the caller, then `DELETE /v1/glossaryTerms/{id}?hardDelete=true&recursive=false` only when `can_delete` and the version matches; refuses otherwise); `om_client` gets the delete call; `plan_changes` description names the new kinds; BR-24 exception documented in the module docstring.
- [x] 4. Tests (`tests/glossary_mcp/`, strategies extended with term hierarchies, owners and assets):
  - examples per rule (move blocks, replace and combine moves, split assignments, delete blocks and the guarded delete refusing a term in use or changed, other owners not written, one live term blocked);
  - properties from the unit 2 design: replace leaves no own column on a replaced term; split has items only with every own column assigned; delete item ⇔ no dependants (brute-force oracle); move then move back gives the original name paths; no glossary management set writes a table the caller does not own;
  - server tool list and signatures.
- [x] 5. `aidlc-docs/current/construction/glossary-mcp/code/` summary updated.

## Unit 3: Glossary Steward agent (commit 3)
- [x] 6. Skill files (`infra/librechat/skills/glossary-steward/`), every step in its file (FR-19):
  - new `glossary-management.md`: when it applies; confirm the working glossary (AR-21); impact summary (AR-22); each action's steps and decisions one at a time (AR-23: improve, move, remove, replace, combine, split); conflicts and their ways out (AR-24); preview, approval, apply, the delete through `delete_unused_term` (AR-25); verify; uat copy; other owners and the message to send (AR-26); answer parts;
  - `glossary-terms.md`: narrowed to creating terms, synonyms, relations and new-term descriptions; points to `glossary-management` for changes to existing terms;
  - `00-contract.md`: the skill list and tool map (`term_impact`, `delete_unused_term`); "never delete in OpenMetadata's UI";
  - `assemble-agent-instructions.py` run; `--check` current.
- [x] 7. `infra/librechat/librechat.yaml`: the fourth starter "Change the glossary: improve, move, combine, split or remove terms" (edited in place: single-file mount).
- [x] 8. Tests (`tests/librechat/`): the new skill assembled once, between `glossary-health` and `glossary-terms`; skills name only real tools and kinds (`term_impact`, `delete_unused_term`, `move_term`, `replace_term`, `split_term`, `delete_term`); four starters; LibreChat config schema.
- [x] 9. Docs: `docs/reference/glossary-steward.md` (glossary management, impact, conflicts, the one write of glossary-mcp, why not delete in the UI), `docs/journeys/data-product-owner.md`, `docs/reference/limitations.md` (OpenMetadata's unguarded delete; moves within a glossary only; other owners remap themselves); unit 3 code summary.

## Checks and Build and Test
- [x] 10. Offline: host suite; assembler `--check`; glossary-mcp image build and in-image tests; compose config; LibreChat config schema.
- [x] 11. Commits: one per unit (and commit 1), each ending with the Co-Authored-By line.
- [x] 12. Build and Test instructions: a step for acceptance 8 (improve, move, combine, split, remove unused, remove in use refused, other owner's column reported), using temporary terms and restoring the glossary afterwards where wanted.
- [ ] 13. Live (when LibreChat has model credits again): restart glossary-mcp (rebuilt) and LibreChat from the worktree, then the remaining earlier steps (6, propagation, the reply without the code, 10 to 12) and acceptance 8.

## Amendment in Build and Test (2026-12-22): deprecation through OpenMetadata's workflow (trial T-9)
- [x] 14. Unit 1: the deprecation step in `GlossaryTermApprovalWorkflow` (SR-10), tests, design records, code summary; applied live from the worktree.
- [x] 15. Unit 2: deprecations add only `replacedBy` (BR-33); `Term.deprecated` counts the relation; `relate_terms` of type `replacedBy` blocked; the fake refuses status patches; code summary.
- [x] 16. Assembler: a skill ending in a line of spaces gave a blank line the YAML block cannot round-trip (found by Hypothesis); trailing blank lines dropped after trimming.
- [x] 17. Docs: `docs/reference/openmetadata.md` (the step), `docs/reference/glossary-steward.md` (status set by the workflow).
- [x] 18. Checks: host suite; tool-level live check of acceptance 8 (19 of 19).
