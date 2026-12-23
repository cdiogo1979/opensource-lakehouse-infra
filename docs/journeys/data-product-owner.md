# Data product owner journey

For a product's owners (group `role-<product>-owner`, for example `maria-owner` in `role-default-owner`): what you own, who gets which access, and how changes reach production. Back to the [README](../../README.md).

How access is secured: [Security](../security.md).

## Journey at a glance

```mermaid
flowchart LR
    subgraph Define["Define the product"]
        File["Product file<br/>access, MVs, apps"]
        Admin["Platform admin applies it"]
        People["Platform admin adds people<br/>to your groups"]
        File --> Admin
    end
    subgraph Govern["Govern in the catalog"]
        Catalog["OpenMetadata<br/>domain, data product, glossary"]
    end
    subgraph Change["Promote changes"]
        Branch["Developer branch"]
        PRuat["Pull request into uat<br/>Jenkins name_cd checks it"]
        UAT["uat branch<br/>Airflow name-uat runs, UAT data"]
        PRmain["Pull request uat into main"]
        Prod["main branch<br/>Airflow name-main runs, production data"]
        Branch --> PRuat --> UAT --> PRmain --> Prod
    end
    Admin --> Change
    People --> Change
    Admin --> Govern
```

Text alternative: you define the product in its file (access levels, materialized views, apps), and the platform admin applies it and adds people to your groups. Changes then move through the repository: a developer's branch, a pull request into `uat` checked by Jenkins `<product>_cd`, the `uat` branch running in Airflow's `<product>-uat` bundle against UAT data, a pull request from `uat` into `main`, and the `main` branch running in `<product>-main` against production data. When OpenMetadata runs, applying the file also places the product in the catalog as a data product in its domain, where you govern it.

## 1. What you own

