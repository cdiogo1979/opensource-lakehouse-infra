# Build and Test Summary: openmetadata-glossary-stewardship

Approved by the owner on 2026-12-22 ("approved and continue"), with the conversation-level live steps still open (below).

## Offline
| Check | Result |
|---|---|
| Host suite (`pytest tests --ignore=tests/jupyterhub`) | 1425 passed, 6 skipped |
| glossary-mcp in its image (`scripts/verify/glossary-mcp-tests.sh`) | 83 passed, 1 skipped |
| `assemble-agent-instructions.py --check` | current |
| Compose config (core, starrocks, openmetadata, librechat; both profiles) | ok |
| `librechat.yaml` against LibreChat's schema | ok, 4 starters |

## Live (platform running from the main checkout; glossary-mcp, LibreChat and the glossary setup from the worktree)
| Check | Result |
|---|---|
| Glossary setup sync | applied; the deprecation step added to `GlossaryTermApprovalWorkflow` (version 1.0); a second plan empty |
| Earlier acceptance steps with the Steward (before credits ran out) | passed as recorded in `audit.md` (term creation, mapping, OpenMetadata check, uat copy) |
| Acceptance 8, tool level (`gm_live.py`: glossary-mcp as maria-owner, change-set calls through OpenMetadata's MCP server) | 19 of 19 passed; tables restored, no temporary terms left |
| Trial T-8 (move, assets, delete) | move passes through `patch_entity`; delete guarded by glossary-mcp |
| Trial T-9 (deprecation through the workflow) | pass once nodes map their inputs |

## Findings
- OpenMetadata 2.1.1 lets only its approval workflow set a term's status (403 for owners): handled by unit 1 SR-10 and unit 2 BR-33 (commits dfc9f66, 8554ebe).
- OpenMetadata's delete of a term in use drops the columns' tags silently and a restore does not bring them back: deletes go only through `delete_unused_term` (BR-31, BR-32).
- The assembler did not round-trip a skill ending in a line of spaces (Hypothesis): fixed (2708aa2).
- Environment, outside the repository: Rancher Desktop's DNS fails AAAA lookups (LibreChat to Anthropic; temporary override); the VM needed 18 GB; librechat-mongodb has a live 768 MB limit that a recreation loses (a permanent fix is pending); one apply at 15:15 was lost when MongoDB was killed; the audit product's schedules moved to twice a day (audit PRs #35, #36), its load DAGs paused during the tests and restarted by the owner.

## Open (needs LibreChat model credits)
- Integration steps 6 (batch onboarding), propagation, the reply without code, 10 to 12, and step 13 (acceptance 8 through the Steward's conversation). The tools behind step 13 passed at tool level.
