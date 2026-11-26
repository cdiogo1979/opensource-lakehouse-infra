# Functional Design Plan — Polaris Audit Capture (U1–U3, consolidated)

Intent `20261126-polaris-audit-capture`. Inputs: requirements, Application Design (K1–K14, PD-1–PD-9), canonical `starrocks-sql-access.md`, `lakehouse-product-access.md`, `workload-python-environment.md`.

## Measured (2026-11-26, 10:13–10:36Z, live)
About 1,200 events in 23 minutes (≈ 3,100/h, ≈ 2.2 M rows and ≈ 1.1 GB per 30 days at the measured 520 bytes per row): `service-account-srv-starrocks` ≈ 68 % (mostly `BEFORE/AFTER_CHECK_EXISTS_TABLE`, plus `LOAD_TABLE` when its views refresh), `root` (reconciler) ≈ 14 %, writers the rest. `BEFORE_*` events are the only trace of a call that fails before completing. Polaris's listener configuration can restrict recorded event types (`enabledEventTypes`, categories).

## Plan
- [x] Answer the questions below
- [x] Generate `construction/polaris-audit-capture/functional-design/business-logic-model.md`, `business-rules.md`, `domain-entities.md`
- [x] PBT-01: identify the properties of the pure functions
- [x] Validate against requirements and Application Design

## Question 1
Which catalog events should Polaris record?

A) All event types (BEFORE and AFTER, including StarRocks' existence checks): ≈ 2.2 M rows / 1.1 GB per 30 days in `polaris-db`; the audit product filters in silver and gold

B) All except `CHECK_EXISTS_TABLE` (BEFORE and AFTER): about half the volume; StarRocks' table reads stay visible as `LOAD_TABLE`

C) Only AFTER events: half the volume, but failed or denied calls leave no trace

D) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 2
How often should the purge run?

A) Hourly: small batches (≈ 3,000 rows per run), steady table size

B) Daily at 03:00 UTC

C) Every 24 hours from service start

D) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 3
If the export bootstrap (views, logins) or the `polaris_audit` catalog fails during `lakehouse.sh start`, what should happen?

A) Warn and continue (as the StarRocks audit capture): the platform starts, `lakehouse.sh status` shows the failure, the audit product's bronze task fails visibly until fixed

B) Stop the start with an error

C) Other (please describe after [Answer]: tag below)

[Answer]: A
