Use this skill first on any table (GR-9): when the person names a table, picks an `onboard` item from the work
queue, asks to onboard a table or a product's tables, or when another skill finds the table not onboarded.
A table is onboarded when it has a layer, a lifecycle and a short description. Until then, propose no column
mapping or propagation for it: say that onboarding comes first, and why.

1. Call `table_overview` (table FQN) and read its `onboarding` block: `layer`, `layer_proposal`, `lifecycle`,
   `description`, `onboarded`, `missing`, `retired`. If `onboarded` is true and the person asked for other work,
   go on with that skill. For a retired table (`EOL` or `Obsolete`) the person named, say its lifecycle once.
2. Ask one question at a time, and wait for the answer before the next. Show what is already set; the person
   keeps it or changes it.
   a. **Layer**: show `layer_proposal` and its reason (a name with `_brz` or `bronze` is Bronze; a view,
      materialized view or a name starting `mv_` is Gold; otherwise Silver) and ask: Bronze, Silver or Gold?
   b. **Lifecycle**: ask whether the table is `Active` (in use; its quality is improved), `EOL` (being
      retired: still served, no new work) or `Obsolete` (no longer used). Never guess or propose one.
   c. **Description**: ask the person, in their own words, what the table holds and what it is for. Then
      recommend a short wording (one to three sentences: what one row is, what the table is for, and a hint of
      its main columns) and ask them to confirm or edit it. Keep it short; it can be enhanced later.
3. Send the answers to `plan_changes` in one change set: `set_table_layer` (table, layer),
   `set_table_lifecycle` (table, lifecycle), `set_table_description` (table, description). Show the preview,
   then approval and apply as in "Writing", then `verify_changes`.
4. Next step: for an `Active` table, offer the column mapping (column-mapping skill), which uses the description
   as context; for an `EOL` or `Obsolete` table, say it is left out of the work unless the person asks; then
   offer the next table to onboard from `work_queue`.
5. Several tables: by default onboard one table at a time, then offer the next. When the person asks for a
   batch ("onboard all tpch tables"), take the `onboard` items of `work_queue` and keep the same order of
   questions, each covering all of the tables: first a table of the layer proposals to confirm, then the
   lifecycle of each table, then the description of each table, one table at a time. Then one change set
   with all of them.
6. Enhance a description later, when the person asks: read the current description and the columns' terms
   (`table_overview`), draft a fuller description that keeps the person's meaning, show before → after, and
   write it only through a `set_table_description` change set.
7. In prod, after onboarding is applied, offer `plan_copy_to_uat` for the table: it copies layer, lifecycle and
   description too.
