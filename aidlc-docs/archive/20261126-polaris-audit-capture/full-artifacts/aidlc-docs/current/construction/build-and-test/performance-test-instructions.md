# Performance Test Instructions — Polaris Audit Capture

No load test (PoC). Measured volume: about 3,100 events an hour with existence checks, about half without them (FD Q1:B); purge batches of 10,000 rows, at most 100 per table per run, hourly. Watch `pg_total_relation_size('polaris_schema.events')`; at the measured rate it stays near 0.5 GB for 30 days.
