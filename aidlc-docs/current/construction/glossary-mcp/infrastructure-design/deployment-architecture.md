# Deployment Architecture: `glossary-mcp`

```mermaid
flowchart LR
    Browser["Owner's browser"] -->|"127.0.0.1:3080"| LC["librechat"]
    Browser -->|"OAuth sign-in localhost:8585/mcp/authorize"| OM["openmetadata :8585"]
    LC -->|"network librechat, Bearer token"| GM["glossary-mcp :8000"]
    LC -->|"network openmetadata-web: /mcp, /mcp/token"| OM
    GM -->|"network openmetadata-web: /api/v1 as the person"| OM
    Admin["Admin on host"] -->|"glossary-certify, 127.0.0.1:8585, admin token"| OM
```

| Network | Members | Internal | Created by |
|---|---|---|---|
| `lakehouse-local_librechat` | librechat, librechat-mongodb, semantic-models-mcp, starrocks-mcp, glossary-mcp | yes | LibreChat module |
| `lakehouse-local_openmetadata-web` | openmetadata, glossary-mcp, librechat | no NAT (no outbound) | whichever of the LibreChat and OpenMetadata modules starts first |

Start order: `start-librechat` builds and starts glossary-mcp with the other LibreChat services and waits for its health; OpenMetadata may start before or after. Stop: `stop-librechat` stops it.
