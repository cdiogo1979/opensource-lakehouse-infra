# Domain Entities: openmetadata-data-products

## Product file (`infra/products/data_products.py`)

| Field | Type | Rule |
|---|---|---|
| `domain` (optional, top level) | display name | 2 to 64 characters. Unicode letters, digits, space, `-`, `&`, `'`. Starts with a letter. When absent, it is the product `name`. |

`Product.domain` is a `ProductDomain(display: str, name: str)`:
- `display` is the text as written, or the product name when absent.
- `name = domain_slug(display)`.

`domain_slug`:
1. NFKD-normalise the text, then drop combining marks (`Finanças` becomes `financas`).
2. Lowercase it.
3. Turn every run of characters outside `[a-z0-9]` into a single `-`, then strip `-` from both ends.
4. The result must be 2 to 64 characters and start with a letter, otherwise validation fails.

Because product names are `[a-z][a-z0-9]{1,19}`, the slug of a product name is the name itself, so today's domains keep their names (FR-6).

`domain` is not in `LOCKED_FIELDS` and not in the applied state. It may change at any time.

## Desired catalog (`access_model.py`)

| Entity | Fields | From |
|---|---|---|
| `DomainSpec` | `name` (slug), `display`, `products` (sorted names), `owners` (usernames of platform admins), `description` | Product files grouped by `domain.name`; admins from `role-platform-admin` |
| `DataProductSpec` | `name` (product name), `domain` (slug), `description` (product description), `owner_team` (`<product>-owner`) | One per product file |

`AccessModel` separates two things that today share the field `domains`:
- `products`: product names. These drive teams, editor roles and value roles, as `domains` did before.
- `domains: dict[str, DomainSpec]` and `data_products: dict[str, DataProductSpec]`: the catalog.

Role teams `<product>-owner`, `-developer` and `-analyst` are access groups: Group teams under `Organization`, with no domain. There is no Department team `<product>` (BR-D10).

## Current catalog (read from OpenMetadata)

| Entity | Read as | Notes |
|---|---|---|
| Domain | `name`, `displayName`, `description`, `owners`, managed flag | A domain is managed when its description starts with `Managed by the lakehouse platform`. A hand-made domain is read too, so its name is known, but it is never changed. |
| Data product | `name`, `domains`, `description`, `owners`, `assets`, managed flag | Only managed data products are planned. A hand-made data product with a product's name is reported (BR-D6). |

## Relationships

```
Domain (slug) 1 --- * DataProduct (= product name) 1 --- * Asset (tables, views, MVs, dashboards, charts, pipelines)
Access group <product>-owner owns DataProduct <product> and its assets (no domain on teams; team-to-product links by people stay outside the platform)
Domain (managed) owners = platform admins; DataProduct owners = team <product>-owner; Asset owners as today (BR-5)
```

Text alternative:
- A domain holds one or more data products, and each data product holds that product's assets.
- Teams carry no domain. The owner access group owns the data product and its assets.
- A managed domain is owned by the platform admins.
- A data product is owned by its product's owner team.
