# Code Summary: unit 3 `glossary-steward-agent`

Plan: `../../plans/glossary-steward-agent-code-generation-plan.md`. Design: `../functional-design/`, `../infrastructure-design/`.

## Files
| File | What |
|---|---|
| `infra/librechat/skills/glossary-steward/00-contract.md` | Role, the two servers and their tools, rules (AR-2, AR-6 to AR-10, AR-12), writing (AR-3 to AR-5: change sets only, `Approval code`, `apply <code>`, verify), the answer format (AR-1), the start (AR-7) |
| `infra/librechat/skills/glossary-steward/{glossary-terms,column-mapping,lineage-propagation,glossary-health}.md` | The four skills' flows (business-logic-model.md), with the change kinds of `plan_changes` |
| `scripts/setup/assemble-agent-instructions.py` | Assembles the skills (name order, `## Skill: <name>`) into the spec's `promptPrefix` between marker comments; in-place write (same inode); `--check` (exit 1 on drift) |
| `infra/librechat/librechat.yaml` | `allowedDomains` + `glossary-mcp:8000`, `openmetadata:8585`, `localhost:8585`; `mcpServers.openmetadata` and `mcpServers.glossary` (OAuth, shared anchor, `${OPENMETADATA_MCP_CLIENT_ID}`, LibreChat's default callback); spec `glossary-steward` (not default) |
| `scripts/setup/register-openmetadata-mcp-client.py` | Registers the public client once (`/mcp/register`, both callbacks, PKCE, no secret); record `.runtime/credentials/openmetadata-librechat-oauth-client.json`; re-registers on a port change; keeps the record when OpenMetadata is down; `--status`; exit 0 always |
| `scripts/setup/prepare-librechat.py` | `OPENMETADATA_MCP_CLIENT_ID` in `librechat.env` (`not-registered` without a valid record) |
| `scripts/lakehouse.sh` | `start_librechat` registers before preparing; `librechat-status` line; ready message names the Steward |
| `compose.librechat.yml` | `librechat` joins `openmetadata-web`, depends on `glossary-mcp` healthy |
| `tests/librechat/test_glossary_steward_agent.py` | PBT: assembly deterministic and round-trips through the YAML block (PBT-02, PBT-03), every skill once in name order (PBT-07); drift test; skills name only existing tools and change kinds; contract rules; specs, servers, allow-list; registration (new, kept, port change, down, refused); prepare |
| `tests/librechat/test_librechat_module_contract.py` | Updated: librechat's networks, two specs (data agent default), allow-list, env keys |
| Docs | `docs/reference/glossary-steward.md` (FR-15) new; `librechat-agent.md`, `journeys/data-product-owner.md`, `components.md`, `scripts.md`, `limitations.md`, README |

## Tests
Host suite (`tests`, without jupyterhub): 1371 passed, 6 skipped. `assemble-agent-instructions.py --check`: current.

## Open for Build and Test
- LibreChat v0.8.9 accepts the OAuth entries: `${OPENMETADATA_MCP_CLIENT_ID}` resolved in `oauth.client_id`, the YAML anchor, explicit endpoints without discovery, public client (no secret) with PKCE.
- OpenMetadata accepts a token request from `openmetadata:8585` for a code issued through `localhost:8585` (issuer `http://localhost:8585/mcp`).
- Token refresh after 600 s; the spec menu shows both specs with `modelSelect: false`.
- A full run on tpch: queue, mapping, apply code, verify, propagation, uat copy.

## Change request 2026-12-22 (table onboarding, active focus, working glossary, sign-in per server)
- Skill files: new `01-table-onboarding.md` (assembled as `table-onboarding`, right after the contract): when it applies, layer → lifecycle → description one question at a time, recommended wording, one change set, next step, batch on request, enhance later, uat copy. `00-contract.md`: the skills' steps live in their sections; onboarding first; rule 6 active focus (`include_retired` only when asked); rule 7 working glossary (`get_user_context`, glossaries the person or their teams own or review, propose the domain's, confirm); greeting offers onboarding. `column-mapping.md`: onboarding check, description as context, layer step removed, glossary confirmed before a new term. `lineage-propagation.md`: start table onboarded, retired targets. `glossary-health.md`: `onboard` items first, eligibility, `--include-retired`. `glossary-terms.md`: step 0 working glossary.
- `librechat.yaml`: `oauth` written out per server with its own `client_id` (`${OPENMETADATA_MCP_CLIENT_ID}`, `${GLOSSARY_MCP_CLIENT_ID}`), the YAML anchor removed; starter "Onboard a table: layer, lifecycle and description"; edited in place (inode kept).
- `register-openmetadata-mcp-client.py`: one client per server, each with only its callback; record `{"clients": {...}}`, the earlier one-client record read as the `openmetadata` client; `status_lines` (one per server). `prepare-librechat.py`: `mcp_client_id(server)`, `GLOSSARY_MCP_CLIENT_ID`.
- Tests: onboarding order and file contents, active focus and working glossary texts, per-server client ids, registration per server, the migration, a property (any starting record → one client per server with its own callback; a second run registers nothing), prepare's two ids, env keys.
- Docs: `glossary-steward.md`, `openmetadata.md` (lifecycle tags, certify), `scripts.md`, `data-product-owner.md`, `limitations.md`.

## Change request 2026-12-22 (glossary management with mapping impact, GR-11)
- New skill file `infra/librechat/skills/glossary-steward/glossary-management.md` (assembled between `glossary-health` and `glossary-terms`): when it applies; the working glossary (AR-21); the impact summary from `term_impact` (AR-22); the decisions one at a time per action, improve, move, replace, combine, split, remove (AR-23); conflicts and their ways out (AR-24); apply, the delete through `delete_unused_term` and never in OpenMetadata's screens (AR-25); uat copy, other owners with a message to send, `term_impact` again later (AR-26).
- `glossary-terms.md` narrowed to creating terms, synonyms, relations and new-term descriptions; it points to glossary-management for changes to existing terms, and creates the new terms a replace or split needs first.
- `00-contract.md`: glossary-management named in the intro; the tool list with `term_impact` and `delete_unused_term` (the glossary server's only write); writing step 4 runs each item's own tool, `delete_unused_term` for a delete, "Never delete a term any other way."
- `glossary-health.md`: deprecated terms in use are fixed with glossary-management.
- `infra/librechat/librechat.yaml`: the fourth starter "Change the glossary: improve, move, combine, split or remove terms" (edited in place, same inode) and the assembled `promptPrefix`.
- Tests (`tests/librechat/test_glossary_steward_agent.py`): seven files in name order; the headings; the process texts of glossary-management; 14 glossary tools; the new change kinds and result fields; the four starters.
- Docs: `docs/reference/glossary-steward.md` (servers table, the skill row, "Changing the glossary"), `docs/journeys/data-product-owner.md`, `docs/reference/limitations.md`.
