# Application Design: glossary stewardship (consolidated)

Details: [components.md](components.md), [component-methods.md](component-methods.md), [services.md](services.md), [component-dependency.md](component-dependency.md). Decisions: `../plans/application-design-plan.md`.

## Shape

```
Owner ── LibreChat: Glossary Steward (C1, instructions from skill files C2)
            │ OAuth as the person              │ OAuth as the person
            ▼                                  ▼
   OpenMetadata MCP server (C3)        glossary-mcp (C4, read-only rules)
   reads + the only writes                 │ REST as the person
            └──────────────┬───────────────┘
                           ▼
                      OpenMetadata  ◄── setup (C6: relation types, properties, classifications)
                           ▲
                           └── glossary-certify (C5, admin, by hand)
```

Text alternative: the owner talks to the Glossary Steward in LibreChat. The agent reads and writes OpenMetadata through OpenMetadata's own MCP server and asks glossary-mcp for checks, scores and change sets; both act as the person through OpenMetadata's OAuth. glossary-mcp only reads. Certification is set by an admin command. The platform setup creates the relation types, term properties and classifications the rules use.

## Key decisions
1. **One write path, OpenMetadata's own** (Q2 B, clarification A): glossary-mcp never writes. `plan_changes` turns proposals into the exact `create_entity` and `patch_entity` calls, with the description refresh GR-4 needs and GR-5 conflicts refused; the agent runs them after approval; `verify_changes` checks the result.
2. **Stateless change sets** (Q3 A): each item carries its target's OpenMetadata version; a digest covers the set; verification reports items changed since the preview.
3. **Identity end to end** (Q1 A, T-2): both MCP servers take the person's OpenMetadata token from LibreChat's OAuth sign-in; glossary-mcp passes it on unchanged; no admin or signing key in glossary-mcp (NFR-3). Only the admin command C5 certifies (T-5).
4. **Skills as files, assembled into `librechat.yaml`** (Q4 A), with a drift test.
5. **Network** (Q5 B): LibreChat and glossary-mcp join OpenMetadata's network `openmetadata-web`; `allowedDomains` lists the browser and server OAuth URLs (T-2).
6. **Term model in OpenMetadata** (probe decision 2): relation types with inverses plus a few custom properties; column status and table layer as classifications; core marker as a property (label only, probe decision 1).

## Requirement changes from this design
- `apply_changes`, `copy_to_uat` and `refresh_descriptions` become `verify_changes`, `plan_copy_to_uat` and `plan_refresh_descriptions` (glossary-mcp never writes); `certify` moves from glossary-mcp to the admin command `glossary-certify`.
- NFR-2 (re-runnable writes) applies to the planned calls: each call is safe to run again (JSON patches that set values; `create_entity` skipped when the term exists).

## Risks carried to Construction
| Risk | Where it is handled |
|---|---|
| A token from `/mcp/token` may not be accepted on `/api/v1` (audience or token type) | Code Generation step 1 trial, with a gate; fallback goes back to the owner (Q1) |
| OpenMetadata MCP tool arguments change between versions | Contract tests on the 2.1.1 tool schemas; `verify_changes` |
| `openmetadata-web` must exist when LibreChat starts | Infrastructure Design |
| LibreChat cannot reach Anthropic (Rancher Desktop AAAA DNS) | Outside the intent; blocks live acceptance until fixed |
| OpenSearch OOM (search for term candidates) | Build and Test watches memory; documented |
| Profiles are sample-based (10%) | GR-6 and `compare_profiles` give `likely`, with the limit in `unknowns` |
