# Business Rules: openmetadata-ai-agents

Identifiers BR-A*, to become a new business rule in `openmetadata-catalog.md` at closure.

- **BR-A1 Source of truth.**
  - `librechat.yaml` decides which MCP servers, agents and models exist.
  - The servers themselves decide their tools, resources and prompts.
  - The product files decide the agent's data products.
  - The platform admins (`isAdmin` users, set from `role-platform-admin`) are the owners.
- **BR-A2 Never copied.**
  - No conversations, questions, SQL, results, agent runs or MCP runs.
  - No instructions (`promptPrefix`), conversation starters or header values.
  - No credentials. The MCP service has no `apiKey`, and the LLM service has no API key.
  - The MCP servers are read without a person's identity. The StarRocks server lists its tools without `X-Lakehouse-User`; it needs the header only for `oauth2_login`.
- **BR-A3 Names (Q4).**
  - The MCP service is `librechat_mcp` and the LLM service is `anthropic`.
  - Each application is named after its model spec (`lakehouse-data-agent`), with the spec's label as display name.
  - Servers use the connector's sanitized `librechat.yaml` key (`semantic-models`, `starrocks`).
  - Models use the LibreChat model name (`claude-sonnet-5-5`, `claude-haiku-5-5`).
  - Each model has one role: `answers` for the preset model, `titles` for the endpoint's title model when titles are on. A model used for both is listed once, as `answers`. In `modelConfigurations`, `answers` maps to purpose `Primary` and `titles` to `CostOptimization` (D-2).
- **BR-A4 Owners and domain (Q2, Q5).**
  - The platform admins own every entity, as several users: both services, each server, each model and each application. They are the access sync's admin set: `isAdmin` users other than `admin` and the bots. Trial F-4, decision D-1: 2.1.1 doesn't inherit service owners.
  - None of them gets a domain.
  - With no admins, the owners are left as they are and a note is reported.
- **BR-A5 People's edits (Q3).**
  - Descriptions and tags belong to people. The sync writes a description only when it is empty or still a default:
    - the connector's `MCP server: <key>` text, with or without its connection-error suffix;
    - the server's own `<name> <version>` text;
    - the sync's own earlier text.
  - The sync never touches tags.
  - Owners and links are managed. A person's change to them is put back on the next run.
- **BR-A6 Removal.**
  - These are soft-deleted:
    - a server or model spec removed from `librechat.yaml`;
    - a model no spec uses any more.
  - Links to a soft-deleted entity disappear from the application with the next PATCH.
  - Applications count as the sync's only when `sourceCode` is `infra/librechat/librechat.yaml`. `framework.name` is an enum without LibreChat (trial F-1). A hand-made application is never touched.
  - Stopping LibreChat deletes nothing (BR-A7).
- **BR-A7 Skip and failure (Q1).**
  - **Skip:** no MCP server is reachable, which means LibreChat isn't running. The task reports the skip and changes nothing.
  - **Fail, writing nothing:**
    - only some servers are reachable (the task names them);
    - `librechat.yaml` is missing or invalid;
    - a spec names an unknown server;
    - a server isn't HTTP;
    - a spec has no model.
  - **Fail after the writes:**
    - the connector workflow reports an error, or a server ends up with a connection error or no tools while advertising tools;
    - any OpenMetadata write is refused.
  - In both failure cases the task fails at the end, after the other tasks. The report holds names and reasons, never secrets.
- **BR-A8 Network.**
  - Only the `agents` task's container joins `lakehouse-local_librechat`.
  - Nothing is published on the host.
  - The MCP servers' own host checks must accept their service names. These are the names LibreChat uses, so no configuration changes (trial T-1).
- **BR-A9 Refresh.** The daily `platform-openmetadata_sync` is the only trigger. A run by hand is a DAG trigger.

## Testable properties (PBT-01 identification; Partial mode enforces PBT-02, 03, 07, 08, 09)
| Property | Kind | Function |
|---|---|---|
| The sanitized server name equals the connector's rule, and sanitizing twice changes nothing | invariant, idempotence (PBT-03) | `server_name` |
| `desired` is deterministic and order-independent: shuffling `mcpServers`, specs or products gives the same result | invariant (PBT-03) | `desired` |
| No string in the desired entity bodies contains the spec's `promptPrefix` (generated instruction text) | invariant (PBT-03) | `desired`, `application_body` |
| Applying `diff(current, desired)` to `current` and diffing again gives no operations | round trip, idempotence (PBT-02, PBT-03) | `application_patch` |
| Deletes are exactly the managed existing names minus the desired names, disjoint from the desired names | invariant (PBT-03) | `to_delete` |
| A description that is not a default is never replaced | invariant (PBT-03) | `description_patch` |
| Generators: `librechat.yaml`-shaped configs (keys, titles, URLs, specs, models, instructions), product lists, current-entity states | domain generators (PBT-07) | test module |
| Failing examples are kept and shrunk by Hypothesis; seeds are logged | PBT-08 | test settings |
| Pure functions only; the I/O (probe, connector, REST) is covered by a fake OpenMetadata | separation (PBT-09) | `agents.py` vs `agents_model.py` |

## Trial points for Code Generation step 1 (gate)
- **T-1:** whether the connector reaches both servers from the ingestion container on the LibreChat network, including the StarRocks server's FastMCP host checks.
- **T-2:** whether an `anthropic` LLM service can be created without a credential.
- **T-3:** whether `dataSources` takes data product references, the `framework` field's shape works as the marker, and `modelConfigurations` holds both models.
- **T-4:** whether the services and the application accept several owning users.
- **T-5:** the probe that tells "not running" (no answer) from "running" (any HTTP answer).
