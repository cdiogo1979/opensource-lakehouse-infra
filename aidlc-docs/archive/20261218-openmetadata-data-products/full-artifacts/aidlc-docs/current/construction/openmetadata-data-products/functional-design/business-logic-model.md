# Business Logic Model: openmetadata-data-products

## Flow

```
product files --parse--> Product(domain) --desired_access--> AccessModel(products, teams, domains, data_products, ...)
OpenMetadata --read managed + hand-made--> current catalog
plan_catalog(desired, current) -> [CatalogChange ...]   (pure)
AccessSync.run: teams/users (today) -> catalog changes in BR-D5 order -> assign_assets (domain = product's slug, data product assets)
```

Text alternative:
- The product files are parsed into products, each with a domain.
- The desired model groups the products by domain slug.
- The sync reads both managed and hand-made domains, and managed data products.
- A pure planner compares desired and current and lists the changes.
- The sync applies the changes in the BR-D5 order, then assigns the assets.

## Pure functions (unit and property tested)
| Function | Input to output |
|---|---|
| `domain_slug(display)` | display text to slug, or `ProductError` |
| `parse_product` | file with or without `domain` to `Product.domain` |
| `check_collisions` | products, failing when one slug has two spellings |
| `desired_catalog(products, admins)` | `DomainSpec`s and `DataProductSpec`s |
| `plan_catalog(desired, current)` | ordered list of `CatalogChange(action, kind, name, detail)` with `kind` in `domain`, `data_product`, and `action` in `create`, `update`, `move`, `delete`, `use` (hand-made) |
| `apply_catalog(current, changes)` | the catalog after the changes, used to check convergence |
| `data_product_asset_changes(current_assets, wanted_assets)` | the assets to add and to remove |

## Apply (`access.py`)
- `current_catalog(om)`: lists `/v1/domains` (all) and `/v1/dataProducts` (with `domains,owners,assets`), and marks which are managed.
- `apply_catalog_changes`: PUT domain; PUT data product; move by `PATCH /domains` (assets follow); hard delete of a data product; hard delete of a domain only when it holds no data product (trial T-3).
- `assign_assets` gains the data-product step: it collects each product's targeted assets, then applies `data_product_asset_changes` through `PUT /v1/dataProducts/{name}/assets/add|remove`, reading the current list from `GET /v1/dataProducts/name/{name}/assets` (trial T-1). Rows refused by the domain rule are counted as conflicts.

## Host entry point (for the scripts)
`scripts/operations/openmetadata-product-sync.py [--dry-run]`:
1. Reads the OpenMetadata URL (`127.0.0.1:${OPENMETADATA_HOST_PORT}`) and the Keycloak URL (`http://keycloak.localhost:8080`).
2. Checks reachability with a 5-second health call. If it is unreachable, it prints the notice and exits 0 (BR-D7.3).
3. Loads all product files from `data-products/`, then runs `AccessSync` with the tokens from the credential files.
4. Prints the report: changes, assets, hand-made domains used, and conflicts. In `--dry-run` it prints only the plan.

## Failure behavior
| Situation | Result |
|---|---|
| OpenMetadata not running or not installed | Notice, exit 0; the next sync converges |
| Keycloak unreachable from the host | Error, script exits non-zero; other components already applied |
| A hand-made domain with the slug | Used as is, reported |
| A hand-made data product with the product's name | Left alone, reported; assets still get the domain |
| A data product move fails halfway | The next run sees the data product in the old domain and moves it again (idempotent) |
| A managed domain to delete still holds a hand-made data product | Kept and reported; the task does not fail |
| An asset refused by the data product domain rule | Counted as a conflict and reported; the task does not fail |

## PBT-01 Properties (Partial mode: PBT-02, 03, 07, 08, 09 enforced)
| Property | Kind | Rule |
|---|---|---|
| `domain_slug` output always matches `^[a-z][a-z0-9-]{1,63}$`, has no `--`, and no leading or trailing `-` | Invariant (PBT-03) | BR-D1.3 |
| `domain_slug(product_name) == product_name` for every valid product name | Invariant (PBT-03) | FR-6 |
| `domain_slug(domain_slug(x)) == domain_slug(x)` | Idempotency (advisory PBT-04) | BR-D1 |
| `apply_catalog(current, plan_catalog(desired, current))` equals desired on the managed part, and a second plan is empty | Invariant and convergence (PBT-03) | NFR-1, BR-D8 |
| The plan never touches a hand-made domain or data product | Invariant (PBT-03) | BR-D6 |
| Every domain delete comes after every move out of it, and no `use` domain is ever deleted | Invariant (PBT-03) | BR-D5 |
| Parsing a rendered `--init` file with a generated `domain` returns the same display text | Round-trip (PBT-02) | BR-D1 |
| `data_product_asset_changes` applied to the current assets gives exactly the wanted assets | Invariant (PBT-03) | BR-D3.4 |

Generators (PBT-07):
- display names built from the allowed alphabet, including accents, `&`, `'` and runs of spaces;
- product sets that share domains;
- current catalogs mixing managed and hand-made entities.

Hypothesis is the framework (PBT-09), with shrinking and printed seeds (PBT-08), as in the existing tests.
