# Business Rules: openmetadata-data-products

## BR-D1 The `domain` field (FR-1)
1. It is optional. When absent, the display name and the slug are both the product name.
2. Format: 2 to 64 characters. Unicode letters, digits, space, `-`, `&`, `'`. Starts with a letter. A YAML non-string, such as `domain: yes`, fails with the same hint as `name`.
3. Its slug (domain-entities.md) must be 2 to 64 characters and start with a letter.
4. Across all product files, one slug has one exact display text. Otherwise `check_collisions` fails and names both files (wizard Q6).
5. It is not locked. Changing it and reapplying moves the product (BR-D5).
6. `--init` writes `domain: {name}` with a comment that several products may share a domain and that the text is shown as written.

## BR-D2 Managed domains (FR-2.2)
1. There is one domain per distinct slug: name is the slug, display name is the display text, type is `Source-aligned`. The display name is set when the domain is created: OpenMetadata 2.1.1 ignores later display name changes on domains and data products (PUT and PATCH both answer 200; Build and Test). A new spelling of an existing slug is reported as `domain <slug>: display name stays '<old>'`, not planned as an update.
2. Description: `Managed by the lakehouse platform: domain of the data products <a>, <b>.` It is regenerated when the set changes. PUT keeps an existing non-empty description in 2.1.1, so the sync patches the description of domains and data products when PUT left it unchanged (Build and Test).
3. Owners are the platform admins: the users in `role-platform-admin` who have an email (wizard Q3). The set is replaced each run.
4. If the slug already belongs to a hand-made domain, that domain is used as is. Its description, owners, display name and type are never changed or deleted (wizard Q4). The run reports it as `domain <slug>: hand-made, used as is`.
5. A managed domain is deleted when no product file uses it, but only after its data products and teams have moved out (BR-D5).

## BR-D3 Data products (FR-2.1, FR-2.6)
1. There is one managed data product per product file. Name is the product name, display name is the product name, and description is `Managed by the lakehouse platform: <product description>`.
2. Its domain is the product's domain slug.
3. Its owner is the team `<product>-owner`, the same owner rule as for assets.
4. Its assets are exactly the assets that BR-5 targets to the product. Those are the prod and uat tables, views and MVs, the Metabase dashboards and charts, and the Airflow pipelines. Assets that BR-5 no longer targets to the product are removed from it. A managed data product's asset list is the platform's to keep.
5. A managed data product that no product file describes is deleted (FR-5).

## BR-D4 Assets and teams (FR-2.3, FR-2.4)
1. BR-5's asset patch uses the product's domain slug instead of the product name. Everything else in BR-5 is unchanged: tags, owners, and unmatched assets counted.
2. Teams carry no domain (BR-D10).
3. Access is unchanged. Policies match `LakehouseProduct`, `LakehouseEnvironment` and `LakehouseAssetKind` tags, never domains.

## BR-D5 Order (moves and removals; settled by trial, trial-results.md)
Each run applies changes in this order:
1. Users, admins and teams.
2. Create or update domains.
3. Create data products in their domain. Move a data product by patching its `domains`; its assets follow on their own.
4. Asset domains (BR-5 patch). An asset that sits in another product's managed data product is first removed from it. An asset refused by OpenMetadata's "Data Product Domain Validation" rule, for example one in a hand-made data product, is counted as a conflict and reported.
5. Data product assets: add and remove until the list equals the targeted set. Adding only works once the asset is in the data product's domain, which step 4 ensures.
6. Delete the managed data products that no product describes.
7. Delete the managed domains that no product uses, but only when they hold no data product at all. Deleting a domain in 2.1.1 also deletes its data products and clears its assets' domain. No `recursive` flag is used.

## BR-D6 Safety (FR-5.2)
1. Only entities whose description starts with `Managed by the lakehouse platform` are created, changed or deleted.
2. A hand-made data product whose name equals a product name is left alone. That product's run reports `data product <name>: exists and is not managed`, and its assets still get their domain. The task does not fail, since the conflict is a person's choice. `openmetadata-status` shows it.
3. Hand-made domains: see BR-D2.4.
4. A managed domain that still holds a hand-made data product is never deleted (it would take that data product with it). It is kept and reported, and the task does not fail.

## BR-D7 Product scripts (FR-3, FR-5)
1. `create-data-product.sh`: after Airflow, the step `OpenMetadata: domain and data product` runs the access sync from the host with the product files on disk. It is the same code as the DAG task `access`, so users, teams, domains, data products and assets all converge.
2. `remove-data-product.sh`: after the product file is forgotten, the same step runs. The product is no longer described, so BR-D3.5 and BR-D2.5 delete its data product, and its domain if that is now empty.
3. If OpenMetadata is not reachable at its host port (health check timeout of 5 seconds), the step prints `OpenMetadata is not running; the next sync (or openmetadata-status --sync-now) creates <product>'s data product.` The script goes on and exits 0. This happens when the module is not installed, not running, or unhealthy.
4. If OpenMetadata is reachable but the step fails, the script reports the error without printing any secret and exits non-zero. The other components stay applied, and a rerun converges (FR-3.5).
5. `--dry-run` prints the plan: domains to create, update or delete, data products to create, move or delete, and the number of asset changes. It changes nothing.
6. Secrets: the sync bot token and the Keycloak sync client secret come from their 0600 files under `.runtime/credentials`. They are never put in arguments, the environment of other processes, or output.

