# Post-deployment question: glossaries (2026-12-18)

Context: the default product's owner cannot manage a glossary for the domain. No glossary exists; only platform admins may create one (the default rules are narrowed, BR-4.1); domains are owned by the platform admins (BR-D2.3).

## Question 1
How should product owners get glossaries for their domain?

A) One glossary per domain: the platform creates a glossary named after each domain, linked to it and owned by the owners of that domain's products; they create, edit and delete its terms; others read. Removed with the domain only if it has no terms.
B) Owners create their own glossaries and fully manage the ones they own; the platform creates none.
C) Owners co-own the domain beside the platform admins; glossaries still need an admin to create.
D) Keep admin-only and document it.
X) Other

[Answer]: A (asked through the wizard)

## Question 2 (schema table lists)
A schema's table list needs `ViewAll` on tables (the UI asks for `certification`, which OpenMetadata 2.1.1 maps to `ViewAll`; it is fixed in server code, not configurable), and `ViewAll` on a table also unlocks sample rows and profiles. How should the platform handle it?

A) Everyone gets `ViewAll` on tables; a deny rule blocks sample rows and profiles unless the user has the table's `<product>-values-<env>` role (or is a bot).
B) Keep tables as today; the schema table list stays empty for non-admins (known limitation).
X) Other

[Answer]: X first ("can the viewBasic not be adjusted to show tags, owners, domains, dataProducts, certification": answered that the field-to-right mapping is in OpenMetadata's code, four of the five are already basic, only `certification` is not), then A ("build the ViewAll plus deny rule").
