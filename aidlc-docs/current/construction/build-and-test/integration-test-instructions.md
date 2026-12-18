# Integration Test Instructions (live, against the running platform)

Run from the repository root with the shim on `PATH`. Every write goes through the sync bot; nothing hand-made is touched.

| # | Scenario | Steps | Expected |
|---|---|---|---|
| I-1 | Migration of today's state | `openmetadata-product-sync.py --dry-run`, then without `--dry-run`, then `openmetadata-status.py` | Domains `observability` (audit) and `sales-supply-chain` (default) created, data products in them with their assets; domains `audit` and `default` and Department teams removed; access groups under Organization without a domain |
| I-2 | Idempotency | Run the sync again, then `--dry-run` | `0 ... change(s)`; `Nothing to change in OpenMetadata.` |
| I-3 | New product into a shared domain | Add a product file (`render_template("btprobe")`, `domain: observability`), sync | Data product `btprobe` in `observability`; description of `observability` lists both; a dry run afterwards is quiet |
| I-4 | Move out to an own domain | `domain: BT Probe`, sync | Domain `bt-probe` created, data product moved, `observability` description back to `audit`; quiet afterwards |
| I-5 | Respelling | `domain: Bt-Probe`, sync | No change; note `display name stays 'BT Probe'`; dry run says `Nothing to change` with the note |
| I-6 | Removal | `--dry-run --exclude btprobe`, then without `--dry-run` (as `remove-data-product.sh` does), delete the file, dry run | Data product, domain `bt-probe` and teams `btprobe-*` deleted; quiet afterwards |
| I-7 | OpenMetadata not running | `OPENMETADATA_HOST_PORT=<closed port>` with and without `--dry-run` | Notice `OpenMetadata is not running; ...`, exit 0 |

Cleanup: delete the probe file; confirm `openmetadata-status.py` lists only `observability: audit` and `Sales & Supply Chain: default`.
