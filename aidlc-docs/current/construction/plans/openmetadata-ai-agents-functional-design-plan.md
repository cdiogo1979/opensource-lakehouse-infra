# Functional Design Plan: openmetadata-ai-agents

Canonical baseline: `knowledge/opensource-lakehouse-infra/functional-design/openmetadata-catalog.md`, updated at closure, and `librechat-data-agent.md`. Answers are collected through the question wizard and recorded here.

## Plan
- [x] Domain entities: services, servers, models and the application, with their names, FQNs and fields; what is never written
- [x] Business logic: the `agents` task flow (reachability, connector run, puts, links, soft-deletes, report)
- [x] Business rules: mapping from `librechat.yaml` and the product files, owners, descriptions and people's edits, partial availability, skip and failure
- [x] Testable properties (PBT-01 identification; Partial mode)

## Facts from the connector (2.1.1, read 2026-12-21)
- Each server is named after its key in `librechat.yaml`, sanitized, with displayName the key. The description is "MCP server: <key>", or the server's own name and version once connected.
- If the connection fails, the server is still written, with "(Connection error: ...)" in its description. A server whose call raises is an error in the workflow status.
- The connector never marks a server as deleted; the sync must soft-delete servers that left `librechat.yaml`.
- `connectionConfig.url` holds the internal URL, and no key is set.

## Question 1: One server unreachable
Both MCP servers are part of LibreChat. What should the task do when exactly one of them can't be reached?

A) Fail the task, naming the server, and leave the catalog unchanged (both down means LibreChat isn't running: skip)

B) Catalog the reachable server and leave the other as it is

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2: Where the owners go
Which entities get the platform admins as owners?

A) The two services (MCP and LLM) and the AI application; servers and models inherit their service's owners

B) Every entity: services, servers, models and the application

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 3: Descriptions and people's edits
What may admins change in the catalog without the next sync undoing it?

A) Descriptions and tags: the sync writes a description only when it is empty (or still the connector's default); links, models, owners and tools follow `librechat.yaml` and the servers

B) Nothing: the sync rewrites everything each run from `librechat.yaml` and a fixed text

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 4: Names in the catalog
Which service and entity names should be used?

A) MCP service `librechat_mcp`, LLM service `anthropic`, application `lakehouse-data-agent` (the spec name); servers and models keep their LibreChat names

B) Prefix everything with `lakehouse_` (for example `lakehouse_mcp`, `lakehouse_anthropic`)

X) Other (please describe after [Answer]: tag below)

[Answer]: A
