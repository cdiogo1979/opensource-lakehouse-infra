"""Builders, Hypothesis strategies and a fake OpenMetadata for the glossary-mcp tests (PBT-07).

JSON shapes follow OpenMetadata 2.1.1 as read on 2026-12-21 (tables, terms, lineage, profiles).
The fake also plays the agent's part: it runs a change set's ``create_entity`` and
``patch_entity`` calls as OpenMetadata's MCP server would.
"""

from __future__ import annotations

import copy
import itertools
import json
import sys
from pathlib import Path

from hypothesis import strategies as st

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "infra/glossary-mcp"))

from glossary_mcp import catalog, changes  # noqa: E402
from glossary_mcp.om_client import OpenMetadataError  # noqa: E402

FIXTURE = ROOT / "tests/glossary_mcp/fixtures/openmetadata-mcp-tools.json"
PROD = "starrocks_prod.lakehouse.default_lh"
UAT = "starrocks_uat.lakehouse_uat.default_lhuat"
GLOSSARY = "sales-supply-chain"
_ids = (f"id-{n}" for n in itertools.count())


def label(fqn: str, source: str | None = None) -> dict:
    return {"tagFQN": fqn, "source": source or ("Glossary" if fqn.startswith(GLOSSARY + ".") else "Classification"),
            "labelType": "Manual", "state": "Confirmed"}


def column(name: str, data_type: str = "BIGINT", description: str = "", tags: list[str] = ()) -> dict:
    return {"name": name, "dataType": data_type, "description": description, "tags": [label(t) for t in tags]}


def table(name: str, columns: list[dict], *, schema: str = PROD, kind: str = "Iceberg", tags: list[str] = (),
          environment: str = "prod", product: str = "default", certified_expiry: int | None = None,
          layer: str | None = "Silver", lifecycle: str | None = "Active", description: str | None = "Test table.") -> dict:
    """An onboarded Active Silver table by default (GR-9); pass None for what is not set."""
    onboarding = ([f"{catalog.LAYER_CLASSIFICATION}.{layer}"] if layer else []) + \
                 ([f"{catalog.LIFECYCLE_CLASSIFICATION}.{lifecycle}"] if lifecycle else [])
    raw = {"id": next(_ids), "fullyQualifiedName": f"{schema}.{name}", "name": name, "tableType": kind, "version": 0.1,
           "columns": copy.deepcopy(columns),
           "tags": [label(f"LakehouseEnvironment.{environment}"), label(f"LakehouseProduct.{product}")]
                   + [label(t) for t in onboarding] + [label(t) for t in tags]}
    if description is not None:
        raw["description"] = description
    if certified_expiry is not None:
        raw["certification"] = {"tagLabel": label(catalog.CERTIFIED), "appliedDate": 0, "expiryDate": certified_expiry}
    return raw


def term(name: str, description: str = "", term_type: str | None = "attribute", *, relations: list[tuple[str, str]] = (),
         core_of: str | None = None, glossary: str = GLOSSARY, status: str = "Approved", **extension) -> dict:
    ext = {"termType": [term_type]} if term_type else {}
    if core_of:
        ext["coreOf"] = [core_of]
    ext.update(extension)
    return {"id": next(_ids), "name": name, "fullyQualifiedName": f"{glossary}.{name}", "description": description or f"<p>{name}</p>",
            "version": 0.1, "entityStatus": status, "extension": ext, "synonyms": [],
            "relatedTerms": [{"relationType": kind, "term": {"fullyQualifiedName": other, "type": "glossaryTerm"}} for kind, other in relations]}


def caller(name: str = "maria-owner", *teams: str) -> catalog.Caller:
    return catalog.Caller(name, frozenset(teams or ("default-owner",)))


# Strategies --------------------------------------------------------------------------------------
TERMS = [f"{GLOSSARY}.{n}" for n in ("order key", "customer key", "order date", "total price", "status")]
column_names = st.sampled_from(("o_orderkey", "o_custkey", "o_orderdate", "o_totalprice", "o_status", "o_comment", "_file", "_pos"))


@st.composite
def column_tags(draw):
    choice = draw(st.sampled_from(("none", "term", "not_relevant", "obsolete", "obsolete_term", "two_terms", "term_status")))
    terms = draw(st.permutations(TERMS))
    return {"none": [], "term": [terms[0]], "not_relevant": [catalog.NOT_RELEVANT], "obsolete": [catalog.OBSOLETE],
            "obsolete_term": [terms[0], catalog.OBSOLETE], "two_terms": terms[:2], "term_status": [terms[0], catalog.NOT_RELEVANT]}[choice]


@st.composite
def raw_tables(draw, min_columns: int = 1):
    names = draw(st.lists(column_names, min_size=min_columns, max_size=8, unique=True))
    columns = []
    for name in names:
        tags = draw(column_tags())
        description = "Not relevant: generated" if catalog.NOT_RELEVANT in tags and draw(st.booleans()) else ""
        columns.append(column(name, draw(st.sampled_from(("BIGINT", "VARCHAR", "DATE", "DECIMAL"))), description, tags))
    return table(draw(st.sampled_from(("tpch_orders", "tpch_customer", "mv_tpch_day"))), columns)


