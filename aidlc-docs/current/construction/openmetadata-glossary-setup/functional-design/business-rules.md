# Business Rules: `openmetadata-glossary-setup`

- **SR-1 Idempotent**: applying the plan and planning again gives no create or update (NFR-2).
- **SR-2 Built-ins and others untouched**: built-in relation types and any type, property, classification or tag not carrying the managed marker are never changed or removed; same-name hand-made objects are conflicts.
- **SR-3 Inverses**: every managed relation type has its inverse managed too, and the pair names each other.
- **SR-4 Values in use stay**: a `coreOf` value is removed only when no term uses it; managed tags are never removed. `termType` and `defaultAggregation` values are fixed in code; removing one later goes through the same in-use check.
- **SR-5 Core marker follows products**: `coreOf` values equal the product names, plus values still in use (GR-2; it is a label, OpenMetadata does not enforce it).
- **SR-6 Exclusive tags**: `LakehouseColumnStatus`, `LakehouseLayer` and `LakehouseLifecycle` are mutually exclusive, so a column is either not relevant or obsolete, and a table has one layer and one lifecycle (change request 2026-12-22).
- **SR-7 Not-relevant reason**: stored in the column description as `Not relevant: <reason>` (Q4 A); a column with a term never carries a status tag (checked by unit 2, GR-3).
- **SR-9 Certified tag**: `Certification.Certified` is added to OpenMetadata's classification; nothing else in it changes (change of 2026-12-21, unit 2 clarification C1).
- **SR-10 Deprecation step (Build and Test, 2026-12-22, trial T-9)**: OpenMetadata's `GlossaryTermApprovalWorkflow` gets three nodes named `Lakehouse…` right after its start event: a check for a `replacedBy` relation, on true set the status to `Deprecated` and end, on false the workflow's first node as before. The rest of the workflow is kept as read; the step is added again when lost and updated when stale; a missing workflow, or a start event without exactly one edge, is a conflict (never written). The workflow is the only writer of a term's status in OpenMetadata 2.1.1.
- **SR-8 One setting write**: the relation list is written in one request, from the list just read, so built-ins and others are kept as read.

## Testable properties (PBT-01; advisory under Partial, PBT-02/03/07/08/09 apply in code)
| Component | Property | Category |
|---|---|---|
| `plan_setup` | apply(plan(desired, current)) to current, then plan again → only `keep` and `conflict` (SR-1) | Idempotence |
| `plan_setup` | for any current state with extra unmanaged types, properties, tags: none of them appears in a create, update or removal (SR-2) | Invariant |
| `merge_relation_types` | output = input built-ins and unmanaged types (unchanged, same order) + managed desired types; length and names checked (SR-8) | Invariant |
| `desired_setup` | every managed relation type's inverse is managed and points back (SR-3) | Invariant |
| `plan_setup` | a `coreOf` value used by a term is never removed (SR-4) | Invariant |
| `coreOf` enum values | the property's values, written then read back through the model's (de)serialiser, are unchanged | Round-trip (PBT-02) |