Your product is one file, `data-products/<product>.yaml` ([format](../reference/data-products.md#data-product-file)). With the `manage` level in every environment you have:

| Where | Your rights |
|---|---|
| Polaris and RustFS | manage your three namespaces and buckets (prod, UAT, dev) |
| StarRocks | `ALL` on your product's databases, and manage its materialized-view databases |
| Jenkins | admin of your product's folder (jobs, runs, views, folder credentials) |
| Airflow | `User` (run, pause, and clear DAGs, read logs) |
| Keycloak | none: group membership is changed by the platform admin |
| OpenMetadata (when running) | your team `<product>-owner` owns the product's data product and assets; you own your domain's glossary and its terms |

You cannot create or drop namespaces, and you cannot drop Iceberg tables through StarRocks (use Spark or Polaris; see [Known limitations](../reference/limitations.md)). The product file itself is applied by the platform admin ([platform admin journey](platform-admin.md#3-create-change-or-remove-a-data-product)).

## 2. Decide who gets which access

The file's `access`, `materialized_views` and `apps` blocks set what each role can do; the defaults:

| Role | Data | Materialized views | JupyterHub | Airflow | Jenkins folder | Glossary (OpenMetadata) |
|---|---|---|---|---|---|---|
| owner | manage all environments | manage | — | User | admin | create, change and remove terms in the domain's glossary; map the product's columns; approve the Glossary Steward's changes |
| developer | read prod and UAT; read and write dev | author in dev; read prod and UAT | yes | User | read and build | map terms, descriptions and tags on the product's assets; no term changes |
| analyst | read prod | read prod | yes | User | read | read |
| writer (service user for runs) | read and write all | author in all | — | Viewer | — | — |

The glossary column is not set by the file: it follows the role (OpenMetadata roles `lakehouse-glossary-owner` for owners and `<product>-editor` for developers). Certifying tables is the platform admin's (`glossary-certify`).

- **Changing a level**: edit the file and ask the platform admin to apply it; removed grants are revoked. [Access levels](../reference/data-products.md#access-levels) explains what read, write and manage mean in each system.
- **People**: the platform admin adds people to your groups in Keycloak. Polaris and StarRocks follow within five minutes; JupyterHub, Airflow and Jenkins at the next sign-in.
- **Checking**: `python3 scripts/verify/role-matrix.py --product <product>` (run by the platform admin) tests every role, including that none reaches another product.

## 3. Your repository and how changes reach production

With a `repo` block, your product has a Git repository (read anonymously, so it must be public) that holds its workflows, notebooks and configs:

1. Developers work on a branch and open a **pull request into `uat`**. Jenkins `<product>_cd` validates and tests the branch.
2. Merging into the **UAT branch** makes Airflow show `<product>-uat-<workflow>` within about five minutes; run it there.
3. A **pull request from `uat` into `main`** (the prod branch), once merged, gives `<product>-main-<workflow>`.

Airflow runs always write as your product's writer (`srv-<product>-writer`) in the environment of their bundle (`-main` is prod, `-uat` is UAT). Jenkins and Airflow details: [Jenkins](../reference/jenkins.md), [Airflow](../reference/airflow.md). The repository's own structure: the [developer journey](data-product-developer.md).

## 4. Govern your product in the catalog

When the platform runs the [OpenMetadata catalog](../reference/openmetadata.md) (sign in at `http://localhost:8585` with your Keycloak account), your product appears there as a **data product** inside its **domain**.

- **Choose the domain**: the file's optional `domain` field (for example `domain: Sales & Supply Chain`; without it, the product's name). Products that share a domain must write it the same way; changing it moves the data product and its assets ([the `domain` field](../reference/data-products.md#data-product-file)). The platform admin applies the change; the catalog follows at once, and the daily sync keeps it in step.
- **What the data product holds**: your product's prod and UAT schemas, tables, views and materialized views, Metabase dashboards and charts, and Airflow pipelines. Assets get the tags `LakehouseProduct.<product>` and `LakehouseEnvironment.<env>`; databases are shared catalogs and belong to no product.
- **Describe and classify**: as an owner (and developers, through the editor role) you edit descriptions, tags, owners and glossary terms on your product's assets.
- **Check the actual access**: each schema, table and MV page has an **Access grants** property, read daily from StarRocks: which roles and users hold which privileges, with the Keycloak group or team behind each role. Rows marked `product` come from your file; `manual` rows were granted some other way (by hand, or to a role the platform doesn't manage). Ask the platform admin about a `manual` row you don't expect ([Access grants](../reference/openmetadata.md#access-grants)).
- **Who sees what**: everyone signed in reads all metadata (names, descriptions, owners, lineage, glossaries). Sample rows and data profiles follow your file's access levels: a role sees them only for the environments and kinds (tables, materialized views) where its `access` or `materialized_views` level is not `none`.
- **Kept by the platform**: the domain, the data product, its asset list and the access groups (`<product>-owner`, `-developer`, `-analyst`) come from the product files and Keycloak; changes made to them by hand in the UI are overwritten or reported by the next sync. Change the file instead. Details: [Domains and data products](../reference/openmetadata.md#domains-and-data-products), [How access works](../reference/openmetadata.md#how-access-works).

### Steward your glossary

- **One glossary per domain, shared**: it is named like the domain and owned by the owners of every product in it, so a term you change may also be on other owners' columns. A new glossary is created by the platform admin.
- **Who does what**:
  - **You (owner)**: create, change and remove terms, map your product's columns, and approve each change.
  - **Your developers**: map terms on your product's assets and edit their descriptions and tags, but not change terms.
  - **Analysts**: read only.
  - **The platform admin**: certifies tables (`glossary-certify`); owners may not.
  - Anyone may use the Glossary Steward, but it can only do what that person's roles allow. Its proposals use data profiles and sample rows only when the person's access levels let them see these.
- **Work with the Glossary Steward**: in LibreChat (<http://127.0.0.1:3080>), pick **Glossary Steward** and say hello.
  - It shows your work queue and onboards each table first: its layer, its lifecycle (`Active`, `EOL` or `Obsolete`) and a short description in your words. The work focuses on `Active` tables.
  - It confirms which glossary you work in, proposes a term (or `NotRelevant`, `Obsolete`) for every column with its evidence, and carries terms along lineage.
  - It writes to OpenMetadata as you, only after you reply `apply <code>` to its preview.
- **Changing terms**: to improve, move, replace, combine, split or remove a term, ask the Steward. It shows the term's impact on the mapped columns first, moves your own columns in the same change, and lists the other owners to contact, with a message to send them; their columns are never changed. Replaced terms are set to Deprecated by OpenMetadata a few seconds later.
- **Remove terms only through the Steward**, not on OpenMetadata's glossary page: OpenMetadata deletes a term in use without warning and drops it from every column, and restoring the term doesn't bring the tags back. The Steward deletes a term only when nothing depends on it.
- **Core terms**: a term marked core of a product is changed only for that product's owner. OpenMetadata doesn't enforce this: it is a label the Steward respects, so check before you edit another product's core term by hand.
- **Certification**: when your tables reach 90% coverage, ask the platform admin to run `glossary-certify`.

Details: [Glossary Steward](../reference/glossary-steward.md).

## 5. Keep an eye on

- **Materialized views keep their author**: if the author leaves every product group, a view may stop refreshing, and you must re-create it.
- **Checkpoint keys** are shared per product environment, not per person ([Streaming checkpoints](../reference/streaming-checkpoints.md)).
- **Platform-wide Airflow rights**: Airflow roles apply to all of Airflow, not just your product.
- **Semantic models and the data agent**: when the platform runs the [LibreChat data agent](../reference/librechat-agent.md), it answers from your repository's `semantic_models/` on the uat and prod branches, with each person's own access. Keep the models accurate: they decide which tables and joins the agent uses ([Semantic models](../reference/data-products.md#semantic-models)). When the platform runs [Metabase](../reference/metabase.md), the same models become your product's metrics and field descriptions there, and your product's groups get its connections and collection; `./scripts/lakehouse.sh metabase-status` lists what was skipped and why.