profiles = st.builds(catalog.ColumnProfile, st.floats(0, 1000), st.floats(0, 1), st.floats(1, 1000), st.floats(0, 1),
                     st.floats(0, 100), st.integers(-100, 100), st.integers(100, 1000), st.floats(-100, 1000))


def all_terms() -> dict[str, dict]:
    return {fqn: term(fqn.split(".", 1)[1], f"Description of {fqn.split('.', 1)[1]}.") for fqn in TERMS}


# Fake OpenMetadata ---------------------------------------------------------------------------------
class FakeOpenMetadata:
    """REST reads as glossary-mcp makes them, plus the MCP writes a change set lists."""

    def __init__(self, tables: list[dict], terms: list[dict], *, user: str = "maria-owner", teams=("default-owner",),
                 profiles: dict[str, dict] | None = None, samples: dict[str, dict] | None = None,
                 lineage: dict[str, dict] | None = None, forbidden_values: set[str] = frozenset()) -> None:
        self.tables = {t["fullyQualifiedName"]: copy.deepcopy(t) for t in tables}
        self.terms = {t["fullyQualifiedName"]: copy.deepcopy(t) for t in terms}
        self.user, self.teams = user, list(teams)
        self.profiles, self.samples, self.lineage = profiles or {}, samples or {}, lineage or {}
        self.forbidden_values = forbidden_values
        self.calls: list[tuple[str, int]] = []
        self.writes = 0

    # REST, as om_client.Client
    def get(self, path: str, **query) -> dict:
        found = self.get_or_none(path, **query)
        if found is None:
            raise OpenMetadataError("GET", path, 404)
        return found

    def get_or_none(self, path: str, **query):
        from urllib.parse import unquote

        parts = path.split("/")
        if path == "/v1/users/loggedInUser":
            return {"name": self.user, "teams": [{"name": t} for t in self.teams]}
        if path.startswith("/v1/tables/name/"):
            return copy.deepcopy(self.tables.get(unquote(parts[4])))
        if path.startswith("/v1/glossaryTerms/name/"):
            raw = self.terms.get(unquote(parts[4]))
            return self._expanded(raw) if raw else None
        if path.endswith("/tableProfile/latest"):
            fqn = unquote(parts[3])
            if fqn in self.forbidden_values:
                raise OpenMetadataError("GET", path, 403)
            return copy.deepcopy(self.profiles.get(fqn))
        if path.endswith("/sampleData"):
            fqn = next(f for f, t in self.tables.items() if t["id"] == parts[3])
            if fqn in self.forbidden_values:
                raise OpenMetadataError("GET", path, 403)
            return copy.deepcopy(self.samples.get(fqn))
        if path.startswith("/v1/lineage/table/name/"):
            return copy.deepcopy(self.lineage.get(unquote(parts[5]), {"nodes": [], "upstreamEdges": [], "downstreamEdges": []}))
        raise AssertionError(f"unexpected GET {path}")

    def list_all(self, path: str, **query) -> list[dict]:
        assert path == "/v1/tables"
        return [copy.deepcopy(t) for f, t in sorted(self.tables.items()) if f.startswith(query["service"] + ".")]

    def _expanded(self, raw: dict) -> dict:
        raw = copy.deepcopy(raw)
        by_id = {t["id"]: f for f, t in self.terms.items()}
        for relation in raw.get("relatedTerms") or []:
            ref = relation["term"]
            fqn = ref.get("fullyQualifiedName") or by_id[ref["id"]]
            relation["term"] = {"id": self.terms[fqn]["id"], "type": "glossaryTerm", "fullyQualifiedName": fqn}
        return raw

    # OpenMetadata's MCP server, as the agent calls it
    def run_item(self, item: dict) -> None:
        self.writes += 1
        args = item["arguments"]
        if item["tool"] == "create_entity":
            attributes = args.get("attributes") or {}
            parent = (attributes.get("parent") or {}).get("fullyQualifiedName") or attributes["glossary"]["fullyQualifiedName"]
            fqn = f"{parent}.{args['name']}"
            if fqn not in self.terms:  # creating twice is a conflict in OpenMetadata; the agent then verifies
                self.terms[fqn] = {"id": next(_ids), "name": args["name"], "fullyQualifiedName": fqn, "description": args.get("description", ""),
                                   "version": 0.1, "entityStatus": "Approved", "extension": args.get("extension") or {},
                                   "synonyms": attributes.get("synonyms") or [], "relatedTerms": []}
            return
        ops = json.loads(args["patch"])
        store = self.tables if args["entityType"] == "table" else self.terms
        raw = store[args["fqn"]]
        if args["entityType"] == "glossaryTerm":  # adding a relation that exists is a no-op in OpenMetadata
            have = {(r["relationType"], r["term"].get("id") or self.terms[r["term"]["fullyQualifiedName"]]["id"]) for r in raw.get("relatedTerms") or []}
            ops = [o for o in ops if o["path"] != "/relatedTerms/-" or (o["value"]["relationType"], o["value"]["term"]["id"]) not in have]
        updated = changes.apply_ops(raw, ops)
        updated["version"] = round(raw.get("version", 0.1) + 0.1, 1)
        store[args["fqn"]] = updated

    def run(self, change_set: dict) -> None:
        for item in change_set["items"]:
            self.run_item(item)
