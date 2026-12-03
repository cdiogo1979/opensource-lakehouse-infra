# Domain Entities — `spark-openlineage-capture`

| Entity | Fields | Lives in |
|---|---|---|
| LineageJarLock | file, version, sha256, source URL | `infra/spark-runtime/openlineage.lock` |
| LineageContext | product, environment, run id, parent (namespace, name, run id) | session environment |
| LineageSettings | the Spark `spark.openlineage.*` and listener keys | `lakehouse_spark.lineage_settings` |
| KeyKind | name, user pattern, policy builder, store and stage folders, file format | `infra/rustfs/bucket_keys.py` |
| LineageKey | product, environment, access key, secret | `.runtime/credentials/lineage-keys/` (0600), staged credentials file |
| ReaderKey | product, access key, secret | `.runtime/credentials/lineage-reader-keys/` |
| LineageEvent | one OpenLineage event (JSON) at `<prefix><epoch-ms>.json` | bucket `lakehouse-lineage` |

## PBT properties (Partial)
| Function | Property |
|---|---|
| `lineage_settings` | `{}` without a key; with one: the same keys every time, the prefix equals `lineage_prefix(...)`, `facets.disabled` always contains the three facets, no value contains a secret from the input environment |
| `lineage_prefix` | `<p>/<e>/<yyyy-mm-dd>/<uuid>/`; refuses names outside the bucket-name alphabet |
| `lineage_parent` | deterministic; differs when any of (dag, run, task, try) differs |
| key policies | write policy resources only under its own prefix; actions exactly put and get; reader policy only on `lakehouse-lineage` |
| checkpoint kind | policy document equal to today's for random bucket names |
