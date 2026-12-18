# Build Instructions: `openmetadata`

Nothing in this intent is compiled or built into a platform image: the module uses pinned upstream images (OpenMetadata server and ingestion 2.1.1, OpenSearch 3.4.0, Postgres 17.11), and the runner package is mounted into the ingestion container.

## Prerequisites
- Docker with Compose V2, at least 20 GiB of memory for Docker when OpenMetadata runs beside the platform and Metabase, and about 10 GB of free disk (8 GB of images; OpenSearch blocks index writes below 1 GB free).
- Python 3.10+ with PyYAML for `scripts/lakehouse.sh` (on this machine: the `pyshim310` shim on `PATH`).
- A running platform with StarRocks and Airflow.

## Build steps
1. **Configuration**: copy `OPENMETADATA_HOST_PORT` and `OPENMETADATA_INGEST_SUBNET` from `.env.example` into `.env` only if other values are needed.
2. **Images**: `start-openmetadata` pulls them (`docker compose ... pull` happens through `up`); `./scripts/verify/list-images.py --check` lists them with their digests (the DAG's ingestion image included).
3. **Static checks**:
   ```sh
   bash -n scripts/lakehouse.sh
   python3 scripts/verify/docs-links.py
   # Compose config over all modules, with the variables lakehouse.sh sets:
   docker compose -f compose.core.yml -f compose.starrocks.yml -f compose.airflow.yml -f compose.metabase.yml -f compose.openmetadata.yml \
     --profile airflow --profile metabase --profile openmetadata config --quiet
   ```

## Verify
`docker compose ... config` exits 0; docs links report no broken links; `list-images.py` lists the four new images pinned by digest.
