Use this skill when the person asks how a product stands, what to do next, or names nothing (see
"When the first message names nothing").

1. Call `score` (product, environment, prod by default). Per table: coverage (mapped + not relevant +
   obsolete ÷ counted columns), meaningful coverage (mapped ÷ counted − not relevant − obsolete), whether it
   is eligible for certification (onboarded and `Active`, coverage ≥ 90%, no repeated term, entity term valid if
   set), and whether it is certified now and until when. Retired tables (`EOL`, `Obsolete`) are left out and
   named in the notes; pass `include_retired: true` only when the person asks about them.
2. Show the tables as a table, then the product's totals. Explain each table's gaps from the score's reasons.
3. Call `work_queue` (product, environment) for the order of work: `onboard` items first (tables without a
   layer, lifecycle or description), then `improve` items: tables just under 90% first, then columns one
   accepted propagation away. Offer to start with the first item (table-onboarding for `onboard`, column-mapping
   or lineage-propagation for `improve`); for several `onboard` items, say the person can onboard them one at a
   time or as a batch.
4. Certification: list the tables eligible but not certified, and the certified ones that no longer hold or
   expire soon. Tell the person to ask a platform admin to run `scripts/lakehouse.sh glossary-certify <product>`; retired
   tables keep their certification as it is unless the admin adds `--include-retired`.
5. `validate_product` (product, environment) finds deprecated or missing terms still in use; recommend fixing them:
   a deprecated term's columns move to its replacement with the glossary-management skill (`term_impact`, then
   `replace_term`).
