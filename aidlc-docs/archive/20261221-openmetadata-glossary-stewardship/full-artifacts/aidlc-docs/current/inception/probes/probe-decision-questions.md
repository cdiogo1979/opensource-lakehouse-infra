# Probe Gate Decision Questions

From `probe-findings.md` (2026-12-21).

## Question 1
T-4 failed: making a product's owner team the owner of a term does not stop other owners of the domain's glossary from editing it. How are a product's core terms protected (replaces C4 option A)?

A) A core marker as a tag per product on the term (for example classification `LakehouseCoreTerm`, tag `default`), plus a deny rule on glossary terms, managed by the access sync: editing is refused when the term has a product's core tag and the person is not in that product's owner team (the rule is checked in Build and Test)

B) A core glossary per product (for example `default-core`), in the product's domain, owned only by that product's owners

C) The core marker as a label only: the agent refuses to change another product's core term, but OpenMetadata doesn't enforce it

X) Other (please describe after [Answer]: tag below)

[Answer]: C

## Question 2
T-3: OpenMetadata supports typed relations between terms (with inverses) and custom properties. How is the term model (GR-1) stored?

A) Relations as relation types: `identifies` / `identifiedBy` (identifier to entity), `measureOf` / `hasMeasure` (home entity), `replacedBy` / `replaces` (deprecation), and the built-in `calculatedFrom` / `usedToCalculate` for derivatives and metric formulas; custom properties only for term type, aggregation, formula text and allowed values

B) Everything as custom properties on the term (type, identifies, home entity, replaced by, aggregation, formula, allowed values)

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 3
T-5: certification has three levels (Bronze, Silver, Gold). Which level does the 90% rule of GR-8 set?

A) Bronze; Silver and Gold stay free for stricter rules later

B) Silver

C) Two levels now: Bronze at 90% coverage, Silver at 100% coverage with the entity check passing; Gold later

X) Other (please describe after [Answer]: tag below)

[Answer]: X) Other: "silver and gold - as part of the process the PO should confirm the bronze, silver , gold layer of the table"

## Question 4
T-5: a certification expires after 30 days unless it is set again. Q8 chose `certify` run by hand in the proof of concept. Does that still hold?

A) Yes: run by hand in the proof of concept; the daily sync DAG runs it in a later intent; the expiry is documented

B) Add `certify` to the daily sync DAG in this intent, as a platform bot

X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Clarification 1 (Question 3)
The answer "silver and gold - as part of the process the PO should confirm the bronze, silver , gold layer of the table" can mean two things: which tables get certified, or which certification level a table gets.

### Clarification Question 1
How do the table's layer and its certification relate?

A) The owner confirms each table's layer (bronze, silver or gold, kept as a tag on the table, with the agent proposing it from names and lineage). Only silver and gold tables can be certified; bronze tables are measured but never certified. A silver or gold table that meets the 90% rule gets the certification level of its layer (`Certification.Silver` or `Certification.Gold`)

B) The owner confirms each table's layer; every table meeting the 90% rule gets the certification level of its layer, bronze included (`Certification.Bronze`, `Silver` or `Gold`)

C) The layer is confirmed by the owner but independent of certification; the 90% rule sets Silver, and Gold needs 100% coverage with the entity check

X) Other (please describe after [Answer]: tag below)

[Answer]: C
