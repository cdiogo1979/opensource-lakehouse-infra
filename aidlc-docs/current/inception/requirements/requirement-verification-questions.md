# Requirement Verification Questions: OpenMetadata AI agents and MCP servers

Intent `20261221-openmetadata-ai-agents`. Answers are collected through the question wizard and recorded here.

Defaults taken without a question (change them in review if needed):
- Agent runs and MCP runs (`agentExecution`, `mcpExecution`) stay out: they would hold people's questions and SQL.
- An entity whose source disappears from `librechat.yaml` is soft-deleted; stopping LibreChat deletes nothing.

## Question 1: What to catalog
Which LibreChat items should appear in OpenMetadata?

A) The two MCP servers with their tools, resources and prompts, the data agent as an AI application, and its models (Sonnet for answers, Haiku for titles)

B) As A, plus the agent's instructions (`promptPrefix`) as a prompt template

C) The two MCP servers only

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2: How the MCP servers are read
How should the MCP servers' tools, resources and prompts be read?

A) Live, with OpenMetadata's MCP connector (`tools/list` and the others over streamable HTTP). For that task only, the ingestion container joins the internal LibreChat network. The task is skipped when LibreChat isn't running.

B) Pushed from the repository without contacting the servers. No network path is needed, but the tool lists are kept by hand and can drift.

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 3: Link from the agent to the data
What should the agent's data sources in OpenMetadata point at?

A) The data products whose semantic models the agent serves

B) The tables named in those semantic models

C) Nothing: no data sources

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 4: When it is refreshed
When should the catalog entries be refreshed?

A) By the daily OpenMetadata sync only (a new task, like `grants`)

B) By the daily sync, and also at the end of `start-librechat`

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 5: Domain and owner (follow-up)
The catalog has no platform domain: only the product domains `platform-observability` and `sales-supply-chain`, and the StarRocks services have no domain or owner. Where should the agent, its MCP servers and models go?

A) No domain, like the StarRocks services and `platform-*` DAGs; owned by the platform admins (`role-platform-admin` users)

B) A new `platform` domain made by the sync, owned by the platform admins

C) The domains of the data products they serve

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question: Security Extensions
Should security extension rules be enforced for this project?

A) Yes — enforce all SECURITY rules as blocking constraints (recommended for production-grade applications)

B) No — skip all SECURITY rules (suitable for PoCs, prototypes, and experimental projects)

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question: Property-Based Testing Extension
Should property-based testing (PBT) rules be enforced for this project?

A) Yes — enforce all PBT rules as blocking constraints (recommended for projects with business logic, data transformations, serialization, or stateful components)

B) Partial — enforce PBT rules only for pure functions and serialization round-trips (suitable for projects with limited algorithmic complexity)

C) No — skip all PBT rules (suitable for simple CRUD applications, UI-only projects, or thin integration layers with no significant business logic)

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question: Resiliency Extensions
Should the resiliency baseline be applied to this project?

A) Yes — apply the resiliency baseline as directional best practices and design-time guidance

B) No — skip the resiliency baseline (suitable for PoCs, prototypes, and experimental projects)

X) Other (please describe after [Answer]: tag below)

[Answer]: B
