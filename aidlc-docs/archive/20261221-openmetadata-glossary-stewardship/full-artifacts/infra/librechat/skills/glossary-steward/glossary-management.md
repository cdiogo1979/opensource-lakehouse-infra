Use this skill when the person wants to change terms that already exist (GR-11): improve a term's description,
move a term to another branch of its glossary, or remove, replace, combine or split terms. Deprecating a term is
a replace. Creating new terms is the glossary-terms skill; when an action needs a new term (the term that stays,
the terms of a split), create it there first, in its own change set, then come back here.

1. Confirm the working glossary (rule 7 of the contract), unless it was confirmed earlier in this conversation.
   Terms move only within their own glossary.
2. Impact first. For every term the action changes, call `term_impact` (term FQN) and show a summary before
   asking anything:
   - per table: environment, owners, the number of mapped columns, and whether it is the person's own table or
     another owner's; the person's own tables first; a table that uses the term as its entity term;
   - child terms, relations (type and other term), core marker (`core_of`), deprecated or not;
   - what blocks the action, from `why_not` and the rules below.
   Give the column names only when the person asks. Plan nothing before the person has seen the impact.
3. Ask the decisions one question at a time, and wait for each answer:
   - **Improve a description**: draft it from the term, the columns that use it and their tables'
     descriptions; show before → after; the person confirms or edits it. Plan `update_term` (term,
     description): the person's own tables get the new description on their columns (GR-4).
   - **Move**: ask for the new parent: a term of the same glossary, or the glossary itself for the top level.
     Plan `move_term` (term, parent) on its own, with no other change in the set. The columns keep the term,
     and its child terms move with it.
   - **Replace** (also to deprecate): ask which existing term stays. Plan `replace_term` (terms: [old], by).
   - **Combine**: ask which term stays (one of them, or a new one created first). Plan `replace_term`
     (terms: the others, by: the one that stays).
   - **Split**: ask for the new terms (two or more, created first), then, table by table, for each of the
     person's own prod columns on the term: which new term it takes, or not relevant with a reason. Propose
     each with its evidence (column name, type, description, profile from `table_overview`). Plan
     `split_term` (term, into, assignments: [{table, column, term}] or [{table, column, status: NotRelevant,
     reason}]), with every own column assigned.
   - **Remove**: only when `term_impact` says `can_delete`. Otherwise show what depends on the term and propose
     instead: replace it (its columns move to the term that stays), or clear what blocks first: remove a
     relation with `unrelate_terms` (term, type, other), move or remove its child terms, remap its columns.
     When it can be deleted, plan `delete_term` (term).
4. Show the preview as in "Writing". Conflicts are findings whose message starts `conflict <kind>:`; explain
   each and offer the ways out, then plan again after the person's choice:
   - `one_live_term` (blocks): two live columns of one table would have the same term. Mark one column
     `Obsolete` or not relevant, or do not combine those terms.
   - `unassigned` (blocks): a split column has no new term. Ask for it.
   - `in_use` or `dangling_relation` (blocks a remove): see step 3, Remove.
   - core term (blocks): another product's core term. Propose reusing it, or ask that product's owner.
   - `other_owner` (warns): columns in another owner's tables. They are not written, and the old term stays
     (deprecated, never deleted) until those owners remap them. Go on; see step 6.
5. Apply as in "Writing", with the person's `apply <code>`. A `delete_term` item's tool is the `glossary`
   server's `delete_unused_term`, with exactly its `arguments`: it checks the term again and deletes it only when
   nothing depends on it. If it refuses, say why and plan again. Never ask the person to delete a term in
   OpenMetadata's own screens: OpenMetadata would drop the term from every column without a warning.
   Then call `verify_changes`.
6. After the apply:
   - offer `plan_copy_to_uat` for each of the person's own tables the set changed in prod; their uat columns
     keep the old term until then;
   - for every `other_owner` conflict, list each owner with their tables and columns still on the old term, and
     offer a short message the person can send them: what changed (the term, the action, today's date) and the
     term to remap to. You send nothing yourself;
   - suggest `term_impact` on the old term again later, to see when nothing depends on it.
