# Domain Entities: openmetadata-ai-agents

## Inputs (read only)
| Input | What is read | Never read |
|---|---|---|
| `infra/librechat/librechat.yaml` | `mcpServers.<key>`: `title`, `type`, `url`<br>`modelSpecs.list[]`: `name`, `label`, `description`, `mcpServers`, `preset.endpoint`, `preset.model`<br>`endpoints.<endpoint>.titleConvo` and `titleModel` | `preset.promptPrefix` (instructions), `conversation_starters`, `headers` values, `interface`, anything in `librechat.env` |
| Product files (`data_products.py`) | product names with a `repo`, meaning their semantic models are served | |
| OpenMetadata users | users with `isAdmin`, which the access sync sets from `role-platform-admin`. Bots and protected users are left out. | |
| MCP servers (live, through the connector) | `initialize` server info, `tools/list`, `resources/list`, `prompts/list` | tool calls, sessions, people's headers |

## Model (pure, `agents_model.py`)
- **`McpServerSpec(key, name, title, transport, url)`**: one per `mcpServers` key.
  - `name` is the connector's sanitized key: `[^A-Za-z0-9_-]` becomes `_`, runs of `_` collapse, edges are trimmed, and the result is cut to 256 characters.
  - `transport` is `StreamableHTTP` for `streamable-http` and `SSE` for `sse`. Any other type, such as `stdio`, is refused by name and reported.
- **`ModelSpec(name, provider, role)`**:
  - one per distinct `preset.model` with role `answers`;
  - plus the endpoint's `titleModel` with role `titles` when `titleConvo` is true;
  - `provider` is the endpoint, `anthropic` today;
  - a model used for both roles is listed once, with role `answers`.
- **`AgentSpec(name, display_name, description, endpoint, primary_model, title_model, servers, data_products)`**:
  - one per model spec;
  - `servers` are the spec's `mcpServers`, which must be keys of `mcpServers`;
  - `data_products` are the products with a `repo`, sorted.
- **`Desired(servers, models, agents, owners)`**: the whole wanted state. It is computed from the inputs only.

## Catalog entities (OpenMetadata 2.1.1)
| Entity | Name / FQN | Written by | Managed fields | Left to people |
|---|---|---|---|---|
| MCP service | `librechat_mcp` | sync: PUT with connection type `Mcp`, discovery `DirectConnection`, the servers' names, transports and URLs, `fetchTools`, `fetchResources` and `fetchPrompts` true, no `apiKey` | connection, owners = platform admins | description, tags |
| MCP server | `librechat_mcp.<name>` | connector, each run | tools, resources, prompts, server info, transport, URL (connector); owners = platform admins (sync, D-1) | description, tags |
| LLM service | `anthropic` | sync: PUT with connection type `Anthropic` and no credential (trial T-2) | owners = platform admins | description, tags |
| LLM model | `anthropic.<model>` | sync | `modelProvider` Anthropic, `providerModelId` and `baseModel` the model name; owners = platform admins (D-1) | description, tags |
| AI application | `<spec name>` (`lakehouse-data-agent`) | sync | `displayName` = label; `applicationType` `DataAnalyst`; `primaryModel` = answers model; `developmentStage` `Production`; `modelConfigurations` = answers model (`Primary`) and titles model (`CostOptimization`, D-2), by id; `mcpServers`; `dataSources` = data product references (stored by id); `framework` `{name: Custom, language: JavaScript}`; `sourceCode` `infra/librechat/librechat.yaml` (the sync's marker, F-1); owners = platform admins | description, tags |

- The sync writes a description only when the current one is empty or still a default (BR-5):
  - **servers:** `<title>. MCP server of the LibreChat data agent ...`;
  - **models:** the role;
  - **application:** the spec's description.
- Servers and models get the platform admins as their own owners. OpenMetadata 2.1.1 doesn't inherit service owners to them (trial F-4, decision D-1).
- No reverse links: the connector clears `usedByApplications` and `usedByAgents` isn't derived (F-3). The application holds the links.
- The MCP connector doesn't create its service, so the sync PUTs `librechat_mcp` first (trial T-1).
- No domain on any of them (requirements Q5).
- Never written: `agentExecution`, `mcpExecution`, `promptTemplate`, usage or metrics fields, `governanceMetadata`, the instructions, credentials.

## Report (task output)
`{"skipped": bool, "servers": n, "tools": n, "models": n, "agents": n, "changed": [names], "deleted": [names], "failed": [name: reason]}`. It contains names and counts only. It never includes a URL with credentials, a header value or instruction text.
