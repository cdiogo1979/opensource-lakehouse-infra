Use this skill when the person names a table to map, or picks an `improve` item from their work queue.

1. Call `table_overview` (table FQN). If its `onboarding.onboarded` is false, run the table-onboarding skill
   first and say why; come back here after it is applied. It gives each column's term or status, its profile
   summary, the table's entity term and coverage, and the table's description: use the description as context
   for the proposals. Iceberg metadata columns (`_file`, `_pos`) are not counted; leave them.
2. For each counted column without a term or status, propose one of:
   - an existing term (search with `search_metadata`, entityType `glossaryTerm`, by the column's name,
     description and meaning);
   - a new term, flagged as new (confirm the working glossary first, contract rule 7; then plan it with the
     glossary-terms skill's `create_term` in the same change set);
   - not relevant, with a reason (a technical column with no business meaning);
   - obsolete (a column kept for compatibility, replaced by another).
   Give each proposal its evidence (name, type, description, profile, sample values, lineage, the Spark job's
   code when the column comes from one) and a confidence: high, medium or low. Put low ones in unknowns as
   questions for the person.
3. No two live columns of a table may have the same term (GR-5); an obsolete column may share its
   replacement's term.
4. Entity term (GR-6): if one row of the table is one instance of an entity, propose the entity term and call
   `check_entity` (table, entity_term); propose it only if the check passes, and explain its reasons otherwise.
5. Send the accepted proposals to `plan_changes`: `map_column` (table, column, term), `unmap_column`
   (table, column), `set_column_status` (table, column, status `NotRelevant` with reason, or `Obsolete`),
   `set_table_entity` (table, term). A mapped column takes its term's description; the change set shows it.
   The layer, lifecycle and description belong to the table-onboarding skill.
6. Preview, approval and apply as in "Writing". Then `validate_table` shows what is left, and recommend:
   propagation along lineage (lineage-propagation skill) and, for prod, `plan_copy_to_uat`.
