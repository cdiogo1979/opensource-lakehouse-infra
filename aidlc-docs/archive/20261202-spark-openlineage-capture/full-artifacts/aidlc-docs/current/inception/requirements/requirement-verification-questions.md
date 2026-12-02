# Requirement Verification Questions — Spark OpenLineage Capture

Earlier decisions (conversation, 2026-12-02):
- **Column-level lineage:** wanted.
- **Storage:** events stored as files in a platform-owned bucket (no database, no new service, works while StarRocks is down).
- **Ownership:** option 1. The platform captures and keeps the raw events; the audit product lands them in bronze and silver like its other sources.

Asked 2026-12-02 (AskUserQuestion), answers recorded:

## Q1 Coverage
A) All sessions built by lakehouse_spark: Airflow runs and Jupyter (Recommended) B) Airflow runs only
[Answer]: A

## Q2 Raw retention in the lineage bucket
A) 30 days (Recommended) B) 7 days C) indefinitely
[Answer]: A

## Q3 Write keys
A) Per product environment, put and get on its own prefix only (Recommended) B) one platform key
[Answer]: A

## Q4 Audit subproject name (paired intent)
A) lineage (Recommended) B) openlineage
[Answer]: A

## Extensions (as for previous intents)
Security A (yes); Resiliency B (no, PoC); PBT B (partial)
