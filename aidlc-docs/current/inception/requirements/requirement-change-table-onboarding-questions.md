# Requirement change: table onboarding and active focus (2026-12-22)

Raised during Build and Test (live run, step 3). The owner's request:

> the first step on any table is to support the PO on defining which layer the table bellong (bronze , silver , gold) and whether they are active ,  eol or  obsolete . The idea is always to improve the quality of active tables where eol and obsolete tables should not have focus until explicitly mentioned

Before this change, the layer (GR-9) was a sub-step of `column-mapping`; tables had no lifecycle (only columns could be `Obsolete`), and nothing kept retiring tables out of the work.

## Q1 Where is a table's lifecycle stored?
A) A mutually exclusive classification `Lifecycle` with tags `Active`, `EOL`, `Obsolete`, set up like `Layer` (recommended)
B) An enum custom property `lifecycle` on the table type

[Answer]: A

## Q2 A table whose layer or lifecycle is not set yet
A) Ask first: the first item for that table is "confirm layer and lifecycle" with a proposal; no column mapping or propagation is proposed until the owner confirms; the work queue lists such tables first (recommended)
B) Assume Active; propose layer and lifecycle but carry on with the other work

[Answer]: Other: "adk first , then recommend. it also should ask a small description of the table content and purpose. This should be stored as initial description and then later enhanced as needed , but should allow some context of the columns inside"

Read as: A, with a third onboarding item. The Steward asks the owner first (layer, lifecycle, and a short description of the table's content and purpose), then recommends. The description is stored as the table's initial description, can be enhanced later, and is used as context for the column proposals.

## Q3 Unless the owner explicitly asks, which parts leave EOL and Obsolete tables out?
A) Everything: work queue, column mapping, propagation targets, product health score and `glossary-certify`; naming such a table explicitly still works, with a note about its lifecycle (recommended)
B) Work only (queue, mapping, propagation); still counted in score and certification

[Answer]: A

## Q4 Include the token refresh fix (one OpenMetadata sign-in client per LibreChat server) in the same rework?
A) Yes (recommended)
B) No, separately

[Answer]: A

## Addition (during code generation)
> one important , thing , before starting to work on a glossary , it should confirm that the right glossary is selected (one person may have rights in different glossaries)

Recorded as FR-21 (working glossary) and unit 3 AR-21; kept in the skill files (FR-19), using OpenMetadata's MCP tools (`get_user_context`, `search_metadata` and `get_entity_details` with entityType `glossary`); no glossary-mcp change.
