#!/bin/sh
# Airflow's metadata database with TLS (intent 20261130-airflow-audit-exposure, F2, AR-6, AR-7).
# Postgres refuses a private key that isn't owned by its user with mode 0600 (or root
# with 0640), which a bind mount from the host can't guarantee: copy the mounted
# certificate and key to a container-local directory first, then start Postgres
# through the image's own entrypoint with TLS on and the repository's pg_hba.conf.
# Same steps as infra/polaris/polaris-db-entrypoint.sh, kept separate so polaris-db is untouched.
set -eu

tls_dir=/var/run/postgresql/tls
mkdir -p "$tls_dir"
cp /run/secrets/airflow_db_server_crt "$tls_dir/server.crt"
cp /run/secrets/airflow_db_server_key "$tls_dir/server.key"
chown -R postgres:postgres "$tls_dir"
chmod 700 "$tls_dir"
chmod 644 "$tls_dir/server.crt"
chmod 600 "$tls_dir/server.key"

exec docker-entrypoint.sh postgres \
  -c ssl=on \
  -c ssl_cert_file="$tls_dir/server.crt" \
  -c ssl_key_file="$tls_dir/server.key" \
  -c ssl_min_protocol_version=TLSv1.2 \
  -c hba_file=/opt/lakehouse/pg_hba.conf
