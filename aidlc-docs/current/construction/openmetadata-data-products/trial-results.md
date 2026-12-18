# Trial Results: openmetadata-data-products (Step 1, 2026-12-18)

Run on the platform with OpenMetadata 2.1.1, as `lakehouse-sync-bot`.
- Trial entities `aidlc-trial-a`, `-b`, `-e`, `-g`, `aidlc-trial-dp`, `-dpc` and `-dpf` were all deleted; none is left.
- One real table was borrowed and restored to its original state: domain `default`, no data product. It is `starrocks_prod.lakehouse.default_lh.bootstrap_smoke_test`.

| Trial | Result |
|---|---|
| T-1 create | `PUT /v1/dataProducts {name, description, domains: [<domain name>], owners}` works and is idempotent. |
| T-1 assets | `PUT /v1/dataProducts/{name}/assets/add` and `/assets/remove` take a body `{assets: [{id, type}]}`. The response is a bulk result: `status`, `failedRequest[].message`, and HTTP 400 when every row fails. List assets with `GET /v1/dataProducts/name/{name}/assets` (the `assets` field is not filled). The `/name/` form of add returns 404. |
| T-1 rule | An asset can join a data product only if it is already in that data product's domain. Otherwise it fails with "Rule [Data Product Domain Validation]". |
| T-2 move | `PATCH /v1/dataProducts/{id}` with `replace /domains` moves the data product, and its assets follow to the new domain on their own. |
| T-2 asset alone | Changing the domain of an asset that is in a data product of another domain is refused with HTTP 400 and the same rule. The asset has to leave the data product first. |
| T-3 domain delete | **Deleting a domain, even without `recursive`, also deletes its data products and clears its assets' domain.** The assets themselves stay. With `hardDelete=true`, it returns 200. |
| T-3 data product delete | Hard-deleting a data product with no assets leaves no trace on the assets. |
| T-4 | A domain may have several users as owners. `displayName` with `&`, `'` and accents is kept as written. Names with hyphens are fine. |
| T-5 | A full access sync from the host (Keycloak at `keycloak.localhost:8080`, OpenMetadata at `127.0.0.1:8585`, credentials from `.runtime/credentials`) takes 0.2 s in Keycloak and 1.4 s in OpenMetadata. It made 0 changes: 152 assets unchanged, 1 unassigned. |

| T-6 teams | A `Group` team can have `Organization` as its only parent, or no parent given, which defaults to Organization. Re-parenting a child of a Department to Organization and removing its `domains` works with `PATCH`. A hard delete of the then-empty Department without `recursive` leaves the former child in place. Trial teams were deleted. |

## Design changes (BR-D5, BR-D6; business-rules.md and business-logic-model.md updated)
1. **Move**: patch the data product's domain. Its assets follow, so no per-asset step is needed for them.
2. **Asset domain** (BR-5 patch) runs after the data product moves. For an asset that sits in another product's managed data product, the asset is removed from it first. If an asset in a hand-made data product is refused by the rule, it is counted as a conflict and reported; the task does not fail.
3. **Data product assets** are added only after the asset domains are right, as the rule requires.
4. **Domain delete** happens only when the domain holds no data product at all. A domain still holding a hand-made data product is kept and reported, because deleting it would delete that data product. Any assets left in a deleted managed domain lose their domain. Those are only assets no product targets any more, such as the stale tables of a removed product.
5. No `recursive` flag is used anywhere.
6. Running the whole access sync from the scripts is cheap (under 2 s), so BR-D7.1 stays as designed.
7. Teams are access groups only (BR-D10): role teams move under Organization with no domain, and the managed Department teams are deleted after that move (T-6).

## Build and Test findings (2026-12-18, OpenMetadata 2.1.1)

| # | Finding | Effect on the design |
|---|---|---|
| B-1 | `PUT /v1/domains` and `PUT /v1/dataProducts` keep an existing non-empty description. Found when a second product joined `observability`: every run planned `update domain observability` again. | After each PUT the sync patches `/description` when it differs (`_settle_description`). BR-D2.2. |
| B-2 | Display name changes on domains and data products are ignored by PUT and by PATCH (`add` and `replace`), which answer 200. Teams accept them. | The planner compares description and owners only; a different display name is a `display` note, not an update (BR-D2.1). Dry runs list notes separately, so "Nothing to change" holds while notes remain. |

