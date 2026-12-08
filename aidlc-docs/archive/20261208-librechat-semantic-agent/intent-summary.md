# Intent Summary: LibreChat Semantic Agent

## Intent
LibreChat Semantic Agent (`20261208-librechat-semantic-agent`)

## Objective
LibreChat as an optional platform module, started and stopped on its own, with a first agent that uses the data products' semantic models to write SQL and runs it in StarRocks as the person using the chat.

## Date
2026-12-08

## Scope
Included: compose.librechat.yml (librechat, librechat-mongodb, semantic-models-mcp, starrocks-mcp); semantic-model MCP server; StarRocks MCP image with a read-only launcher and per-person OAuth2 login; FE oauth2 settings, network starrocks-agent and agent logins in the reconciler; Keycloak clients starrocks-oauth2 and librechat; lakehouse.sh start-librechat, stop-librechat, librechat-status; docs and tests. Excluded: other agents, LibreChat agent builder, file search/RAG, shared agent account, TLS for LibreChat, Metabase.

## Units / workstreams
librechat-agent

## Major requirements
- Optional module with its own start, stop and status commands; plain start never starts it.
- One enforced agent (model spec) on Anthropic claude-sonnet-5-5 with two MCP servers.
- Semantic models read from product repos (uat and prod branches), rewritten to each environment's StarRocks names.
- Queries run as the person, read only, with their own roles; every realm user may sign in.

## Architecture and design decisions
- Upstream StarRocks MCP server (058051b) in official OAuth2 mode, wrapped by a launcher that keeps read tools, guards statements and caps rows.
- Agent logins '<name>'@'10.250.250.%' IDENTIFIED WITH authentication_oauth2 with the person's roles, from the reconciler.
- Username passed by LibreChat header X-Lakehouse-User ({{LIBRECHAT_USER_USERNAME}}) giving a per-user MCP connection.
- Platform-owned semantic-models MCP server (list_models, describe_model).

## Implementation decisions
- LibreChat v0.8.9 patched at build to accept the HTTP Keycloak issuer (OPENID_ALLOW_HTTP_ISSUER).
- mcpSettings.allowedDomains lists exactly the two MCP origins.
- interface.mcpServers.use true (needed for spec tools); create/share/public off.
- Server run directly with NODE_ENV=production under init; schedules disabled, single replica.
- Secrets in .runtime/container-mounts/librechat.env (0600) from prepare-librechat.py.

## Deviations
- No MCP tool filter in LibreChat v0.8.9: the StarRocks launcher's allow-list is the tool boundary.
- Build and Test found four defects (domain allow-list, MCP USE, memory, schedules), fixed before merge.

## Verification
construction/build-and-test/build-and-test-summary.md: live 2026-12-08 sign-in, per-user StarRocks MCP connection (6 tools), OAuth2 session for the signed-in person, memory within limits (LibreChat 442/640 MiB), module stop/start keeps core and conversations; user: 'worked very well'. Tests: tests/librechat 22, in-image 49 and 63 passed; host 1012 passed, 6 skipped, 2 pre-existing failures outside the intent (Airflow workflow-name case collision on macOS; lakehouse_starrocks.py port isdigit). Not run live: write-refusal prompt, a second person (covered by tests).

## Canonical documents updated
- aidlc-docs/knowledge/opensource-lakehouse-infra/application-design.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/librechat-data-agent.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/starrocks-sql-access.md
- aidlc-docs/knowledge/opensource-lakehouse-infra/functional-design/lakehouse-product-access.md

## Superseded decisions
- interface.mcpServers.use false replaced by true (Build and Test); see archive build-and-test-summary.md.
- Upstream npm run backend command replaced by node api/server/index.js.

## Archived artifacts
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/construction/build-and-test/build-and-test-summary.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/construction/build-and-test/build-instructions.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/construction/build-and-test/integration-test-instructions.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/construction/build-and-test/unit-test-instructions.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/construction/librechat-agent/functional-design/functional-design.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/construction/plans/librechat-agent-code-generation-plan.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/deploy/deploy_instructions.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/deploy/pr_request.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/inception/application-design/application-design.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/inception/plans/execution-plan.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/inception/requirements/requirement-clarification-questions.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/inception/requirements/requirement-verification-questions.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/inception/requirements/requirements.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/aidlc-docs/current/inception/spike/spike-findings.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/compose.librechat.yml
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/infra/librechat
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/infra/semantic-models-mcp
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/infra/starrocks-mcp
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/scripts/setup/prepare-librechat.py
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/docs/reference/librechat-agent.md
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/tests/librechat
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/tests/semantic_models_mcp
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/tests/starrocks_mcp
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/tests/starrocks/test_starrocks_agent_logins.py
- aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/tests/keycloak/test_agent_clients_contract.py

## Archive
- Full artifacts and audit snapshot: `aidlc-docs/archive/20261208-librechat-semantic-agent/full-artifacts/`
