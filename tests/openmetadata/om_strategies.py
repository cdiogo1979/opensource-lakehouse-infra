"""Imports and Hypothesis generators for the OpenMetadata module tests (PBT-02, PBT-03, PBT-07)."""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/openmetadata"))

_SPEC = importlib.util.spec_from_file_location("data_products_for_openmetadata", ROOT / "infra/products/data_products.py")
dp = importlib.util.module_from_spec(_SPEC)
sys.modules[_SPEC.name] = dp
_SPEC.loader.exec_module(dp)

from lakehouse_openmetadata import lineage_model  # noqa: E402

CATALOGS = ("lakehouse", "lakehouse_uat", "lakehouse_dev")
NAMESPACES = ("default_lh", "default_lhuat", "default_lhdev", "audit_lh", "audit_lhuat")
identifiers = st.text(st.sampled_from("abcdefgh_0123"), min_size=1, max_size=6)
tables = st.builds(lineage_model.TableName, st.sampled_from(CATALOGS), st.sampled_from(NAMESPACES), st.sampled_from(("orders", "region", "nation", "lineitem", "t1")))
column_names = st.sampled_from(("id", "name", "amount", "region_key", "created_at"))


@st.composite
def gold_rows(draw):
    """Consistent table and column rows, as the gold tables hold them."""
    targets = draw(st.lists(tables, min_size=0, max_size=5, unique=True))
    table_rows, column_rows = [], []
    for target in targets:
        inputs = draw(st.lists(tables, max_size=3, unique=True))
        dag = draw(st.one_of(st.none(), st.just(f"default-main-{target.table}")))
        table_rows.append(lineage_model.TableRow(
            target.catalog, target.namespace, target.table, last_dag_id=dag,
            last_task_id=draw(st.one_of(st.none(), st.just("submit_load"))), last_run_id="run-1",
            input_tables=lineage_model.SEPARATOR.join(sorted(t.dotted for t in inputs)) or None,
        ))
        for column in draw(st.lists(column_names, max_size=4, unique=True)):
            sources = draw(st.lists(st.tuples(st.sampled_from(inputs) if inputs else tables, column_names), max_size=3, unique=True))
            column_rows.append(lineage_model.ColumnRow(
                target.catalog, target.namespace, target.table, column,
                input_columns=lineage_model.SEPARATOR.join(sorted(f"{t.dotted}.{c}" for t, c in sources)) or None,
                transformations=draw(st.sampled_from((None, "DIRECT IDENTITY", "DIRECT TRANSFORMATION, INDIRECT AGGREGATION"))),
            ))
    return table_rows, column_rows


scopes = st.sets(st.tuples(st.sampled_from(CATALOGS[:2]), st.sampled_from(NAMESPACES)), max_size=10).map(frozenset)

from types import SimpleNamespace  # noqa: E402

from lakehouse_openmetadata import access_model  # noqa: E402

LEVELS = ("none", "read", "write", "manage")
MV_LEVELS = ("none", "read", "author", "manage")
ROLES = ("owner", "developer", "analyst", "writer")


def product(name: str, access: dict, mvs: dict, domain: str | None = None):
    """A product shaped like data_products.Product, with only what the module reads."""
    environments = tuple(
        SimpleNamespace(key=key, catalog={"prod": "lakehouse", "uat": "lakehouse_uat", "dev": "lakehouse_dev"}[key],
                        namespace=f"{name}_lh{'' if key == 'prod' else key}", mv_database=f"{name}_lh{'' if key == 'prod' else key}")
        for key in ("prod", "uat", "dev")
    )
    return SimpleNamespace(name=name, environments=environments, groups={role: f"role-{name}-{role}" for role in ROLES},
                           access=access, materialized_views=mvs, description=f"The {name} data product",
                           domain=SimpleNamespace(display=domain or name, name=dp.domain_slug(domain or name)))


def _levels(values):
    return st.fixed_dictionaries({role: st.fixed_dictionaries({env: st.sampled_from(values) for env in ("prod", "uat", "dev")}) for role in ROLES})


products = st.lists(
    st.tuples(st.from_regex(r"[a-z][a-z0-9]{1,6}", fullmatch=True), _levels(LEVELS), _levels(MV_LEVELS)),
    min_size=1, max_size=3, unique_by=lambda item: item[0],
).map(lambda items: [product(*item) for item in items])
people = st.builds(access_model.Person, st.sampled_from(("ana", "bo", "cy", "di", "ed")),
                   st.one_of(st.none(), st.just("x@example.test")))


@st.composite
def memberships(draw, items):
    groups = [g for p in items for g in p.groups.values()] + [access_model.PLATFORM_ADMIN_GROUP]
    return {g: draw(st.lists(people, max_size=3, unique_by=lambda p: p.username)) for g in groups}


# OpenMetadata 2.1.1's GlossaryTermApprovalWorkflow, trimmed to its start and a first branch.
APPROVAL_WORKFLOW = {
    "id": "wf-1", "name": "GlossaryTermApprovalWorkflow", "displayName": "Glossary Approval Workflow", "description": "Approval.",
    "version": 0.1, "deployed": True, "updatedBy": "admin",
    "trigger": {"type": "eventBasedEntity", "config": {"entityTypes": ["glossaryTerm"], "events": ["Created", "Updated"], "exclude": ["entityStatus"]}},
    "config": {"storeStageStatus": True, "autoAssignOwners": True},
    "nodes": [{"type": "startEvent", "subType": "startEvent", "name": "GlossaryTermCreated"},
              {"type": "automatedTask", "subType": "checkEntityAttributesTask", "name": "CheckIfGlossaryTermIsAutomationProposal",
               "config": {"rules": "{}"}, "input": ["relatedEntity"], "inputNamespaceMap": {"relatedEntity": "global"}, "branches": ["true", "false"]},
              {"type": "endEvent", "subType": "endEvent", "name": "ApprovedEnd"},
              {"type": "endEvent", "subType": "endEvent", "name": "DraftEnd"}],
    "edges": [{"from": "GlossaryTermCreated", "to": "CheckIfGlossaryTermIsAutomationProposal"},
              {"from": "CheckIfGlossaryTermIsAutomationProposal", "to": "DraftEnd", "condition": "true"},
              {"from": "CheckIfGlossaryTermIsAutomationProposal", "to": "ApprovedEnd", "condition": "false"}],
}
