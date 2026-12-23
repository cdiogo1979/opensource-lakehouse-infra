# Requirements to Units

No user stories in this intent (skipped in the execution plan); the map uses the requirements.

| Requirement | Unit 1 | Unit 2 | Unit 3 |
|---|---|---|---|
| GR-1 term model (relation types, properties) | setup objects | uses them in plans and checks | skill `glossary-terms` |
| GR-2 core marker (label) | `coreOf` property | refuses plans changing another product's core term | skill rule |
| GR-3 every column a term or a status | `LakehouseColumnStatus` | `validate_*`, `score` | skill `column-mapping` |
| GR-4 descriptions follow terms | | `plan_changes`, `plan_refresh_descriptions` | skills |
| GR-5 one live term per table | | `validate_*`, `plan_changes` refuses | skill `column-mapping` |
| GR-6 table as entity term | | `check_entity` | skill `column-mapping` |
| GR-7 propagation over lineage | | `propagation_candidates`, `compare_profiles` | skill `lineage-propagation` |
| GR-8 coverage and certification | | `score`, `work_queue`, `glossary-certify` | skill `glossary-health` |
| GR-9 table layer | `LakehouseLayer` | `set_table_layer` in plans | skill `column-mapping` |
| FR-1 agent | | | spec, assembly |
| FR-2 as the owner (OAuth) | | token passthrough, trial | OAuth wiring |
| FR-3 preview, then apply | | change sets, `verify_changes` | skill contract |
| FR-4 to FR-8, FR-11, FR-13 | | tools | skills |
| FR-9 data values | | reads profiles and samples as the person | |
| FR-10 environments | | `plan_copy_to_uat`, scores per environment | |
| FR-12 health and certification | | `score`, `glossary-certify` | skill |
| FR-14 setup | all | | |
| FR-15 documentation | | | docs |
| FR-16 output contract | | `unknowns` in every result | shared contract file |
| FR-17 table layer | | | skill `column-mapping` |
| NFR-1 deterministic rules | | pure modules | |
| NFR-2 re-runnable writes | | idempotent planned calls | |
| NFR-3 least privilege | | no admin token in the server | |
| NFR-4 optional module | | Compose service | LibreChat wiring |
| NFR-5 tests | unit tests | unit, property, contract tests | drift test |