## After deployment (2026-12-18)

| # | Finding | Effect on the design |
|---|---|---|
| B-3 | A data product's page (and a domain's) requests fields such as `assets`, `experts`, `followers` that need `ViewAll`; the platform's narrowed defaults grant only `ViewBasic` and the other views, so the default owner got 403. | Role `lakehouse-read-all` on Organization: `ViewAll` on every resource without data-value operations, minus the excluded ones (BR-4.3 in the knowledge). The user asked that everyone can read all content; data values stay with the value roles. |
| B-4 | The audit product's domain is renamed `Platform Observability` (user request). | `data-products/audit.yaml`; the sync moves the data product to `platform-observability` and deletes `observability`. |

## Glossary trials (2026-12-18, OpenMetadata 2.1.1; trial entities removed afterwards)

| # | Trial | Result | Effect on the design |
|---|---|---|---|
| G-1 | Glossary `PUT` with `domains: [<domain>]` and two user owners; a term created in it; the domain deleted with `hardDelete=true` (as the sync does) | Two user owners accepted; the term inherits both owners and the domain. Deleting the domain keeps the glossary and its term, with no domain. | A glossary is never lost with its domain. The sync deletes a managed glossary only when it has no terms; one with terms is kept and reported. Ownership by users, not teams (one owning team only, BR-5), so a shared domain can have the owners of all its products. |
| G-2 | Policy: `EditAll` on `glossary` and `Create`, `EditAll`, `Delete` on `glossaryTerm`, both `isOwner()`, in a role on Organization | Owner (`maria-owner`): glossary `EditAll` allow, `Create`/`Delete` notAllow; term `Create`, `EditAll`, `Delete` allow. A developer and an analyst who are not owners: none of these, `ViewAll` allow. | Role `lakehouse-glossary-owner` on Organization. Creating a new term is authorised against the glossary's owners (terms inherit them); to be confirmed by an owner in the UI. |

## Table read trial (2026-12-18)

| # | Trial | Result | Effect on the design |
|---|---|---|---|
| R-1 | Policy with allow `ViewAll` on `table` and deny `ViewSampleData`, `ViewDataProfile` on `table` with `!isBotUser() && !(value condition && hasAnyRole(role) || ...)` built from the live value policies; role on Organization; rights of four users on five tables, then the same without the role | `ViewAll` allow for everyone; sample and profile identical to the baseline (allow stays allow, notAllow becomes deny); `hasAnyRole` sees roles inherited from teams; bots allowed. Trial entities removed. | BR-D13.1-2. |
| R-2 | The same rule built from the product files' grants and applied live | audit's prod raw table opened to the audit analyst: two grants shared the role name `audit-values-prod` (tables-and-MVs for owners and developers, MVs only for analysts). Role removed from Organization at once. | BR-D13.3: one role per grant kind; regression test on the real product files. Reapplied: the analyst is denied raw tables; developers now see them as the product file says. |

## Glossary term creation (2026-12-18)

| # | Finding | Effect on the design |
|---|---|---|
| G-3 | The owner (`maria-owner`) saw no "Add term" button: no create request reached the server. The 2.1.1 UI shows it when the user has `Create` on the glossary itself, or `Create` on `glossaryTerm` in the general permission list; it treats that list's `conditionalAllow` as no (`resourceLevelConditionalAllow: "strict"`, a constant in the UI bundle). | `Create` added to the `glossary` rule (`isOwner()`): the owner has `Create` on her glossary, not on others; non-owners have none. Confirmed in the UI by `maria-owner`: adding a term works; the UI offers no way to create a glossary (the type-level `Create` on `glossary` is notAllow, and a type-level conditionalAllow counts as no). Not tested: a direct API call creating a glossary that names the caller as owner. |
