# Requirements: OpenMetadata StarRocks grants

## Intent analysis
- **User request**: "start a new intent for the grants on schemas and tables / views" (queued in `docs/future-work.md` on 2026-12-18: the actual StarRocks grants, hand-made ones included, not the product files' intended state; StarRocks only).
- **Request type**: Enhancement (OpenMetadata catalog module).
- **Scope**: Multiple components: the StarRocks user reconciler (a new read-only service user), the OpenMetadata runner package and DAG, docs.
- **Complexity**: Moderate. The open technical points are whether a non-admin user can read the grant views on StarRocks 4.1.7, and how grants on external (Iceberg) catalogs appear there.
- **Depth**: Standard. Answers: `requirement-verification-questions.md`.

## Functional requirements
- **FR-1 Source**: Grants are read from the running StarRocks, not derived from the product files. Hand-made grants are included.
  - Reads use a dedicated read-only service user, `srv-openmetadata-grants`, created by the user reconciler like the other OpenMetadata service users.
  - It gets the least privilege that can read the role grants, the user grants and the role hierarchy: `SELECT` on `sys.grants_to_roles`, `sys.grants_to_users` and `sys.role_edges`, if 4.1.7 allows that.
  - `user_admin` is used only if a trial shows nothing narrower works. That decision goes back to the user.
- **FR-2 Placement**: Each schema and each table, view and MV gets a custom property "Access grants", in services `starrocks_prod` and `starrocks_uat`.
  - The affected schemas are the product namespaces and MV databases.
  - Databases (catalogs) get nothing.
- **FR-3 Effective grants** (changed by the trial, D-1): a table lists the privileges each grantee holds on it, as StarRocks reports them; schema- and catalog-wide grants come expanded per object, so no scope is shown. A schema lists catalog `USAGE`, schema privileges, and per grantee the table and MV privileges with how many of its objects they cover. Only privileges that apply to the object are listed.
- **FR-4 Grantees**: A row has these fields:
  - **Grantee**: the StarRocks role, or a user with direct privileges, shown by name.
  - **Group or team**: for a product role `role_<product>_<role>`, the Keycloak group `role-<product>-<role>` and the OpenMetadata team `<product>-<role>`.
  - **Privileges**: the privileges.
  - **Grantable**: whether the grantee can grant them on.
  - **Origin**: as in FR-5.

  Members of a role are not expanded.
- **FR-5 Origin marker**: Each row is one of:
  - `product`: explained by the product files, the same matrix the StarRocks bootstrap applies;
  - `platform`: `role_platform_admin`, built-in roles (`root`, `db_admin` and so on), and the platform's service users and roles, such as `srv-openmetadata` / `openmetadata_reader` and the audit loader;
  - `manual`: anything else, such as a grant made by hand or a role the platform does not manage.
- **FR-6 Refresh**: A step of the daily DAG `platform-openmetadata_sync` (and `openmetadata-status --sync-now`) refreshes the grants. The product scripts do not.
  - A property is written only when it changed.
  - An object without grants gets an empty list.
  - Objects that are no longer in the catalog are not touched.
- **FR-7 Failure**: If StarRocks or the grant read fails, that step fails and existing values are kept. The other sync tasks still run. A grant form the step cannot parse is shown as written, marked `manual`, and counted in the task log.
- **FR-8 Visibility**: Under the existing read-all model, every signed-in person can read the property, because it is metadata. Only the platform's sync writes it. People cannot edit it through the editor or owner roles; if 2.1.1 can't keep them out, it is overwritten on the next run.
- **FR-9 Status and docs**:
  - `openmetadata-status` shows when the grants were last refreshed and how many `manual` rows there are.
  - The OpenMetadata reference, the product owner and platform admin journeys, the CHANGELOG and the canonical knowledge are updated.

## Non-functional requirements
- **NFR-1 Least privilege**: The service user can read grants only. Its password or token follows the existing service-user handling: generated once, a 0600 file under `.runtime/credentials`, never logged.
- **NFR-2 Cost**: One read of the grant views per environment per run, and patches only for changed objects. A run with no change makes no writes.
- **NFR-3 Isolation**: The step needs no Polaris or Keycloak admin rights. It reads only StarRocks and the product files.
- **NFR-4 Testing**: The extensions are Security No, PBT Partial and Resiliency No. PBT rules apply to the pure parts, as in the previous intents (PBT-02, -03, -07, -08, -09):
  - effective-grant resolution;
  - origin classification;
  - the round trip of the property value;
  - the property patch is idempotent.

## Out of scope
- Grants in Polaris, RustFS or other systems.
- Expanding role members to people.
- Showing grants on catalogs.
- Refreshing from the product scripts.
- Changing grants from OpenMetadata.

## Open points for the trial (Code Generation step 1)
- Can a user with only `SELECT` on the `sys` grant views read every role's and user's grants on 4.1.7? Are external-catalog (Iceberg) grants included, and in what form?
- Does OpenMetadata 2.1.1 support a `table-cp` (tabular) custom property on `table` and `databaseSchema`, with its column limit? Otherwise the fallback is a markdown property.
- Can the property be kept out of the `EditCustomFields` rights that owners and editors hold?
