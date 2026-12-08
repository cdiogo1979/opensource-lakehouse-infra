# LibreChat for the lakehouse data agent: the upstream v0.8.9 image (pinned by
# digest) with one build-time patch, patch-openid-http.cjs, so it accepts the
# platform's plain-HTTP Keycloak issuer when OPENID_ALLOW_HTTP_ISSUER=true.
FROM ghcr.io/librechat-ai/librechat:v0.8.9@sha256:4a3967a47031c1fdba8302a6a341be7671101e40b617f7934ba25aac69fcea2b

USER root
RUN apk upgrade --no-cache
COPY patch-openid-http.cjs /tmp/patch-openid-http.cjs
RUN node /tmp/patch-openid-http.cjs && node --check /app/api/strategies/openidStrategy.js \
    && rm /tmp/patch-openid-http.cjs
USER node
# Run the server directly: upstream's "npm run backend" keeps npm and cross-env
# alive beside it (about 180 MiB of the 640 MiB limit) only to set NODE_ENV.
ENV NODE_ENV=production
CMD ["node", "api/server/index.js"]
