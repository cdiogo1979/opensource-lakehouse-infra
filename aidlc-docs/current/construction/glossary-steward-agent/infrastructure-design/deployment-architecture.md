# Deployment Architecture: `glossary-steward-agent`

```mermaid
flowchart LR
    Browser["Owner's browser"] -->|"127.0.0.1:3080 chat"| LC["librechat\nGlossary Steward spec"]
    Browser -->|"sign-in localhost:8585/mcp/authorize"| OM["openmetadata :8585"]
    OM -->|"redirect 127.0.0.1:3080/api/mcp/<server>/oauth/callback"| Browser
    LC -->|"openmetadata-web: /mcp/token, /mcp (writes)"| OM
    LC -->|"librechat: Bearer"| GM["glossary-mcp :8000"]
    GM -->|"openmetadata-web: /api/v1 as the person"| OM
    Start["start-librechat on host"] -->|"127.0.0.1:8585/mcp/register (once)"| OM
```

Start order: OpenMetadata first gives a registered client; otherwise LibreChat starts and the steward's sign-in waits until OpenMetadata runs and `start-librechat` is run again.
