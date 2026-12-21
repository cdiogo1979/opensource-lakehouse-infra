# Domain Entities: `glossary-steward-agent`

| Entity | What it is | Where |
|---|---|---|
| **Skill file** | Markdown: purpose, when it applies, steps, tool calls, rules (GR-*), what goes in each answer part | `infra/librechat/skills/glossary-steward/{00-contract,glossary-terms,column-mapping,lineage-propagation,glossary-health}.md` |
| **Contract** | `00-contract.md`: role, sign-in, the approval rule, the answer contract (FR-16), the tool map (which server holds which tool), the start behaviour | same folder, first |
| **Assembled instructions** | the files in name order, each under a `## Skill: <name>` heading, with a generated-file header; deterministic | the `promptPrefix` of the model spec |
| **Model spec** | `name: glossary-steward`, label "Glossary Steward", endpoint `anthropic`, model `claude-sonnet-5-5` (Q1 A), `mcpServers: [openmetadata, glossary]`, conversation starters, not default | `infra/librechat/librechat.yaml` |
| **MCP server entries** | `openmetadata` (title "OpenMetadata as you", `http://openmetadata:8585/mcp`) and `glossary` (title "Glossary rules", `http://glossary-mcp:8000/mcp`); both `requiresOAuth` with OpenMetadata's OAuth endpoints (browser `http://localhost:8585/mcp/authorize`, server `http://openmetadata:8585/mcp/token`), the shared client id, scopes `openid profile email offline_access`, each its own redirect URI | `infra/librechat/librechat.yaml` |
| **OAuth client record** | one public client (`token_endpoint_auth_method: none`) registered at OpenMetadata's `/mcp/register` with both redirect URIs; its id in `.runtime/credentials/openmetadata-librechat-oauth-client-id` (not a secret: public client) and in `librechat.env` as `OPENMETADATA_MCP_CLIENT_ID` | registered by `start-librechat` |
| **Answer** | four parts in order: `result`, `analysis_plan`, `unknowns`, `recommendations`; headed sections, then one JSON block with the same four keys; "none" when empty | each agent reply |
| **Change set preview** | items as a table (target, before → after), blocking findings, and `Approval code: <first 8 of digest>` | in `result` |
