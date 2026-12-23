# Functional Design Plan: unit 1 `openmetadata-glossary-setup`

Unit: `../../inception/application-design/unit-of-work.md` (C6). Requirements: GR-1, GR-2, GR-3, GR-9, FR-14. Canonical baseline: `aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md` (UPDATE at closure, execution-plan inventory). No new canonical component.

## Context read
- The access sync (`infra/openmetadata/lakehouse_openmetadata/access.py`, `AccessSync.run`) already ensures classifications (`ensure_classifications`), organization roles and the managed glossaries (one per domain, owned by the domain's product owners). The pure part lives in `access_model.py`.
- Probes T-3 and T-5: relation types live in the `glossaryTermRelationSettings` system setting, need inverses, and each added one creates a `relationshipType` entity; enum custom properties on `glossaryTerm` work (values are lists); undo works for all.

## Steps
- [x] Domain entities: the managed relation types, term custom properties and classifications, with their fixed values
- [x] Business logic: desired setup (pure), plan against current (create, update, keep, conflict), apply in the access sync, dry-run lines, status lines
- [x] Business rules: idempotence, never remove built-ins or hand-made objects, never remove a value in use, the order of steps in the run
- [x] Testable properties (PBT-01, advisory under Partial)

## Questions

### Q1 Core marker `coreOf`
Which form does the core marker take?
A) An enum custom property whose values are the product names, kept in step with the product files by the access sync (like the `LakehouseProduct` tags)
B) A free text property holding a product name
[Answer]: A (enum of the product names, kept in step by the access sync)

### Q2 `defaultAggregation` values
A) `sum`, `average`, `min`, `max`, `count`, `countDistinct`, `none` (`none` for measures that must not be added up, such as balances or rates)
B) Other set
[Answer]: A (seven values)

### Q3 `allowedValues` format (for `code` terms)
A) Markdown text, one `code: meaning` per line
B) JSON object `{code: meaning}` in a text property
[Answer]: A (Markdown, one `code: meaning` per line)

### Q4 Reason for a not-relevant column
A tag carries no text. Where does the reason go?
A) In the column description, as `Not relevant: <reason>` (the column has no term, so GR-4 does not apply)
B) Nowhere: the tag alone is enough
[Answer]: A (column description `Not relevant: <reason>`)

## Amendment: change request 2026-12-22 (table onboarding)
- [x] E3: add `LakehouseLifecycle` (`Active`, `EOL`, `Obsolete`, mutually exclusive, on tables), named like the other managed classifications; meanings of the tags; distinct from the column status `Obsolete`.
- [x] SR-6: the new classification is mutually exclusive.
- No questions: Q1 of the change request (classification) and GR-9/GR-10 settle it. The business logic model is unchanged (the classification is one more E3 item, planned, created and kept like the others).

## Amendment: change request 2026-12-22 (glossary management with mapping impact)
Unit 1 is unchanged: moves, replacements, splits and deletes use the existing relation types (`replacedBy` and the others) and term properties; trial T-8 needed no setup.

## Amendment: Build and Test of the change request, 2026-12-22 (trial T-9)
The note above no longer holds: OpenMetadata refuses an owner's status change, and the owner chose that its approval workflow deprecates terms ("Workflow deprecates"). Unit 1 now adds the step (SR-10, E5). No questions: the owner's choice and trial T-9 settle it.
