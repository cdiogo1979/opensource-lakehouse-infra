# Units of Work

Plan: `../plans/unit-of-work-plan.md` (approved 2026-12-21). Delivery: one branch `om-glossary`, one pull request after Build and Test, one commit per unit.

## Unit 1 `openmetadata-glossary-setup`
- **Components**: C6.
- **Responsibilities**: in the OpenMetadata bootstrap and each access run, idempotently: relation types with inverses (`identifies`/`identifiedBy`, `measureOf`/`hasMeasure`, `replacedBy`/`replaces`) added to `glossaryTermRelationSettings` with the built-in ones kept; custom properties on `glossaryTerm` (`termType`, `coreOf`, `defaultAggregation`, `formula`, `allowedValues`); classifications `LakehouseColumnStatus` (`NotRelevant`, `Obsolete`) and `LakehouseLayer` (`Bronze`, `Silver`, `Gold`); status output.
- **Code**: `infra/openmetadata/` (bootstrap, the access task's model and runner), `scripts/operations/openmetadata-status.py`, tests in the host suite.
- **Done when**: a second run changes nothing; the objects exist live; other relation types and custom properties are left alone.

## Unit 2 `glossary-mcp`
- **Components**: C4, C5, the `glossary-mcp` service.
- **Responsibilities**: step 1 trial with a gate (an OpenMetadata MCP OAuth token used on `/api/v1` as the person); pure modules `catalog`, `rules`, `evidence`, `scoring`, `changes`; `om_client` (REST with the caller's token); MCP tools of `component-methods.md`; OAuth protected-resource document and Host guard; the admin command `glossary-certify`; container image and Compose service (networks `librechat`, `openmetadata-web`).
- **Code**: `infra/glossary-mcp/` (package, Dockerfile, pinned requirements), `scripts/operations/glossary-certify.py`, `scripts/lakehouse.sh`, `compose.librechat.yml`, tests (unit, property-based for the pure modules, a fake OpenMetadata, contract tests on the 2.1.1 MCP tool schemas).
- **Done when**: tools answer for tpch as a test person; change sets are the exact calls OpenMetadata's MCP server accepts; `glossary-certify --dry-run` reports per table.

## Unit 3 `glossary-steward-agent`
- **Components**: C1, C2, C7.
- **Responsibilities**: skill files and the shared contract; the assembler and its drift test; the `glossary-steward` model spec; MCP entries `openmetadata` and `glossary` with OAuth; `allowedDomains`; LibreChat on `openmetadata-web`; OAuth client registered once by `start-librechat` and its id passed in; docs (reference page, owner journey, components, README index, future work, change log).
- **Code**: `infra/librechat/` (`librechat.yaml`, `skills/glossary-steward/`), `scripts/setup/assemble-agent-instructions.py`, `scripts/lakehouse.sh` / setup scripts for the client, `compose.librechat.yml`, `docs/`.
- **Done when**: an owner signs in once and the agent answers with the four parts, using both servers; the data agent is unchanged.
