#!/bin/sh
# Polaris audit purge service (intent 20261126-polaris-audit-capture, F7, BR-14 to BR-16).
# Every PURGE_INTERVAL_SECONDS (first run at start) deletes Polaris audit rows older than
# PURGE_RETENTION_DAYS, as polaris_audit_purge over TLS with the server certificate verified.
# The healthcheck reads the last-success file; a failed run leaves it unchanged.
set -u

interval="${PURGE_INTERVAL_SECONDS:-3600}"
retention="${PURGE_RETENTION_DAYS:-30}"
for value in "$interval" "$retention"; do
  case "$value" in
    ''|*[!0-9]*) echo "PURGE_INTERVAL_SECONDS and PURGE_RETENTION_DAYS must be positive integers" >&2; exit 2 ;;
  esac
  if [ "$value" -lt 1 ]; then
    echo "PURGE_INTERVAL_SECONDS and PURGE_RETENTION_DAYS must be positive integers" >&2
    exit 2
  fi
done
success_file=/tmp/purge-last-success
export PGPASSFILE=/run/polaris/pgpass
export PGSSLMODE=verify-full PGSSLROOTCERT=/run/certs/polaris-db-ca.crt PGCONNECT_TIMEOUT=10
# A run is bounded: no statement may take longer than 10 minutes.
export PGOPTIONS="-c statement_timeout=600000"
# PID 1 ignores SIGTERM without a handler: exit on stop instead of waiting to be killed.
trap 'echo "Polaris audit purge stopping"; exit 0' TERM INT

while :; do
  if output="$(psql --no-psqlrc --host polaris-db --username polaris_audit_purge --dbname polaris -At \
      --set retention_days="$retention" --set batch_size=10000 --set max_batches=100 \
      -f /opt/lakehouse/audit-purge.sql)"; then
    echo "$output" | grep '^purge: '
    date +%s > "$success_file"
  else
    echo "Polaris audit purge failed (psql exit $?); next attempt in ${interval}s" >&2
  fi
  sleep "$interval" &
  wait $!
done
