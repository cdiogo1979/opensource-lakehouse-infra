# Application Design Plan: OpenMetadata Catalog (`20261217-openmetadata`)

## Steps
- [x] Read the approved requirements, the execution plan and the canonical baseline (application design; Airflow workflows, StarRocks SQL access, product access, Metabase BI)
- [x] Answer the design questions below (question wizard)
- [x] Generate `components.md` with component definitions and high-level responsibilities
- [x] Generate `component-methods.md` with method signatures (business rules detailed later in Functional Design)
- [x] Generate `services.md` with service definitions and orchestration patterns
- [x] Generate `component-dependency.md` with dependency relationships and communication patterns
- [x] Generate the consolidated `application-design.md`
- [x] Validate design completeness and consistency (requirements FR-1 to FR-10 and NFR-1 to NFR-6 mapped; Mermaid checked; text alternatives)

## Design Questions

## Question 1: Where the ingestion configurations are built
How does each ingestion task get its OpenMetadata workflow configuration?

A) At run time, inside the ingestion container: a platform Python package (mounted read-only, like `lakehouse_dags`) builds the configuration from the product files and the secret files, then runs the workflow; nothing is written to disk and it is always current with the product files (recommended)

B) At `start-openmetadata`, on the host, into `.runtime/`; the task mounts the generated files (they go stale until the next start)

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2: The platform DAG bundle
How is the platform DAG bundle configured in Airflow?

A) Always configured (a local read-only bundle `platform`, whatever the module's state); `openmetadata_sync` is paused while the module is stopped. Airflow is recreated once on upgrade, never on module start or stop (recommended)

B) Configured only while the module is enabled; Airflow is recreated when the module is enabled or disabled

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 3: Product grouping and ownership in OpenMetadata
How are a product's assets grouped and owned?

A) One OpenMetadata domain per product, with its assets (tables, views, MVs, and the dashboards and pipelines of the product) assigned to it; the product's team owns them; policies use the domain and team to grant edits and to show data values (recommended)

B) A tag per product, with the team as owner; policies match tags

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 4: Runtime of the lineage publish and the team sync
Where do the lineage publish and the team sync run?

A) In the same pinned ingestion image, as platform Python modules mounted read-only (one image, OpenMetadata's own Python client) (recommended)

B) In a small image built here, with only the HTTP and SQL clients they need

X) Other (please describe after [Answer]: tag below)

[Answer]: A
