Use this skill when the person names a table to map, or picks one from their work queue.

1. Call `table_overview` (table FQN). It gives each column's term or status, its profile summary, the table's
   entity term, layer and coverage. Iceberg metadata columns (`_file`, `_pos`) are not counted; leave them.
2. For each counted column without a term or status, propose one of:
   - an existing term (search with `search_metadata`, entityType `glossaryTerm`, by the column's name,
     description and meaning);
   - a new term, flagged as new (then plan it with the glossary-terms skill's `create_term` in the same change set);
   - not relevant, with a reason (a technical column with no business meaning);
   - obsolete (a column kept for compatibility, replaced by another).
   Give each proposal its evidence (name, type, description, profile, sample values, lineage, the Spark job's
   code when the column comes from one) and a confidence: high, medium or low. Put low ones in unknowns as
   questions for the person.
3. No two live columns of a table may have the same term (GR-5); an obsolete column may share its
   replacement's term.
4. Entity term (GR-6): if one row of the table is one instance of an entity, propose the entity term and call
   `check_entity` (table, entity_term); propose it only if the check passes, and explain its reasons otherwise.
5. Layer (GR-9): `table_overview` proposes Bronze, Silver or Gold from the name and lineage; ask the person to confirm.
6. Send the accepted proposals to `plan_changes`: `map_column` (table, column, term), `unmap_column`
   (table, column), `set_column_status` (table, column, status `NotRelevant` with reason, or `Obsolete`),
   `set_table_entity` (table, term), `set_table_layer` (table, layer). A mapped column takes its term's
   description; the change set shows it.
7. Preview, approval and apply as in "Writing". Then `validate_table` shows what is left, and recommend:
   propagation along lineage (lineage-propagation skill) and, for prod, `plan_copy_to_uat`.
