# Domain Entities: `openmetadata-glossary-setup`

All objects below are **managed**: their description starts with the platform marker (`Managed by the lakehouse platform`, `access_model.MANAGED`). Names are fixed in the pure model (`glossary_setup_model.py`, new, next to `access_model.py`).

## E1 Relation types (system setting `glossaryTermRelationSettings`)
Added next to the ten built-in types, which stay as they are. Each pair names its inverse, so both terms show a readable label (T-3 note 2). RDF predicates under `https://lakehouse.local/ontology/`.

| Name | Inverse | From term type → to term type (documented; OpenMetadata does not check) | Cardinality | Functional | Category |
|---|---|---|---|---|---|
| `identifies` | `identifiedBy` | identifier → entity | MANY_TO_ONE | yes | associative |
| `identifiedBy` | `identifies` | entity → identifier | ONE_TO_MANY | no | associative |
| `measureOf` | `hasMeasure` | measure, metric → entity (home entity) | MANY_TO_ONE | yes | associative |
| `hasMeasure` | `measureOf` | entity → measure, metric | ONE_TO_MANY | no | associative |
| `replacedBy` | `replaces` | deprecated term → its replacement(s) | MANY_TO_MANY (a split has several) | no | associative |
| `replaces` | `replacedBy` | replacement → deprecated term | MANY_TO_MANY | no | associative |

All: not symmetric, not transitive, irreflexive, asymmetric, cross-glossary allowed (a term may identify another domain's entity), not system defined. Derivatives and metric formulas use the built-in `calculatedFrom` / `usedToCalculate`.

## E2 Custom properties on `glossaryTerm`
| Name | Type | Values | Applies to (documented) |
|---|---|---|---|
| `termType` | enum, single | `entity`, `identifier`, `attribute`, `code`, `measure`, `metric`, `technical` | every term (GR-1) |
| `coreOf` | enum, single | the product names in the product files (Q1 A) | core terms only (GR-2) |
| `defaultAggregation` | enum, single | `sum`, `average`, `min`, `max`, `count`, `countDistinct`, `none` (Q2 A) | `measure` |
| `formula` | text | a formula over term names | `metric` |
| `allowedValues` | markdown | one `code: meaning` per line (Q3 A) | `code` |

Enum values are stored as lists (`["entity"]`, T-3).

## E3 Classifications
| Classification | Tags | Mutually exclusive | Placed on |
|---|---|---|---|
| `LakehouseColumnStatus` | `NotRelevant`, `Obsolete` | yes | columns (GR-3) |
| `LakehouseLayer` | `Bronze`, `Silver`, `Gold` | yes | tables (GR-9) |
| `LakehouseLifecycle` | `Active`, `EOL`, `Obsolete` | yes | tables (GR-9, GR-10; change request 2026-12-22) |

| `Certification` (OpenMetadata's, not managed) | adds `Certified` only | yes (as shipped) | tables (GR-8, one level; unit 2 clarification C1, 2026-12-21) |

The `Certification` classification is never created, changed or removed by the platform; when it is missing the run reports a conflict.

A not-relevant column's reason is its description, `Not relevant: <reason>` (Q4 A); this unit only defines the tag, the agent writes the description (unit 2 change sets).

`LakehouseLifecycle` tags mean: `Active` the table is in use and its quality is improved; `EOL` the table is being retired (still served, no new work); `Obsolete` the table is no longer used. They are distinct from the column status `LakehouseColumnStatus.Obsolete` (different classification, different fully qualified name).

## E4 Setup plan item
`SetupChange(kind, name, action, detail)`: kind `relation_type`, `property`, `property_value`, `classification`, `tag`; action `create`, `update`, `keep` (a value still in use), `conflict` (a hand-made object of that name). Reported in the run report and in `--dry-run`.

## E5 Deprecation step (`GlossaryTermApprovalWorkflow`, SR-10)
| Node | Type | Does |
|---|---|---|
| `LakehouseCheckIfGlossaryTermIsReplaced` | `checkEntityAttributesTask`, input `relatedEntity` | true when the term has a `replacedBy` relation |
| `LakehouseSetGlossaryTermStatusToDeprecated` | `setEntityAttributeTask` (`status` = `Deprecated`), inputs `relatedEntity`, `updatedBy` | sets the status, as the workflow |
| `LakehouseDeprecatedEnd` | `endEvent` | ends the run |

Edges: start event → check; check true → set → end; check false → the node the start event led to before. Written by one `PUT /v1/governance/workflowDefinitions` of the workflow as read (name, display name, description, trigger, nodes, edges, config).

## Relationships
- E1 and E2 are read by unit 2 by name (`rules`, `changes`); E3 tags are read and written through table patches by the agent.
- `coreOf` values follow the products (the same source as `LakehouseProduct` tags); a removed product's value stays while a term uses it.
