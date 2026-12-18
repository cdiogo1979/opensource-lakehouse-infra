# Build Instructions

## Prerequisites
- **Build tool**: none. The change is Python (host scripts and the `lakehouse_openmetadata` package, which the Airflow DAG mounts read-only into a one-off container), shell and Markdown. No image is built or changed.
- **Host Python**: 3.10 or later with PyYAML, pytest and hypothesis. On this host, use the venv shim (memory: lakehouse-python-shim): `PATH="<scratchpad>/pyshim310:$PATH"`.
- **Running platform** (live checks only): OpenMetadata 2.1.1 healthy, `.runtime/credentials/openmetadata-sync-bot-token` and `openmetadata-sync-client-secret` present. In a worktree, `.env` and `.runtime` must link to the main checkout (untracked; never commit them).

## Code analysis
- CI (`.github/workflows/vulnerability-scan.yml`) runs only the image vulnerability scan; no image changed, so it does not apply.
- No formatter or linter is configured (no `pyproject.toml`, `ruff.toml`, `.flake8`, shellcheck config). `bash -n` on `create-data-product.sh` and `remove-data-product.sh`: pass.

## Build
Nothing to build. The new code takes effect:
- on the host, at once: `scripts/operations/openmetadata-product-sync.py` and the product scripts run from the checkout;
- in the daily DAG `platform-openmetadata_sync`, once the main checkout has the merged code (the DAG binds `infra/openmetadata/lakehouse_openmetadata` from the main checkout).
