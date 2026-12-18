# Requirement Verification Questions: 20261218-openmetadata-data-products

Asked through the question wizard on 2026-12-18; answers recorded below.

## Question 1: Domain field
Is the new product YAML field for the OpenMetadata domain required, or optional with a default?

A) Optional; when absent the domain is the product name, and `--init` writes `domain: {name}`
B) Required in every product file
X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 2: Changing the domain
Can a product's domain change after the product is applied?

A) Changeable: reapplying moves the data product and its assets to the new domain
B) Locked once applied, like namespaces and buckets
X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 3: Domain shape
What may the domain value be?

A) A flat name only (one top-level domain; several products may share it)
B) A nested path of domain and subdomains
X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 4: OpenMetadata not running
What should `create-data-product.sh` do when OpenMetadata is not running?

A) Skip the step with a notice; the next sync creates the domain and data product
B) Fail the run
C) No script step; only the daily sync creates them
X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 5: Assets
Which of the product's assets belong to its OpenMetadata data product?

A) All it already owns: prod and uat tables, views and MVs, Metabase dashboards and charts, Airflow pipelines
B) Prod tables and MVs only
X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question 6: Removal
What happens in OpenMetadata when `remove-data-product.sh` removes a product?

A) The managed data product is deleted, and its managed domain too when no other product uses it
B) Nothing in the script; the next sync deletes what no product file describes
X) Other (please describe after [Answer]: tag below)

[Answer]: A

## Question: Security Extensions
Should security extension rules be enforced for this project?

A) Yes — enforce all SECURITY rules as blocking constraints
B) No — skip all SECURITY rules
X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question: Property-Based Testing Extension
Should property-based testing (PBT) rules be enforced for this project?

A) Yes — enforce all PBT rules as blocking constraints
B) Partial — enforce PBT rules only for pure functions and serialization round-trips
C) No — skip all PBT rules
X) Other (please describe after [Answer]: tag below)

[Answer]: B

## Question: Resiliency Extensions
Should the resiliency baseline be applied to this project?

A) Yes
B) No
X) Other (please describe after [Answer]: tag below)

[Answer]: B
