// Build-time patch of LibreChat v0.8.9 (see Dockerfile). openid-client 6 refuses
// plain-HTTP issuers unless the configuration allows them, and LibreChat has no
// setting for it. The platform's issuer is http://keycloak.localhost:8080 for every
// service, so the single discovery call gets allowInsecureRequests when
// OPENID_ALLOW_HTTP_ISSUER=true. The build fails if the code no longer matches.
const fs = require('fs');

const path = '/app/api/strategies/openidStrategy.js';
const before = `      {
        [client.customFetch]: customFetch,
      },
    );`;
const after = `      {
        [client.customFetch]: customFetch,
        // lakehouse patch: the platform's Keycloak issuer is plain HTTP on loopback.
        ...(isEnabled(process.env.OPENID_ALLOW_HTTP_ISSUER)
          ? { execute: [client.allowInsecureRequests] }
          : {}),
      },
    );`;
const source = fs.readFileSync(path, 'utf8');
const count = source.split(before).length - 1;
if (count !== 1 || !source.includes('openidConfig = await client.discovery(') || !source.includes('isEnabled(')) {
  console.error(`openidStrategy.js does not match the expected v0.8.9 code (${count} matches); review the patch.`);
  process.exit(1);
}
fs.writeFileSync(path, source.replace(before, after));
console.log('Patched the OpenID discovery call for an HTTP issuer.');
