#!/bin/sh
# Polaris's database with TLS (intent 20261126-polaris-audit-capture, F5, BR-7, BR-8).
# Postgres refuses a private key that isn't owned by its user with mode 0600 (or root
# with 0640), which a bind mount from the host can't guarantee: copy the mounted
# certificate and key to a container-local directory first, then start Postgres
# through the image's own entrypoint with TLS on and the repository's pg_hba.conf.
set -eu

tls_dir=/var/run/postgresql/tls
mkdir -p "$tls_dir"
cp /run/secrets/polaris_db_server_crt "$tls_dir/server.crt"
cp /run/secrets/polaris_db_server_key "$tls_dir/server.key"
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
