#!/bin/sh
# One-shot Airflow audit export (intent 20261130-airflow-audit-exposure, F5).
#   drop  : before airflow-init, removes schema audit_export (audit-export-drop.sql);
#   apply : after airflow-init, waits for Airflow's tables, then applies audit-export.sql.
# Connects as the database owner over airflow-internal with the pgpass file.
# Exit 2: unknown mode; exit 3: Airflow's tables don't exist yet.
set -eu

umask 077
export PGPASSFILE=/run/airflow/pgpass
connect="--no-psqlrc --host airflow-postgres --username airflow --dbname airflow"
mode="${1:-}"

case "$mode" in
  drop) sql=/opt/lakehouse/audit-export-drop.sql ;;
  apply) sql=/opt/lakehouse/audit-export.sql ;;
  *)
    echo "usage: audit-export-init.sh drop|apply" >&2
    exit 2
    ;;
esac

until pg_isready -h airflow-postgres -U airflow -d airflow >/dev/null 2>&1; do
  sleep 2
done

if [ "$mode" = apply ]; then
  tries=0
  # shellcheck disable=SC2086
  until [ "$(psql $connect -At -c "SELECT to_regclass('public.dag_run') IS NOT NULL AND to_regclass('public.task_instance') IS NOT NULL AND to_regclass('public.task_instance_history') IS NOT NULL AND to_regclass('public.log') IS NOT NULL")" = t ]; do
    tries=$((tries + 1))
    if [ "$tries" -ge 60 ]; then
      echo "Airflow tables are missing: airflow-init has not migrated yet." >&2
      exit 3
    fi
    sleep 2
  done
fi

# shellcheck disable=SC2086
psql $connect --quiet -At -f "$sql"
