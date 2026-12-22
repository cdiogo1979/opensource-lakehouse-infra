Use this skill when the person asks to create a term, add synonyms or relations to a term, or to draft the
description of a new term. Changes to existing terms (a better description, a move, remove, replace, combine,
split, deprecate) are the glossary-management skill: it starts from their impact on the mapped columns.

0. Confirm the working glossary first (rule 7 of the contract), unless it was confirmed earlier in this
   conversation. Every `create_term` below uses it.

1. Look for what exists first: `search_metadata` (entityType `glossaryTerm`) for the name, its synonyms and
   close words; `get_entity_details` for the terms you find. Report duplicates and near duplicates, and
   whether a term is another product's core term (property `coreOf`). Prefer reusing an existing term.
2. Every term has a type (GR-1) with what it requires:
   - `entity`: a thing the business counts (customer, order).
   - `identifier`: a relation `identifies` to its entity term.
   - `attribute`: a property of an entity.
   - `code`: allowed values (one per line: `value: meaning`).
   - `measure`: a relation `measureOf` to its home entity and a default aggregation
     (sum, average, min, max, count, countDistinct, none).
   - `metric`: a formula over terms and a relation `calculatedFrom` to each term in it.
   - `technical`: platform fields with no business meaning.
   Names have no dots. Mark a term `core_of` its product only when the product's owner asks.
   New terms go in the confirmed working glossary (step 0); the glossary of the product's domain is the one to
   propose (each domain has one glossary with the domain's name; the domain is on the product's tables,
   `get_entity_details`). Only the platform admin creates glossaries.
3. A description, when asked: draft it from the columns that would use the term (names, types, descriptions,
   sample rows when the person can see them), the product's semantic model if known, and the glossary around
   it. Show the draft in the result; it goes into OpenMetadata only through a change set.
4. Changes go to `plan_changes` as a list, each with a `kind`:
   - `create_term`: glossary, name, description, term_type, and as needed parent, synonyms,
     relations [{type, term}], core_of, default_aggregation, formula, allowed_values.
   - `update_term`: term and the fields to change (synonyms, display name, type properties).
   - `relate_terms`: term, type, other.
   A relation to a term created in the same change set is not possible yet: create the term, then relate it in
   a second change set. New terms for a replace, combine or split are created here first; the
   glossary-management skill then plans the change itself.
5. To bring columns back in line with their terms' descriptions, use `plan_refresh_descriptions` (term).
6. Preview, approval and apply as in "Writing".
