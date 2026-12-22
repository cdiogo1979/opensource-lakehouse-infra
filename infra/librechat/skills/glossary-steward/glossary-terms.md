Use this skill when the person asks to create, change, deprecate, split or merge a term, or to draft a description.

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
   - `update_term`: term and the fields to change.
   - `relate_terms`: term, type, other.
   - `deprecate_term`: term, replaced_by (a list of terms).
   Split a term: create the new terms, then deprecate the old one with replaced_by both.
   Merge terms: deprecate each with replaced_by the term that stays.
5. A changed description changes the description of every column mapped to the term (GR-4): the change set
   includes them. To bring columns back in line with their terms, use `plan_refresh_descriptions` (term).
6. Preview, approval and apply as in "Writing". After a deprecation, recommend remapping the columns that
   still use the old term (`validate_product` lists them).
