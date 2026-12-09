# Metabase OSS for the lakehouse BI module (compose.metabase.yml): the upstream v0.65.6
# image pinned by digest, the OS packages upgraded, the vendored community StarRocks
# driver (checked against SHA256SUMS), and a wrapper entrypoint that trusts the
# platform's StarRocks and LDAP CAs. The image's own entrypoint starts as root and runs
# Java as user metabase (uid 2000).
FROM metabase/metabase:v0.65.6@sha256:21a0c25c12a9d6334c9efb3d74db9973707baaf543ae6abb43bd6d42818e01af

USER root
RUN apk upgrade --no-cache
COPY plugins/starrocks.metabase-driver-v1.2.0.jar plugins/SHA256SUMS /plugins/
RUN cd /plugins && sha256sum -c SHA256SUMS && rm SHA256SUMS \
    && chmod 0644 starrocks.metabase-driver-v1.2.0.jar
COPY lakehouse-entrypoint.sh /app/lakehouse-entrypoint.sh
RUN chmod 0755 /app/lakehouse-entrypoint.sh
ENTRYPOINT ["/app/lakehouse-entrypoint.sh"]
