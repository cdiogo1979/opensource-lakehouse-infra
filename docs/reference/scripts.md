# Scripts

Reference: where the commands live. Back to the [README](../../README.md).

| Path | Purpose |
|---|---|
| `scripts/lakehouse.sh` | `start`, `status`, `stop`, `reset`, `reconcile-starrocks`, `rotate-checkpoint-keys`, `rotate-lineage-keys`, the Airflow commands, and `start-librechat`, `stop-librechat`, `librechat-status` ([LibreChat data agent](librechat-agent.md)), and `start-metabase`, `stop-metabase`, `metabase-status [--sync-now]` ([Metabase BI](metabase.md)), and `start-openmetadata`, `stop-openmetadata`, `openmetadata-status [--sync-now]`, `glossary-certify <product> [--env prod|uat] [--include-retired] [--dry-run]` ([OpenMetadata catalog](openmetadata.md)) |
| `scripts/bootstrap-default-product.sh` | the product bootstrap (Quick start step 2) |
| `scripts/setup/` | credentials, certificates, and preflight checks used by `start`; `lock-workload-python.sh` regenerates the workload lock; `prepare-librechat.py` writes the LibreChat secrets file (used by `start-librechat`); `register-openmetadata-mcp-client.py` registers the Glossary Steward's OpenMetadata sign-in clients, one per server, once (used by `start-librechat` and `librechat-status`); `assemble-agent-instructions.py [--check]` writes the Glossary Steward's skill files into `infra/librechat/librechat.yaml`; `prepare-metabase.py` creates the Metabase secrets and `metabase.env` (used by `start-metabase`); `prepare-openmetadata.py` creates the OpenMetadata secrets, token key pair and `openmetadata.env` (used by `start-openmetadata`) |
| `infra/workload-python/` | the shared workload Python packages (`requirements.in`, `requirements.lock`) and `workload_python.py`, their checks and installer |
| `scripts/bootstrap/` | realm users and Spark smoke steps used by the product bootstrap |
| `scripts/operations/` | `create-data-product.sh`, `remove-data-product.sh`, `create-user.sh`, `migrate-users-to-ldap.py` (once, for older stacks), `metabase-sync-status.py` (used by `metabase-status`), `openmetadata-status.py` (used by `openmetadata-status`), `glossary-certify.py` (used by `glossary-certify`), `openmetadata-product-sync.py` (the OpenMetadata step of the product scripts: domains, data products and access groups; a notice when OpenMetadata is not running), and the full reset |
| `data-products/` | one configuration file per data product |
| `infra/products/` | the product model, template, Jenkins renderer, and `product-cli.py` |
| `scripts/clients/` | `starrocks-login.sh` (username and password over TLS) |
| `scripts/verify/` | verifiers. Most are read-only. `role-matrix.py` creates temporary users and data, and `keycloak-outage.py` stops Keycloak briefly |
| `scripts/aidlc_intent.py` | the AI-DLC closing tool (see [AI-DLC](aidlc.md)) |

Documentation: `python3 scripts/verify/docs-links.py` checks every relative link and anchor in `README.md` and `docs/`.

Vulnerabilities: `python3 scripts/verify/list-images.py [--check]` lists the external images (and which aren't pinned by digest); `python3 scripts/verify/vulnerability-scan.py --dry-run --out DIR [--only NAME]` runs the Trivy scan of the [vulnerability workflow](vulnerability-alerts.md) locally without submitting.

Tests: `python3 -m pytest -q tests` (`pytest.ini` adds the Hub modules' folder to the import path). The token broker's behavioral tests run inside its image (`scripts/verify/broker-unit-tests.sh`), the DAG factory's Airflow-side tests inside the Airflow image (`scripts/verify/dag-factory-tests.sh`), the three MCP servers' tests inside their images (`scripts/verify/semantic-models-mcp-tests.sh`, `scripts/verify/starrocks-mcp-tests.sh`, `scripts/verify/glossary-mcp-tests.sh`), and the Metabase sync's tests inside its image (`scripts/verify/metabase-sync-tests.sh`).
