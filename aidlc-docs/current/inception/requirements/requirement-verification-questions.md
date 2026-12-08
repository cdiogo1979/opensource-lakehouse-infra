# Requirement Verification Questions: LibreChat Semantic Agent (`20261208-librechat-semantic-agent`)

Intent: bring LibreChat to the platform as a module that can be started and stopped on its own, with a first agent that uses the data products' semantic model files to query data in StarRocks.

Already settled in the conversation (2026-12-07/08), recorded here as assumptions rather than questions:
- LibreChat runs in its own Compose module (`compose.librechat.yml`), started and stopped with `scripts/lakehouse.sh` commands like `start-airflow`/`stop-airflow`, and is off by default.
- Minimal LibreChat: the app and MongoDB (cache capped); no Meilisearch and no RAG API in this intent; memory limits on every container.
- Users sign in through Keycloak (OIDC); models run through a hosted API, never locally.
- Users use LibreChat's own screen, trimmed to the platform's agents; a custom page and the Agents API (beta) are out of scope.

## Question 1: Model provider
Which provider should LibreChat use for the agent's model?

A) Anthropic API directly, with an API key stored as a platform secret file

B) AWS Bedrock (as in your earlier LibreChat experiment), with AWS credentials stored as a platform secret

C) Both, with Anthropic as the default

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2: Identity used for StarRocks queries
As which StarRocks identity should the agent run its SQL?

A) A read-only service user per data product, granted only what the product's analyst role may read (for audit: the masked prod views only); who may use the agent is controlled by a Keycloak group

B) The signed-in user's own identity: LibreChat passes the user's Keycloak token to the query tool and StarRocks authenticates it (needs a spike on StarRocks 4.1 JWT login; queries then follow each user's own grants and appear under their name in the StarRocks audit)

C) One platform-wide read-only service user for all products

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 3: Data products and models in scope
Which semantic models should the first agent use?

A) Only tpch (opensource-lakehouse-sample-dp), as a first step

B) tpch plus the audit models (opensource-lakehouse-audit-dp: airflow, polaris, starrocks, lineage)

C) Every semantic model found in every registered data product, so new products are picked up without changes

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 4: Environment queried
Which environment's data should the agent query?

A) uat only (the tpch examples are checked against uat)

B) prod only

C) Both, with uat as the default and the user able to ask for prod

X) Other (please describe after [Answer]: tag below)

[Answer]: C

## Question 5: Who can use LibreChat
Who may sign in to LibreChat and use the agent?

A) Members of a new Keycloak group for chat users (for example `role-platform-chat-user`), managed like the other platform groups

B) Every user who can sign in to the platform's Keycloak realm

C) Only members of the in-scope products' analyst, developer or owner groups

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question 6: How the agent reaches the data
How should the agent read the semantic models and run SQL?

A) A small platform MCP server (Python) with read-only tools: list models, describe a model (datasets, fields, relationships, metrics, ai_context examples), and run a query (SELECT only, row and time limits)

B) StarRocks' published MCP server for SQL, with the semantic model files given to the agent as instructions

C) No tools: the semantic model goes into the agent's instructions and the user runs the SQL themselves

X) Other (please describe after [Answer]: tag below)

[Answer]: X can you use the starrocks mcp server to run the queries and a pplaform one to digest teh models and gerenate the sql

## Question 7: Where the agent gets the semantic model files
How should the semantic model files reach the agent?

A) Read from each product's git repository on the environment's branch (`uat_branch`/`prod_branch` in `data-products/*.yaml`), refreshed periodically, with `lakehouse.default_lh` rewritten to the environment's catalog and namespace

B) Copied into the infra repository by hand

C) Pushed by a deployment job in each product's pipeline (Jenkins or Airflow), like the materialized views

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question: Security Extensions
Should security extension rules be enforced for this project?

A) Yes — enforce all SECURITY rules as blocking constraints (recommended for production-grade applications)

B) No — skip all SECURITY rules (suitable for PoCs, prototypes, and experimental projects)

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question: Resiliency Extensions
Should the resiliency baseline be applied to this project?

**What this extension is.** Enabling it applies a set of **directional, design-time best practices** for building resilient systems, derived from the **AWS Well-Architected Framework (Reliability Pillar)** and resilience-review guidance. It steers requirements, design, and code toward fault tolerance, high availability, observability, and recoverability — covering 15 practice areas across business goals, change management, observability, high availability, disaster recovery, and continuous improvement.

**What this extension is NOT.** Enabling it does **not** make your workload production-ready, nor does it certify or guarantee any availability, RTO, or RPO target. It is a **starting point** that scaffolds good resiliency decisions early — it is not a substitute for a formal **AWS Well-Architected Review** of the built system.

Treat the output as a well-grounded **first draft of your resiliency posture** to build on and validate — not a finished, production-certified result.

A) Yes — apply the resiliency baseline as directional best practices and design-time guidance (recommended for business-critical workloads, as an informed starting point that you can validate and harden before go-live)

B) No — skip the resiliency baseline (suitable for PoCs, prototypes, and experimental projects where rapid iteration matters more than reliability)

X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question: Property-Based Testing Extension
Should property-based testing (PBT) rules be enforced for this project?

A) Yes — enforce all PBT rules as blocking constraints (recommended for projects with business logic, data transformations, serialization, or stateful components)

B) Partial — enforce PBT rules only for pure functions and serialization round-trips (suitable for projects with limited algorithmic complexity)

C) No — skip all PBT rules (suitable for simple CRUD applications, UI-only projects, or thin integration layers with no significant business logic)

X) Other (please describe after [Answer]: tag below)

[Answer]: B
