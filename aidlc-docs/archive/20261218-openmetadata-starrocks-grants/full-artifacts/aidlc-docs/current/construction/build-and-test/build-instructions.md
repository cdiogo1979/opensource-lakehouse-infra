# Build Instructions: openmetadata-starrocks-grants

No image is built: the `grants` task runs in the pinned OpenMetadata ingestion image (2.1.1) with the runner package, `data_products.py`, the product files and `infra/starrocks` mounted read-only.

- Host Python >= 3.10 with PyYAML, pytest, Hypothesis (the repository's test environment).
- Platform prerequisites: OpenMetadata module running (`start-openmetadata`), which also creates `.runtime/credentials/starrocks-openmetadata-grants-password` (0600), the role `openmetadata_grants` and the user `srv-openmetadata-grants`.
- Run the task by hand (as the DAG does): `./scripts/lakehouse.sh openmetadata-status --sync-now` runs the whole DAG; the task alone ran in Build and Test with the same image, network (`openmetadata-ingest`) and mounts.
