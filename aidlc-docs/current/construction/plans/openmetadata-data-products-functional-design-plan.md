# Functional Design Plan: openmetadata-data-products

## Steps
- [x] Read the canonical baselines: `openmetadata-catalog.md` (BR-3, BR-5), `lakehouse-product-access.md` (product files, provisioning and removal), and `application-design.md`
- [x] Map the requirements to `data_products.py` (schema), `access_model.py` (plan), `access.py` (apply), and the product scripts
- [x] Ask the open design questions (wizard, 2026-12-18) and record the answers below
- [x] Domain entities: `ProductDomain`, `DomainSpec`, `DataProductSpec`, and the catalog parts of `AccessModel`
- [x] Business rules: BR-D1 to BR-D8
- [x] Business logic: parse, desired model, plan, apply order, entry point for the scripts, and failure behavior
- [x] PBT-01: identify the properties to test

## Questions (asked through the wizard; answers recorded)

### Question 1: Format of `domain`
A) Like product names; B) lowercase with hyphens; C) free display name; X) Other

[Answer]: C. Free display name.

### Question 2: Domain description and type in the product file
A) No; type Source-aligned and the description is generated; B) optional `domain_description`; X) Other

[Answer]: A

### Question 3: Owner of a managed domain
A) the owner teams of its products; B) no owner; C) platform admins; X) Other

[Answer]: C. Platform admins (the members of `role-platform-admin`).

### Question 4: A hand-made domain with the same name already exists
A) use it, but don't manage it; B) refuse with an error; X) Other

[Answer]: A

### Question 5 (follow-up to 1): Deriving the OpenMetadata name
A) a slug (lowercase; runs of other characters become one hyphen; the display name is kept); B) the exact text; X) Other

[Answer]: A

### Question 6 (follow-up to 1): Two spellings with the same slug
A) validation fails and names both files; B) the first product wins; X) Other

[Answer]: A

### Question 7 (follow-up to 1): Allowed characters
A) 2 to 64 characters: letters (Unicode), digits, space, `-`, `&`, `'`, starting with a letter; B) any printable text; X) Other

[Answer]: A
