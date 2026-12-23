# Requirement change: glossary management with mapping impact (2026-12-22)

Raised during Build and Test (live run, after step 9). The owner's request:

> I would need to check if in one of the skills we have the glossary management. In this skill the po may decide to adjust the glossary , either by improving descriptions , moving terms between branches, remove , replace , combine and split terms . Whenevr actions happen, impact on the mapping to columns needs to be evaluated and the assistent should help the po to solve any potential issue or conflict

What exists before this change (`glossary-terms` skill, glossary-mcp `plan_changes`):

| Action | Today |
|---|---|
| Improve a description | `update_term`; the term's mapped columns get the new description in the same change set (GR-4) |
| Replace, combine (merge), split | `deprecate_term` with `replaced_by`; the plan warns "N table(s) still map columns to it"; the columns are remapped later, by hand, from `validate_product` |
| Move between branches | Not possible (`update_term` cannot change the parent); OpenMetadata 2.1.1 has a move operation |
| Remove | Not possible (deprecate only) |
| Impact before deciding | None: no read of the columns (prod, uat, other products), child terms, terms relating to it, core marker or owners concerned |
| Resolve conflicts | The skill only recommends remapping |

## Q1 Removing a term
A) Delete only when nothing depends on it (no mapped columns in any environment, no child terms, no other term relating to it); otherwise propose deprecating it with a replacement (recommended)
B) Delete and unmap its columns (they become unmapped and counted)
C) Never delete; deprecate only

[Answer]: A

## Q2 The columns after a replace, combine or split
A) The same change set moves the columns: replace and combine move every column to the remaining term; split asks the owner to assign each column to one of the new terms, with a proposal and evidence per column (recommended)
B) The glossary change first; the columns in a follow-up change set

[Answer]: A

## Q3 Columns of tables the owner does not own (other products) that use the term
A) Shown in the impact; only the owner's own tables are written; the others are reported as conflicts with their owners; the old term stays (deprecated, not deleted) until they are remapped (recommended)
B) Block the change until every other owner has remapped

[Answer]: A

## Q4 Moving a term to another branch
A) Use OpenMetadata's move (the term's name path changes, its columns keep the term), within a glossary and into another glossary the owner works in; then verify the mappings and refresh uat (recommended)
B) Within the same glossary only

[Answer]: B
