# Execution Plan — Spark OpenLineage Capture

| Stage | Decision | Why |
|---|---|---|
| User Stories | SKIP | Platform capability; consumers are the audit product and later the semantic model and agent |
| Trial | EXECUTE first | Part 1, offline in a throwaway runtime container with a local Iceberg catalog: column lineage (MERGE, INSERT, CTAS, DataFrame), file clashes, key isolation, secrets, overhead, RustFS lifecycle. Part 2 (Polaris dataset naming) in Build and Test |
| Application Design | EXECUTE | Image, session settings, DAG factory, JupyterHub, RustFS bucket and keys, product model |
| Units Generation | SKIP | One unit |
| Functional Design | EXECUTE | Settings, naming, key policies, retention, mounts |
| NFR and Infrastructure Design | SKIP | Security rules carried in FD; Resiliency off |
| Code Generation, Build and Test, Deploy | EXECUTE | |

Sequence:
1. Trial.
2. Application Design.
3. Functional Design.
4. Code.
5. Live Build and Test (real runs in uat).
6. The audit product's lineage subproject (paired intent).
7. Both PRs.
8. Production.
9. Close both intents.
