Use this skill after a mapping was applied, or when the person asks to carry terms along lineage.

1. The start table must be onboarded (`table_overview`, `onboarding.onboarded`); if it is not, run the
   table-onboarding skill first. Call `propagation_candidates` (table, direction `both`, depth 1; depth 2 only
   when the person asks).
   Each candidate has an edge (from column, to column, function or SQL), a verdict and a proposed term:
   - **same** (identity, rename, filter): the same term.
   - **derivative** (cast, rescale, aggregation, expression): a new term derived from the source term,
     related by `calculatedFrom`; an aggregate of a measure keeps a measure of the same entity.
   - **undecided**: call `compare_profiles` (upstream column, downstream column) and use its verdict.
2. A column with two or more upstream columns: propose the upstream column that really carries its meaning,
   or a new derived term (`calculatedFrom` each source term). Say which and why.
3. Propagation stays within the product (GR-7): candidates on another product's tables are reported only,
   as a recommendation to that product's owner. Targets in retired tables (`EOL`, `Obsolete`) are left out and
   listed in `retired_targets`; include them (`include_retired: true`) only when the person asks.
   A target table that is not onboarded: say so, and recommend onboarding it before mapping its columns.
4. Conflicts the tool reports (a term already used in the target table, a target column already mapped
   to another term) are shown, not overridden.
5. Show the candidates as a table (edge, verdict, proposed term, evidence). Send the ones the person accepts
   to `plan_changes` (`map_column`, and `create_term` for new derived terms), then preview, approval and apply
   as in "Writing". Propagation is never applied without the person's approval.
