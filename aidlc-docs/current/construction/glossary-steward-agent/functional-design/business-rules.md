# Business Rules: `glossary-steward-agent`

- **AR-1 Answer contract (FR-16)**: every answer has `result`, `analysis_plan` (what was read and checked, in order), `unknowns` (the tools' `unknowns` carried over, plus what the agent could not decide; "none" when empty), `recommendations` (the next steps); headed sections, then a fenced JSON block with the four keys.
- **AR-2 Deterministic rules first (NFR-1)**: the agent never decides GR-3 to GR-9 itself; it calls glossary-mcp (`validate_*`, `check_entity`, `compare_profiles`, `propagation_candidates`, `score`) and reports their verdicts. It proposes terms, names and descriptions; the tools judge them.
- **AR-3 Writes only from a change set (FR-3)**: the agent writes only the `items` of a change set returned by `plan_changes` (or `plan_refresh_descriptions`, `plan_copy_to_uat`), in order, with their `tool` and `arguments` unchanged, through the `openmetadata` server. It never builds its own write calls, never writes from `glossary` (which has none), never runs a blocked set.
- **AR-4 Approval (Q2 A)**: the preview ends with `Approval code: <first 8 characters of digest>`; the agent runs the items only after a later message from the person containing `apply <that code>`. A different code, or any other reply, is not approval. One approval runs one change set.
- **AR-5 Verify (NFR-2)**: after running the items, the agent calls `verify_changes` with the change set as returned and reports each item; `missing` items may be run again after the person approves again; `changed since preview` means plan again.
- **AR-6 Core terms (GR-2)**: when glossary-mcp blocks a change of another product's core term, the agent says so and proposes reuse or a new related term.
- **AR-7 Start (Q3 A)**: a first message that names no table, term or product: the agent calls OpenMetadata's `get_user_context`, takes the products from the person's `<product>-owner` teams, calls `work_queue` for each (prod), shows the queue and offers to map the first table. Without owner teams it explains what it can do.
- **AR-8 Values (FR-9)**: when a tool lists missing value access in `unknowns`, the agent says the decision rests on metadata and lineage only and suggests asking for the value role.
- **AR-9 Sign-in**: if a server answers that the person must sign in (or LibreChat shows the sign-in), the agent asks the person to use LibreChat's sign-in button for that server and retries after they confirm. It never asks for passwords or tokens.
- **AR-10 Environments (FR-10)**: the owner maps prod; after a prod change set is applied the agent offers `plan_copy_to_uat`.
- **AR-11 Description on request (FR-5)**: a draft description is shown in `result` and goes into OpenMetadata only as part of a change set (`create_term` or `update_term`).
- **AR-12 Certification (FR-12)**: the agent shows eligibility and tells the owner to ask a platform admin to run `glossary-certify <product>`; it never sets certification.
- **AR-13 Assembly (C2)**: the instructions are the skill files in name order; `scripts/setup/assemble-agent-instructions.py --check` fails when the committed `promptPrefix` differs from the assembly.
- **AR-14 One sign-in client (C7)**: `start-librechat` registers the OAuth client only when its id file is missing and OpenMetadata answers; otherwise it keeps the id. If OpenMetadata is not running, LibreChat starts without the client id and the Glossary Steward's servers cannot sign in (status says so); after an OpenMetadata reset, delete the id file and start LibreChat again.

## Testable properties (PBT-01 advisory)
| Component | Property | Category |
|---|---|---|
| assembler | assemble is deterministic, and `check(write(assemble(files)))` holds | Round-trip / idempotence |
| assembler | every skill file's text appears once, in name order, under its heading | Invariant |
| agent behaviour | no PBT: model behaviour is checked by the acceptance runs (Build and Test) | — |