## BR-D8 Daily sync (FR-4)
The DAG task `access` applies BR-D2 to BR-D6 on every run, with the same plan code as the scripts. A run with no file or membership change makes no OpenMetadata change (NFR-1).

## BR-D9 Product file changes in this intent
1. `data-products/audit.yaml` gets `domain: observability`. On the first run after the merge, the audit data product and its assets, dashboards and pipelines move to the domain `observability`, and the managed domain `audit` is deleted once it is empty (BR-D5). This is also the live check of a domain move.
2. `data-products/default.yaml` gets `domain: Sales & Supply Chain` (slug `sales-supply-chain`), because it holds the TPC-H model: customers, orders and line items, plus parts, suppliers and part-suppliers. Its data product moves the same way, and the managed domain `default` is deleted once it is empty.
3. After the merge, no product uses the default (absent) domain. The default stays for new products made with `--init`, which writes `domain: {name}`.

## BR-D10 Teams are access groups only (FR-2.4; user, 2026-12-18)
1. The concept centres on data products. Which team works on which data products is kept outside the platform.
2. The platform keeps `<product>-owner`, `<product>-developer` and `<product>-analyst` as access groups, with the same names, members, owner role and value and editor roles as today. They are `Group` teams whose only parent is `Organization`, with no `domains`. Their description is `Managed by the lakehouse platform: <role> access group of data product <product>.`
3. The platform no longer creates the Department team `<product>`. Migration, in the same run:
   - re-parent each role team to `Organization` and clear its domains (`PATCH /parents`, `remove /domains`);
   - then hard-delete each managed Department team without `recursive` (trial T-6: its former children stay).
4. Teams that people create by hand, and their links to data products or domains, are never read for planning, never changed and never deleted.
5. The owner access group `<product>-owner` stays the owner of its data product and assets, because OpenMetadata's edit rights follow owners. This is an access setting, not an organisational one.

## BR-D11 Domain glossaries (post-deployment, 2026-12-18; glossary-questions.md Q1 = A; trials G-1, G-2)
1. One managed glossary per domain the product files use: name the domain slug, display name the domain's display text (set at creation), domain the domain, description `Managed by the lakehouse platform: glossary of the domain <display>.`
2. Owners: the users in the `<product>-owner` access groups of the domain's products (users, not teams: OpenMetadata allows only one owning team). Replaced each run.
3. Owners edit the glossary and create, edit and delete its terms: policy and role `lakehouse-glossary-owner` (`Create`, `EditAll` on `glossary`, the `Create` because the UI shows "Add term" only with Create on the glossary itself; `Create`, `EditAll`, `Delete` on `glossaryTerm`, both `isOwner()`), a default role of Organization. They cannot delete the glossary. Everyone reads it (`lakehouse-read-all`).
4. A glossary with the slug that the platform did not make is reported (`glossary <slug>: exists and is not managed (left alone)`) and never changed.
5. When no product uses the domain any more, the managed glossary is deleted if it has no terms; with terms it is kept and reported (`glossary <slug>: kept, it has <n> terms`). Deleting a domain does not delete its glossary (G-1), so glossaries are handled after the domain steps.

## BR-D12 Schemas (post-deployment, 2026-12-18)
1. A StarRocks schema that is a product's namespace or MV database (`<service>.<catalog>.<namespace>`, `<service>.default_catalog.<mv database>`) gets the product's domain, data product, owner and tags like its tables (BR-5); MV databases also get `LakehouseAssetKind.MaterializedView`.
2. Databases (StarRocks catalogs `lakehouse`, `lakehouse_uat`, `default_catalog`) hold every product's schemas, so they get no domain or data product.
3. Developers edit schemas through `<product>-editor` (resource `databaseSchema` added).

## BR-D13 Table read and value roles (post-deployment, 2026-12-18; glossary-questions.md Q2 = A)
1. Everyone gets `ViewAll` on tables (role `lakehouse-table-read`), so schema pages list their tables.
2. The same policy denies `ViewSampleData` and `ViewDataProfile` on tables unless the user is a bot, or the table matches a value role's condition and the user holds that role (`hasAnyRole`). The condition is rebuilt from the product files each run.
3. One value role per grant kind: `<product>-values-<env>` (tables and MVs), `-tables`, `-mvs`. A shared name had made one policy overwrite the other: audit's prod analysts (MVs only) and developers (tables and MVs) both held the MV-only policy, so developers saw no raw-table values; with the deny rule it would have shown raw tables to analysts (caught by the live check, role removed within minutes, fixed before reapplying).
