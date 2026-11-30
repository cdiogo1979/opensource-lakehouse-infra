#!/bin/sh
# One-shot Polaris audit export bootstrap (intent 20261126-polaris-audit-capture, F6).
# Waits for Polaris's tables (created by the Polaris realm bootstrap), then applies
# audit-export.sql as the database owner. Exit 3: the tables don't exist yet.
set -eu

umask 077
export PGPASSFILE=/run/polaris/pgpass
connect="--no-psqlrc --host polaris-db --username polaris --dbname polaris"

until pg_isready -h polaris-db -U polaris -d polaris >/dev/null 2>&1; do
  sleep 2
done

tries=0
# shellcheck disable=SC2086
until [ "$(psql $connect -At -c "SELECT to_regclass('polaris_schema.events') IS NOT NULL AND to_regclass('polaris_schema.scan_metrics_report') IS NOT NULL AND to_regclass('polaris_schema.commit_metrics_report') IS NOT NULL AND to_regclass('polaris_schema.entities') IS NOT NULL")" = t ]; do
  tries=$((tries + 1))
  if [ "$tries" -ge 60 ]; then
    echo "Polaris tables are missing: bootstrap the Polaris realm first." >&2
    exit 3
  fi
  sleep 2
done

# shellcheck disable=SC2086
psql $connect --quiet -At --set realm=lakehouse -f /opt/lakehouse/audit-export.sql
