# Requirement Clarification Questions: LibreChat Semantic Agent (`20261208-librechat-semantic-agent`)

Created 2026-12-08 after the answers to Q1-Q7 in `requirement-verification-questions.md`.

## Why these follow-ups

- **Q2 (B, each user's own identity) with Q6 (X, StarRocks' MCP server runs the queries).** StarRocks' published MCP server (`StarRocks/mcp-server-starrocks`) runs every query as one configured account by default. Its per-user mode (`STARROCKS_AUTH_MODE=oauth2`, merged 2026-11-30, not yet in a release; v0.4.0 is the latest) signs each MCP session in through a browser link, and only for StarRocks users created `IDENTIFIED WITH authentication_oauth2`. The platform's StarRocks users log in with LDAP passwords today (DBeaver, Jupyter). Per-user identity through that server therefore needs a choice of sign-in path, and a check that LibreChat keeps a separate MCP session per user (otherwise one user's login would serve another).
- **Q6 (X, "a platform one to digest the models and generate the SQL").** It is not clear whether the platform server should only hand the model to the agent, which then writes the SQL, or compile the SQL itself.
- The server also exposes `write_query`. Whatever the answers, the agent will be given only its read tools, and StarRocks grants still apply; this is recorded as a requirement, not asked.

## Question 8: Per-user sign-in path to StarRocks
How should the StarRocks MCP server act as the signed-in user?

A) Official server in its OAuth2 mode: the first query of a chat session returns a Keycloak sign-in link, the user clicks it once (the login lasts while the session is used, idle timeout 1 hour); StarRocks gets a Keycloak OAuth2 security integration in its authentication chain next to LDAP, so existing users keep their DBeaver password login. A spike first confirms the login flow and that LibreChat keeps one MCP session per user.

B) Token pass-through: LibreChat forwards the signed-in user's Keycloak token to the MCP server on every call, and StarRocks checks it through a JWT security integration; no extra sign-in, but it needs a StarRocks MCP variant that accepts the token (a fork, or a small platform patch on the official server).

C) Drop per-user identity for this first agent: the official server with a read-only service user per product (Q2 option A), and per-user identity in a later intent.

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 9: What the platform model server does
What should the platform server do with the semantic models?

A) Serve the model: list models and describe datasets, fields, relationships, metrics and the known-good example queries, rewritten to the chosen environment; the agent writes the SQL from that and runs it through the StarRocks MCP server

B) Compile SQL: the agent picks a model's metrics, dimensions and filters, and the server builds the SQL along the relationships (joins, aggregation); the agent runs it through the StarRocks MCP server; free-form SQL is not offered

C) Both: compiled SQL for questions a model's metrics cover, and agent-written SQL from the served model for everything else

X) Other (please describe after [Answer]: tag below)

[Answer]: A
