# Add the LibreChat data agent module

## Problem
People want to ask questions about the data products in plain language. The data products already ship semantic model files (tables, joins, metrics, SQL examples). Nothing used them to query StarRocks. The new part of the platform must start and stop on its own, without affecting the rest.

## Solution
A new optional module, `compose.librechat.yml` (profile `librechat`), with four services:
- **`librechat`**: LibreChat v0.8.9, pinned, with one enforced model spec, the Lakehouse Data Agent. It runs `claude-sonnet-5-5` through the Anthropic endpoint and has two MCP servers.
- **`semantic-models-mcp`**: a new platform server. It reads `semantic_models/` from each product's uat and prod branches and serves `list_models` and `describe_model`, rewritten to the StarRocks names of each environment.
- **`starrocks-mcp`**: the upstream StarRocks MCP server at 058051b, with a read-only launcher:
  - a statement guard and capped rows;
  - only read tools are kept;
  - it signs in to StarRocks as the person, through StarRocks' own OAuth2 login with Keycloak. The username comes from LibreChat's per-user header.
- **`librechat-mongodb`**: conversations.

Key decisions:
- Queries run with the person's own StarRocks roles. The reconciler adds an agent login, `'<name>'@'10.250.250.%' IDENTIFIED WITH authentication_oauth2`, for each person, with the same roles.
- There is no shared agent account.
- Everyone in the realm can sign in (Keycloak client `librechat`, PKCE).
- `scripts/lakehouse.sh start-librechat | stop-librechat | librechat-status`. The plain `start` never starts the module; `stop` stops it first.

## Main changes
- New `infra/semantic-models-mcp/`, `infra/starrocks-mcp/`, `infra/librechat/` (Dockerfile, OpenID HTTP-issuer patch, `librechat.yaml`), `compose.librechat.yml`, `scripts/setup/prepare-librechat.py`, and two in-image test scripts.
- StarRocks:
  - FE `oauth2_*` settings when the client secret exists;
  - network `starrocks-agent`;
  - agent logins in `reconcile-starrocks-users.py`.
- Keycloak: clients `starrocks-oauth2` and `librechat`; network alias `keycloak.localhost`.
- `scripts/lakehouse.sh` commands; `.env.example`; `reset-lakehouse.py` lists; the vulnerability-scan image list.
- Docs: `docs/reference/librechat-agent.md`, plus links from the README, components, StarRocks, operations and journeys pages.
- Canonical knowledge: `functional-design/librechat-data-agent.md`, plus updates to the application design and the access designs.

## Verification
- **Live run** on 2026-12-08:
  - Keycloak sign-in.
  - The agent answered a tpch question from the semantic model, with SQL run in StarRocks as `joe-developer` through an OAuth2 session.
  - The connection is per user.
  - Memory is within the limits (LibreChat 442 of 640 MiB under use).
  - The module stops and starts on its own; core keeps running and conversations are kept.
- **Build and Test fixes**: MCP domain allow-list, MCP USE permission, server run directly (idle memory from 579 to 346 MiB), schedules off.
- **Tests**:
  - host suite: 1012 passed, 6 skipped, 2 pre-existing failures outside this change (see `construction/build-and-test/build-and-test-summary.md`);
  - in-image: 49 and 63 passed.
- **Not run live**: the write-refusal prompt and a second person (both covered by tests).

## Deployment
Ordered steps are required: see `deploy_instructions.md`.

## Risks and limitations
- Questions, model text, SQL and result rows go to the Anthropic API.
- LibreChat is patched at build time to accept the plain-HTTP Keycloak issuer. The build fails if upstream changes that code.
- The OAuth2 login uses `http://127.0.0.1:8030` (FE) and `keycloak.localhost`, so it works on this machine only.
- This branch starts from `close-dag-processor-callback-stats`. Merge PR #19 first, or this PR also carries that closure commit.
