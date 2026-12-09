#!/bin/sh
# Trust the platform's StarRocks and LDAP CAs, then run the image's entrypoint.
# The CAs are generated per installation, so the truststore is built at every start:
# a copy of the JRE's CAs plus the two mounted CA files. Its password is the JRE's
# public default; the store holds certificates only.
set -eu

store=/tmp/lakehouse-truststore.p12
for ca in /run/certs/starrocks-ca.crt /run/certs/ldap-ca.crt; do
  [ -f "$ca" ] || { echo "Required CA file is unavailable: $(basename "$ca")" >&2; exit 1; }
done
rm -f "$store"
cp "$JAVA_HOME/lib/security/cacerts" "$store"
keytool -importcert -noprompt -keystore "$store" -storepass changeit -alias lakehouse-starrocks-ca -file /run/certs/starrocks-ca.crt >/dev/null 2>&1
keytool -importcert -noprompt -keystore "$store" -storepass changeit -alias lakehouse-ldap-ca -file /run/certs/ldap-ca.crt >/dev/null 2>&1
chmod 0644 "$store"
export JAVA_OPTS="${JAVA_OPTS:-} -Djavax.net.ssl.trustStore=$store -Djavax.net.ssl.trustStorePassword=changeit"
exec /app/run_metabase.sh "$@"
