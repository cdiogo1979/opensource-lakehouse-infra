#!/bin/bash
# StarRocks FE entrypoint: start from the tracked fe.conf and add the TLS keystore
# settings, whose password comes from a protected mounted file rather than the
# tracked config or the container environment. When the Keycloak client secret of
# client starrocks-oauth2 is mounted, also add the OAuth2 settings used by the
# LibreChat agent's per-person logins ('<name>'@'<agent subnet>' IDENTIFIED WITH
# authentication_oauth2). They are FE-wide and read only at start, so no user
# carries a client secret.
set -euo pipefail

conf=/opt/starrocks/fe/conf/fe.conf
password="$(head -n 1 /run/secrets/starrocks_keystore_password)"
oauth2_secret_file=/run/secrets/starrocks_oauth2_client_secret
issuer="${STARROCKS_OAUTH2_ISSUER:-http://keycloak.localhost:8080/realms/lakehouse}"
internal="${STARROCKS_OAUTH2_INTERNAL_REALM_URL:-http://keycloak:8080/realms/lakehouse}"
client_id="${STARROCKS_OAUTH2_CLIENT_ID:-starrocks-oauth2}"
{
  cat /opt/lakehouse/fe.conf
  echo "ssl_keystore_location = /run/secrets/starrocks_fe_keystore.p12"
  echo "ssl_keystore_password = ${password}"
  echo "ssl_key_password = ${password}"
  if [ -f "$oauth2_secret_file" ] && [ -s "$oauth2_secret_file" ]; then
    echo "oauth2_auth_server_url = ${issuer}/protocol/openid-connect/auth"
    echo "oauth2_token_server_url = ${internal}/protocol/openid-connect/token"
    echo "oauth2_jwks_url = ${internal}/protocol/openid-connect/certs"
    echo "oauth2_redirect_url = ${STARROCKS_OAUTH2_REDIRECT_URL:-http://127.0.0.1:8030/api/oauth2}"
    echo "oauth2_client_id = ${client_id}"
    echo "oauth2_client_secret = $(head -n 1 "$oauth2_secret_file")"
    echo "oauth2_principal_field = preferred_username"
    echo "oauth2_required_issuer = ${issuer}"
    echo "oauth2_required_audience = ${client_id}"
  fi
} > "$conf"
chmod 600 "$conf"
unset password
exec /opt/starrocks/fe/bin/start_fe.sh --host_type FQDN
