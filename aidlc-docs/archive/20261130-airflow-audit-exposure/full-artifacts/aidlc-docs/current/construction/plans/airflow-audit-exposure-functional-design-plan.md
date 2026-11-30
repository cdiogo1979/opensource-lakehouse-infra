# Functional Design Plan — `airflow-audit-exposure`

Live facts (2026-11-30, read-only):
- no null `updated_at` or `dttm`;
- server timezone UTC;
- 270 runs, 2245 task instances, 183 history rows, 5115 log rows;
- 11 runs have a non-empty `conf`.

## Q1 Rows exposed
A) All rows of the four tables (every product's DAGs; the product filters in silver, audit-dp FR-2)
B) Only DAGs whose id matches `<product>-main|uat-<workflow>`
X) Other

[Answer]: A (recommended; approved under the standing instruction). Platform DAGs are useful to the audit too, and filtering belongs to the product.

## Q2 Null watermark values (none today)
A) Expose them as they are (`updated_at_ms` null); the product skips and counts such rows, as for Polaris
B) Fall back to `created_at` / `start_date`
X) Other

[Answer]: A

## Steps
- [x] Business logic model
- [x] Business rules
- [x] Domain entities
