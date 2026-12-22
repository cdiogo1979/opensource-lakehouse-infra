"""Builders, Hypothesis strategies and a fake OpenMetadata for the glossary-mcp tests (PBT-07).

JSON shapes follow OpenMetadata 2.1.1 as read on 2026-12-21 (tables, terms, lineage, profiles).
The fake also plays the agent's part: it runs a change set's ``create_entity`` and
``patch_entity`` calls as OpenMetadata's MCP server would, and ``delete_unused_term`` through
glossary-mcp. As OpenMetadata 2.1.1 does (T-8): a term's relations are kept on both terms with the
inverse type; moving a term renames it, its children and their column tags; a delete removes the
term's column tags.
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
          layer: str | None = "Silver", lifecycle: str | None = "Active", description: str | None = "Test table.",
          owners: list[str] = ()) -> dict:
    """An onboarded Active Silver table by default (GR-9); pass None for what is not set."""
    onboarding = ([f"{catalog.LAYER_CLASSIFICATION}.{layer}"] if layer else []) + \
                 ([f"{catalog.LIFECYCLE_CLASSIFICATION}.{lifecycle}"] if lifecycle else [])
    raw = {"id": next(_ids), "fullyQualifiedName": f"{schema}.{name}", "name": name, "tableType": kind, "version": 0.1,
           "columns": copy.deepcopy(columns),
           "tags": [label(f"LakehouseEnvironment.{environment}"), label(f"LakehouseProduct.{product}")]
                   + [label(t) for t in onboarding] + [label(t) for t in tags]}
    if description is not None:
        raw["description"] = description
    if owners:
        raw["owners"] = [{"name": o, "type": "team"} for o in owners]
    if certified_expiry is not None:
        raw["certification"] = {"tagLabel": label(catalog.CERTIFIED), "appliedDate": 0, "expiryDate": certified_expiry}
    return raw


def term(name: str, description: str = "", term_type: str | None = "attribute", *, relations: list[tuple[str, str]] = (),
         core_of: str | None = None, glossary: str = GLOSSARY, status: str = "Approved", parent: str | None = None, **extension) -> dict:
    ext = {"termType": [term_type]} if term_type else {}
    if core_of:
        ext["coreOf"] = [core_of]
    ext.update(extension)
    return {"id": next(_ids), "name": name, "fullyQualifiedName": f"{parent or glossary}.{name}", "description": description or f"<p>{name}</p>",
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
INVERSE = {"identifies": "identifiedBy", "measureOf": "hasMeasure", "replacedBy": "replaces", "calculatedFrom": "usedToCalculate",
           "broader": "narrower", "partOf": "hasPart"}
INVERSE |= {v: k for k, v in INVERSE.items()}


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
        self.deleted: list[str] = []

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
        if path.startswith("/v1/glossaryTerms/") and path.endswith("/assets"):
            fqn = self._by_id(parts[3])
            if fqn is None:
                return None
            data = []
            for name, raw in sorted(self.tables.items()):
                hits = [c["name"] for c in raw.get("columns") or [] if fqn in {t["tagFQN"] for t in c.get("tags") or []}]
                if hits or fqn in {t["tagFQN"] for t in raw.get("tags") or []}:
                    data.append({"type": "table", "fullyQualifiedName": name})
                    data += [{"type": "tableColumn", "fullyQualifiedName": f"{name}.{c}"} for c in hits]
            return {"data": data, "paging": {"total": len(data)}}
        if path.startswith("/v1/glossaryTerms/") and len(parts) == 4:
            fqn = self._by_id(parts[3])
            return self._expanded(self.terms[fqn]) if fqn else None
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

    def _by_id(self, term_id: str) -> str | None:
        return next((f for f, t in self.terms.items() if t["id"] == term_id), None)

    def request(self, method: str, path: str, body=None, *, query=None, patch=False):
        assert method == "DELETE" and path.startswith("/v1/glossaryTerms/"), (method, path)
        fqn = self._by_id(path.split("/")[3])
        if fqn is None:
            raise OpenMetadataError(method, path, 404)
        if any(f.startswith(fqn + ".") for f in self.terms):
            raise OpenMetadataError(method, path, 400)  # a term with children, not recursive
        self.deleted.append(fqn)
        removed = self.terms.pop(fqn)
        for other in self.terms.values():  # OpenMetadata drops the relations and the column tags (T-8)
            other["relatedTerms"] = [r for r in other.get("relatedTerms") or [] if self._ref_id(r["term"]) != removed["id"]]
        for raw in self.tables.values():
            raw["tags"] = [t for t in raw.get("tags") or [] if t["tagFQN"] != fqn]
            for c in raw.get("columns") or []:
                c["tags"] = [t for t in c.get("tags") or [] if t["tagFQN"] != fqn]
        return {}

    def _ref_id(self, ref: dict) -> str:
        return ref.get("id") or self.terms[ref["fullyQualifiedName"]]["id"]

    def _expanded(self, raw: dict) -> dict:
        raw = copy.deepcopy(raw)
        raw["children"] = [{"type": "glossaryTerm", "fullyQualifiedName": f, "id": t["id"]} for f, t in sorted(self.terms.items())
                           if f.rsplit(".", 1)[0] == raw["fullyQualifiedName"]]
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
        if item["tool"] == "delete_unused_term":
            from glossary_mcp import service

            result = service.run(self, service.delete_unused_term, args["term"], args["version"])
            self.last_delete = result["result"]
            return
        ops = json.loads(args["patch"])
        store = self.tables if args["entityType"] == "table" else self.terms
        raw = store[args["fqn"]]
        if args["entityType"] == "glossaryTerm" and any(o["path"] == "/entityStatus" for o in ops):
            # OpenMetadata 2.1.1: the approval workflow owns a term's status; an owner's patch is refused.
            raise AssertionError("403: the lifecycle stage of glossaryTerm is managed by the workflow GlossaryTermApprovalWorkflow")
        if args["entityType"] == "glossaryTerm":  # adding a relation that exists is a no-op in OpenMetadata
            have = {(r["relationType"], self._ref_id(r["term"])) for r in raw.get("relatedTerms") or []}
            ops = [o for o in ops if o["path"] != "/relatedTerms/-" or (o["value"]["relationType"], o["value"]["term"]["id"]) not in have]
        moves = [o for o in ops if o["path"] == "/parent"]
        updated = changes.apply_ops(raw, [o for o in ops if o["path"] != "/parent"])
        updated["version"] = round(raw.get("version", 0.1) + 0.1, 1)
        store[args["fqn"]] = updated
        if args["entityType"] == "glossaryTerm":
            self._sync_inverse(raw, updated)
            # The platform's step in the approval workflow (setup SR-10): replacedBy sets Deprecated.
            if any(r["relationType"] == "replacedBy" for r in updated.get("relatedTerms") or []):
                updated["entityStatus"] = "Deprecated"
            for move in moves:
                parent = self._by_id(move["value"]["id"]) if move["op"] != "remove" else raw["fullyQualifiedName"].split(".", 1)[0]
                self._rename(args["fqn"], f"{parent}.{raw['name']}")

    def _sync_inverse(self, before: dict, after: dict) -> None:
        """OpenMetadata keeps a relation on both terms, the other with the inverse type."""
        def pairs(raw):
            return {(r["relationType"], self._ref_id(r["term"])) for r in raw.get("relatedTerms") or []}
        me = after["id"]
        for kind, other_id in pairs(after) - pairs(before):
            other = self.terms[self._by_id(other_id)]
            back = INVERSE.get(kind, kind)
            if (back, me) not in pairs(other):
                other.setdefault("relatedTerms", []).append({"relationType": back, "term": {"id": me, "type": "glossaryTerm"}})
        for kind, other_id in pairs(before) - pairs(after):
            other = self.terms.get(self._by_id(other_id) or "")
            if other:
                back = INVERSE.get(kind, kind)
                other["relatedTerms"] = [r for r in other.get("relatedTerms") or [] if (r["relationType"], self._ref_id(r["term"])) != (back, me)]

    def _rename(self, old: str, new: str) -> None:
        """A move: the term and its children get new name paths, and so do their column tags (T-8)."""
        for fqn in sorted([f for f in self.terms if f == old or f.startswith(old + ".")]):
            renamed = new + fqn[len(old):]
            raw = self.terms.pop(fqn)
            raw["fullyQualifiedName"] = renamed
            self.terms[renamed] = raw
            for table_raw in self.tables.values():
                for t in (table_raw.get("tags") or []) + [t for c in table_raw.get("columns") or [] for t in c.get("tags") or []]:
                    if t["tagFQN"] == fqn:
                        t["tagFQN"] = renamed

    def run(self, change_set: dict) -> None:
        for item in change_set["items"]:
            self.run_item(item)
