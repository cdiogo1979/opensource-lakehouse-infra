# Unit Dependencies

| Unit | Depends on | Why | Blocks |
|---|---|---|---|
| 1 `openmetadata-glossary-setup` | OpenMetadata module (existing) | Writes the setup objects | 2 (tests against the objects), 3 |
| 2 `glossary-mcp` | 1 | Reads relation types, properties, classifications by name; change sets use them | 3 |
| 3 `glossary-steward-agent` | 1, 2; LibreChat module (existing) | The agent calls both MCP servers | Build and Test acceptance |

Sequence: 1 → 2 → 3, one commit each on `om-glossary`. Integration points: unit 2's change sets must be valid OpenMetadata MCP calls (contract tests in unit 2, live in Build and Test); unit 3's OAuth wiring serves both servers (one OAuth client with one redirect URI per server name).

External blocker for Build and Test: LibreChat's access to Anthropic (Rancher Desktop AAAA DNS), outside the intent.
