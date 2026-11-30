# Requirement Verification Questions — Airflow Run Hygiene

Asked 2026-11-30 (AskUserQuestion); answers recorded.

## Q1 Heartbeat timeout
A) 1800 s (Recommended) B) 600 s C) keep 300 s
[Answer]: A

## Q2 Leftover run containers
A) Sweep at each run, labels with DAG and run id, remove the seven now (Recommended) B) cleanup command only
[Answer]: A (refined in requirements: "no longer running" is decided by age past the broker's 24-hour maximum run lifetime, since tasks can't query run states and the broker's registrations are in memory)

## Q3 Task logs
A) Volume with 30-day cleanup (Recommended) B) volume without cleanup
[Answer]: A

## Q4 Credential refusals
A) Detect and document (Recommended) B) also investigate the root cause
[Answer]: A

## Extensions
Security A (yes); Resiliency B (no, PoC); PBT C (no, small intent)
