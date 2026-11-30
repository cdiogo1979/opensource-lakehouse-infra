#!/bin/bash
# Airflow log retention (intent 20261130-airflow-run-hygiene, FR-3): every
# LOG_CLEANUP_INTERVAL_SECONDS (default one day), first at start, delete files under
# /opt/airflow/logs older than LOG_RETENTION_DAYS (default 30), then empty directories.
# Prints one line per pass with the number of files deleted.
set -u

root=/opt/airflow/logs
days="${LOG_RETENTION_DAYS:-30}"
interval="${LOG_CLEANUP_INTERVAL_SECONDS:-86400}"
case "$days$interval" in
  *[!0-9]*|'') echo "LOG_RETENTION_DAYS and LOG_CLEANUP_INTERVAL_SECONDS must be whole numbers" >&2; exit 2 ;;
esac

while true; do
  deleted="$(find "$root" -xdev -type f -mtime +"$days" -print -delete 2>/dev/null | wc -l | tr -d ' ')"
  find "$root" -xdev -mindepth 1 -type d -empty -delete 2>/dev/null
  echo "$(date -u +%Y-%m-%dT%H:%M:%SZ) airflow log cleanup: ${deleted} file(s) older than ${days} days deleted"
  sleep "$interval"
done
