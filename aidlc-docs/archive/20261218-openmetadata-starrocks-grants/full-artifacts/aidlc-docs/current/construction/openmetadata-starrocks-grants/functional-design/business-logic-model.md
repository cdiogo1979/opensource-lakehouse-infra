# Business Logic Model: openmetadata-starrocks-grants

## Task flow (`python -m lakehouse_openmetadata grants`)
```
for env in (prod, uat):
    rows, edges = read_grants(env)                 # StarRocks, srv-openmetadata-grants
    objects     = catalog_objects(env)             # OpenMetadata: schemas + tables (fields: tags, tableType, extension)
    desired     = role_grants(build_model(products))
    values      = access_values(rows, edges, objects, desired, classes)   # pure
    ensure_property()                              # once per run
    for obj in objects:
        if normalise(obj.extension.accessGrants) != values[obj]: patch(obj, values[obj])
report counts (objects, changed, manual rows, unparsed, failures)
```
Text alternative: per environment, read the grant views and the catalog objects, compute each object's rows with pure functions, ensure the property exists, and patch only changed objects; print counts.

## Pure functions (`grants_model.py`)
| Function | Input | Output |
|---|---|---|
| `parse_grant_rows(rows, kind)` | `sys` rows | `GrantRow`s and unparsed rows |
| `inherited(rows, edges)` | grant rows, role edges | extra rows with `via` (cycle-safe) |
| `classify(row, desired, classes)` | one row | origin per privilege (BR-G5) |
| `effective(object, rows, objects)` | a catalog object, rows, the schema's objects | rows acting on it; on a schema with coverage counts (BR-G3) |
| `access_rows(object, rows, desired, classes)` | | sorted, merged `AccessRow`s (BR-G4, BR-G6) |
| `to_property(rows)` / `from_property(value)` | | `table-cp` value `{columns, rows}` and back |
| `needs_patch(current, desired)` | | bool |

## Integration points
- StarRocks query port as `srv-openmetadata-grants` (TLS as the other ingestion users).
- OpenMetadata: `GET /v1/metadata/types/name/table|databaseSchema?fields=customProperties`, `PUT /v1/metadata/types/{id}` (add property), `GET /v1/databaseSchemas`, `GET /v1/tables?databaseSchema=...&fields=tags,extension`, JSON-patch on `/v1/tables/{id}` and `/v1/databaseSchemas/{id}`.

## Testable properties (PBT-01; PBT Partial: PBT-02, -03, -07, -08, -09)
| Function | Category | Property |
|---|---|---|
| `to_property` / `from_property` | Round-trip | `from_property(to_property(rows)) == rows` |
| `access_rows` | Invariant | Rows are sorted and unique; every privilege of a covered grant is `product`/`platform`, never `manual`; row order of input doesn't change the output |
| `access_rows` with `desired = role_grants(model)` and rows = exactly that set | Oracle | No `manual` row on any object |
| `classify` | Invariant | Adding a privilege not in `desired` to a product role adds exactly one `manual` row and leaves the others unchanged |
| `effective` | Invariant | A row on an object appears only on that object; an `information_schema` row never appears; a schema's coverage count `k of N` equals the number of its objects of that kind holding the privileges |
| `inherited` | Invariant | Terminates on cycles; a child never gets a privilege its ancestors don't hold |
| `needs_patch` | Idempotence | After applying the patch, `needs_patch` is false (second run writes nothing) |
Generators: random roles (product, Metabase, platform, unknown), grant forms over 1-3 catalogs and databases, edges with cycles, objects of each kind.

## Trial points for Code Generation step 1
- GT-1: `sys.grants_to_roles` / `grants_to_users` / `role_edges` readable with `SELECT` only on 4.1.7; row forms for external-catalog grants, `ALL ... IN DATABASE` and `ALL` (expanded or not); whether `ALL TABLES` covers views.
- GT-2: `table-cp` custom property on `table` and `databaseSchema` in 2.1.1 (columns, row limit); patch with the sync bot.
- GT-3: whether `<product>-editor` / owners can edit custom properties.
