"""Tool logic: read OpenMetadata as the caller, apply the pure modules, return envelopes (standard library only).

Shared by the MCP server (the person's token) and ``glossary-certify`` (an admin token).
Data values (profiles, sample rows) the caller may not see become ``unknowns`` (BR-23);
other refusals are errors. Nothing here writes to OpenMetadata except ``delete_unused_term``
(BR-24, BR-32): a hard delete of a term nothing depends on, re-checked at the moment of the call.

Active focus (BR-7b, change request 2026-12-22): product-wide tools leave retired tables (EOL,
Obsolete) out, named in ``notes``, unless ``include_retired``; single-table tools always work and
note a retired table's lifecycle.
"""

from __future__ import annotations

from . import catalog, changes, evidence, rules, scoring
from .envelope import Collector, error
from .om_client import Client, OpenMetadataError, quote

TABLE_FIELDS = "columns,tags,certification,extension,owners"
TERM_FIELDS = "relatedTerms,extension,synonyms,parent,children"
ASSET_LIMIT = 1000
SERVICES = {"prod": "starrocks_prod", "uat": "starrocks_uat"}
MAX_LINEAGE_TABLES = 25
SAMPLE_NOTE = "profiles are computed by OpenMetadata on a sample of the rows, so distinct and unique counts are approximate"
ICEBERG_NOTE = "Iceberg metadata columns _file and _pos are not counted"


class Reader:
    """Reads with one client, caching within one tool call."""

    def __init__(self, client: Client, out: Collector) -> None:
        self.client, self.out = client, out
        self.tables: dict[str, dict | None] = {}
        self.terms: dict[str, dict | None] = {}
        self.profiles: dict[str, catalog.Profile | None] = {}

    def table(self, fqn: str) -> dict | None:
        if fqn not in self.tables:
            self.tables[fqn] = self.client.get_or_none(f"/v1/tables/name/{quote(fqn)}", fields=TABLE_FIELDS)
        return self.tables[fqn]

    def term(self, fqn: str) -> dict | None:
        if fqn not in self.terms:
            self.terms[fqn] = self.client.get_or_none(f"/v1/glossaryTerms/name/{quote(fqn)}", fields=TERM_FIELDS)
        return self.terms[fqn]

    def terms_of(self, raws: list[dict]) -> dict[str, catalog.Term]:
        """The terms the tables use, the terms they relate to by identifiedBy (GR-6)."""
        found = {}
        for raw in raws:
            table = catalog.table_from_json(raw)
            for fqn in {*table.entity_terms, *(t for c in table.columns for t in c.terms)}:
                term_raw = self.term(fqn)
                if term_raw is None:
                    self.out.unknown(f"term {fqn} could not be read")
                    continue
                term = catalog.term_from_json(term_raw)
                found[fqn] = term
                for other in term.related("identifiedBy"):
                    other_raw = self.term(other)
                    if other_raw is not None:
                        found[other] = catalog.term_from_json(other_raw)
        return found

    def term_raws(self, fqns) -> dict[str, dict]:
        return {f: r for f in sorted(set(fqns)) if f and (r := self.term(f)) is not None}

    def _values(self, what: str, fqn: str, call):
        try:
            return call()
        except OpenMetadataError as failure:
            if failure.status in (401, 403):
                self.out.unknown(f"no access to the {what} of {fqn}: your value role does not cover it")
                return None
            if failure.status == 404:
                self.out.unknown(f"no {what} for {fqn} yet")
                return None
            raise

    def profile(self, fqn: str) -> catalog.Profile | None:
        if fqn not in self.profiles:
            raw = self._values("profile", fqn, lambda: self.client.get(f"/v1/tables/{quote(fqn)}/tableProfile/latest", includeColumnProfile="true"))
            profile = catalog.profile_from_json(raw)
            if raw is not None and profile is None:
                self.out.unknown(f"no profile for {fqn} yet")
            if profile is not None and profile.sampled:
                self.out.note(SAMPLE_NOTE)
            self.profiles[fqn] = profile
        return self.profiles[fqn]

    def sample(self, raw: dict) -> catalog.Sample | None:
        data = self._values("sample rows", raw["fullyQualifiedName"], lambda: self.client.get(f"/v1/tables/{raw['id']}/sampleData"))
        return catalog.sample_from_json(data)

    def lineage(self, fqn: str, up: int, down: int) -> tuple[list[catalog.Edge], list[str]]:
        raw = self.client.get(f"/v1/lineage/table/name/{quote(fqn)}", upstreamDepth=up, downstreamDepth=down)
        tables = [n["fullyQualifiedName"] for n in raw.get("nodes") or [] if n.get("type", "table") == "table"]
        return catalog.edges_from_lineage(raw), tables

    def caller(self) -> catalog.Caller:
        return catalog.caller_from_json(self.client.get("/v1/users/loggedInUser", fields="teams"))

    def product_tables(self, product: str, environment: str) -> list[dict]:
        service = SERVICES.get(environment)
        if service is None:
            raise ValueError("environment is prod or uat")
        rows = self.client.list_all("/v1/tables", service=service, fields=TABLE_FIELDS)
        tables = [r for r in rows if f"LakehouseProduct.{product}" in {t.get("tagFQN") for t in r.get("tags") or []}]
        for row in tables:
            self.tables[row["fullyQualifiedName"]] = row
        return sorted(tables, key=lambda r: r["fullyQualifiedName"])


def run(client: Client, tool, *args) -> dict:
    out = Collector()
    try:
        return out.envelope(tool(Reader(client, out), *args))
    except OpenMetadataError as failure:
        if failure.status is None:
            return error("OpenMetadata is not reachable; is the OpenMetadata module running?", out.unknowns)
        if failure.status == 401:
            return error("OpenMetadata refused your sign-in (expired?); sign in again", out.unknowns)
        if failure.status == 403:
            return error(f"OpenMetadata refused reading {failure.path} for you", out.unknowns)
        return error(str(failure), out.unknowns)
    except LookupError as failure:
        return error(str(failure.args[0]) if failure.args else "not found", out.unknowns)
    except ValueError as failure:
        return error(str(failure), out.unknowns)


def _retired_note(reader: Reader, table: catalog.Table) -> None:
    if table.retired:
        reader.out.note(f"{table.fqn}: lifecycle {table.lifecycle}: not in focus (worked on because it was named)")


def _focus(reader: Reader, raws: list[dict], include_retired: bool) -> list[dict]:
    """BR-7b for product-wide tools: the raws in focus; the left-out retired tables go to notes."""
    tables = [catalog.table_from_json(raw) for raw in raws]
    kept, left = scoring.split_retired(tables, include_retired)
    if left:
        names = ", ".join(f"{t.fqn} ({t.lifecycle}{', certified: left as is' if t.certification == catalog.CERTIFIED else ''})" for t in left)
        reader.out.note(f"left out, retired: {names}; include_retired=true to include them")
    for table in kept:
        _retired_note(reader, table)
    wanted = {t.fqn for t in kept}
    return [raw for raw in raws if raw["fullyQualifiedName"] in wanted]


def _require_table(reader: Reader, fqn: str) -> dict:
    raw = reader.table(fqn)
    if raw is None:
        raise LookupError(f"table {fqn} not found or not visible to you")
    return raw


def _entity_check(reader: Reader, raw: dict, entity_fqn: str, terms: dict[str, catalog.Term]) -> rules.EntityCheck:
    entity_raw = reader.term(entity_fqn)
    if entity_raw is None:
        raise LookupError(f"term {entity_fqn} not found")
    entity = catalog.term_from_json(entity_raw)
    terms = {**terms, entity.fqn: entity}
    for other in entity.related("identifiedBy"):
        if (other_raw := reader.term(other)) is not None:
            terms[other] = catalog.term_from_json(other_raw)
    table = catalog.table_from_json(raw)
    edges, nodes = reader.lineage(table.fqn, 1, 0)
    upstream = [e for e in edges if e.to_table == table.fqn]
    upstream_profiles = {t: reader.profile(t) for t in {s for e in upstream for s in e.from_tables}}
    check = rules.check_entity(table, entity, terms, reader.profile(table.fqn), reader.sample(raw), upstream, upstream_profiles)
    for text in check.unknowns:
        reader.out.unknown(text)
    return check


# Tools -----------------------------------------------------------------------------------------
def table_overview(reader: Reader, fqn: str) -> dict:
    raw = _require_table(reader, fqn)
    table = catalog.table_from_json(raw)
    terms = reader.terms_of([raw])
    profile = reader.profile(table.fqn)
    edges, _ = reader.lineage(table.fqn, 1, 1)
    with_lineage = {e.to_column for e in edges} | {c for e in edges for c in e.from_columns}
    verdict = _entity_check(reader, raw, table.entity_terms[0], terms).verdict if len(table.entity_terms) == 1 else None
    score = scoring.score_table(table, terms, verdict)
    reader.out.note(ICEBERG_NOTE)
    _retired_note(reader, table)
    columns = []
    for column in table.columns:
        stats = profile.columns.get(column.name) if profile else None
        columns.append({"name": column.name, "type": column.data_type, "description": column.description, "state": column.state,
                        "term": column.term, "status": column.status, "counted": column.counted,
                        "has_lineage": f"{table.fqn}.{column.name}" in with_lineage,
                        "profile": None if stats is None else {"null_proportion": stats.null_proportion, "distinct": stats.distinct,
                                                               "min": stats.minimum, "max": stats.maximum}})
    return {"table": table.fqn, "version": table.version, "kind": table.kind, "product": table.product, "environment": table.environment,
            "entity_term": table.entity_terms[0] if table.entity_terms else None, "entity_check": verdict,
            "onboarding": {"layer": table.layer, "layer_proposal": rules.propose_layer(table), "lifecycle": table.lifecycle,
                           "description": table.description, "onboarded": table.onboarded, "missing": list(table.onboarding_missing),
                           "retired": table.retired},
            "columns": columns, "score": score.json()}


def validate_table(reader: Reader, fqn: str) -> dict:
    raw = _require_table(reader, fqn)
    table = catalog.table_from_json(raw)
    terms = reader.terms_of([raw])
    findings = rules.table_findings(table, terms)
    result: dict = {"table": table.fqn, "lifecycle": table.lifecycle, "findings": [f.json() for f in findings]}
    _retired_note(reader, table)
    if len(table.entity_terms) > 1:
        result["findings"].append(rules.Finding("GR-6", rules.BLOCK, table.fqn, (), "more than one entity term on the table").json())
    elif table.entity_terms:
        check = _entity_check(reader, raw, table.entity_terms[0], terms)
        result["entity_check"] = check.json()
        if check.verdict == "fails":
            result["findings"].append(rules.Finding("GR-6", rules.BLOCK, table.fqn, (), "; ".join(check.reasons)).json())
    rule_names = ("GR-3", "GR-4", "GR-5", "GR-6")
    result["rules"] = {r: "fail" if any(f["rule"] == r and f["severity"] == rules.BLOCK for f in result["findings"])
                       else "warn" if any(f["rule"] == r for f in result["findings"]) else "pass" for r in rule_names}
    reader.out.note(ICEBERG_NOTE)
    return result


def validate_product(reader: Reader, product: str, environment: str, include_retired: bool = False) -> dict:
    tables = []
    for raw in _focus(reader, reader.product_tables(product, environment), include_retired):
        tables.append(validate_table(reader, raw["fullyQualifiedName"]))
    failing = [t["table"] for t in tables if "fail" in t["rules"].values()]
    return {"product": product, "environment": environment, "tables": tables, "totals": {"tables": len(tables), "failing": len(failing)}}


def check_entity(reader: Reader, fqn: str, entity_term: str) -> dict:
    raw = _require_table(reader, fqn)
    _retired_note(reader, catalog.table_from_json(raw))
    return {"table": fqn, "entity_term": entity_term, **_entity_check(reader, raw, entity_term, reader.terms_of([raw])).json()}


def _column_profile(reader: Reader, column_fqn: str) -> tuple[catalog.ColumnProfile | None, str]:
    table_fqn, name = column_fqn.rsplit(".", 1)
    raw = _require_table(reader, table_fqn)
    column = catalog.table_from_json(raw).column(name)
    if column is None:
        raise LookupError(f"column {column_fqn} not found")
    profile = reader.profile(table_fqn)
    return (profile.columns.get(name) if profile else None), column.family


def compare_profiles(reader: Reader, column_a: str, column_b: str) -> dict:
    verdict = evidence.compare_profiles(*_column_profile(reader, column_a), *_column_profile(reader, column_b))
    for text in verdict.unknowns:
        reader.out.unknown(text)
    return {"upstream": column_a, "downstream": column_b, **verdict.json()}


def _target_table(candidate) -> str:
    return (candidate.to_column if candidate.direction == "down" else candidate.from_column).rsplit(".", 1)[0]


def propagation_candidates(reader: Reader, fqn: str, direction: str, depth: int, include_retired: bool = False) -> dict:
    if direction not in ("up", "down", "both"):
        raise ValueError("direction is up, down or both")
    depth = max(1, min(int(depth), 3))
    raw = _require_table(reader, fqn)
    start = catalog.table_from_json(raw)
    edges, nodes = reader.lineage(fqn, depth if direction != "down" else 0, depth if direction != "up" else 0)
    if len(nodes) > MAX_LINEAGE_TABLES:
        reader.out.note(f"lineage reaches {len(nodes)} tables; only the first {MAX_LINEAGE_TABLES} by name are read")
    tables = {}
    for node in sorted(set(nodes) | {fqn})[:MAX_LINEAGE_TABLES]:
        node_raw = reader.table(node)
        if node_raw is not None:
            tables[node] = catalog.table_from_json(node_raw)
    terms = reader.terms_of([reader.tables[t] for t in tables if reader.tables.get(t)])
    profiles = {t: reader.profile(t) for t in tables}
    candidates, multi = evidence.propagation(start, tables, edges, terms, profiles, direction, depth)
    _retired_note(reader, start)
    retired = {t for t, table in tables.items() if table.retired and t != start.fqn} if not include_retired else set()
    left = [c for c in candidates if c.in_product and _target_table(c) in retired]
    reached = sorted({_target_table(c) for c in left} | {m["column"].rsplit(".", 1)[0] for m in multi if m["column"].rsplit(".", 1)[0] in retired})
    if reached:
        reader.out.note(f"left out, retired targets: {', '.join(reached)}; include_retired=true to include them")
    candidates = [c for c in candidates if c not in left]
    retired_multi = [m for m in multi if m["column"].rsplit(".", 1)[0] in retired]
    multi = [m for m in multi if m not in retired_multi]
    for candidate in candidates:
        for text in candidate.verdict.unknowns:
            reader.out.unknown(f"{candidate.from_column} → {candidate.to_column}: {text}")
        if not candidate.in_product:
            reader.out.note(f"{candidate.to_column if candidate.direction == 'down' else candidate.from_column} is outside product {start.product}: reported only")
    return {"table": fqn, "direction": direction, "depth": depth,
            "candidates": [c.json() for c in candidates if c.in_product],
            "outside_product": [c.json() for c in candidates if not c.in_product],
            "retired_targets": [c.json() for c in left], "multi_source_columns": multi}


def _changed_terms(items: list[dict]) -> set[str]:
    names = set()
    for change in items:
        names |= changes.referenced_terms(change)
        if change.get("kind") == "move_term" and change.get("term") and change.get("parent"):
            names.add(f"{change['parent']}.{change['term'].rsplit('.', 1)[-1]}")  # BR-27: is the new name free?
    return names


def _impact(reader: Reader, fqn: str) -> catalog.TermImpact:
    """BR-25: the term's assets (every product and environment), read as the caller."""
    raw = reader.term(fqn)
    if raw is None:
        raise LookupError(f"term {fqn} not found or not visible to you")
    term = catalog.term_from_json(raw)
    assets = reader.client.get(f"/v1/glossaryTerms/{raw['id']}/assets", limit=ASSET_LIMIT)
    rows = assets.get("data") or []
    unreadable, others, table_names = [], [], set()
    total = (assets.get("paging") or {}).get("total")
    if isinstance(total, int) and total > len(rows):
        unreadable.append(f"{total - len(rows)} more asset(s) than one read returns")
    for row in rows:
        kind, name = row.get("type"), row.get("fullyQualifiedName") or ""
        if kind == "table":
            table_names.add(name)
        elif kind in ("tableColumn", "column"):
            table_names.add(name.rsplit(".", 1)[0])
        else:
            others.append(f"{kind} {name}")
    tables = []
    for name in sorted(table_names):
        try:
            table_raw = reader.table(name)
        except OpenMetadataError as failure:
            if failure.status not in (401, 403):
                raise
            table_raw = None
        if table_raw is None:
            unreadable.append(name)
        else:
            tables.append(catalog.table_from_json(table_raw))
    children = tuple(c.get("fullyQualifiedName", "") for c in raw.get("children") or [] if isinstance(c, dict))
    return catalog.term_impact(term, tables, reader.caller(), children, tuple(others), tuple(unreadable))


def term_impact(reader: Reader, fqn: str) -> dict:
    impact = _impact(reader, fqn)
    if impact.term.core_of:
        reader.out.note(f"{fqn} is a core term of product {impact.term.core_of}: only that product's owners change it (GR-2)")
    for name in impact.unreadable:
        reader.out.unknown(f"asset {name} could not be read: the term cannot be deleted while that is unknown")
    reader.out.note("columns of tables you do not own are reported, never written (GR-11); your uat tables follow through plan_copy_to_uat")
    return impact.json()


def delete_unused_term(reader: Reader, fqn: str, version: float) -> dict:
    """BR-32: the one write. Re-read the impact now; hard-delete only an unused term at the planned version."""
    impact = _impact(reader, fqn)
    reasons = list(impact.can_delete_reasons)
    if float(version) != impact.term.version:
        reasons.append(f"the term changed since the preview (version {impact.term.version}, planned {version}): plan again")
    core = rules.core_finding(impact.term, reader.caller())
    if core:
        reasons.append(core.message)
    if reasons:
        return {"term": fqn, "deleted": False, "why_not": reasons}
    reader.client.request("DELETE", f"/v1/glossaryTerms/{impact.term.id}", query={"hardDelete": "true", "recursive": "false"})
    return {"term": fqn, "deleted": True}


def _all_tables(reader: Reader) -> dict[str, dict]:
    found = {}
    for service in SERVICES.values():
        for row in reader.client.list_all("/v1/tables", service=service, fields=TABLE_FIELDS):
            found[row["fullyQualifiedName"]] = row
    return found


def _state(reader: Reader, items: list[dict]) -> changes.State:
    tables = {}
    for name in sorted({c["table"] for c in items if c.get("table")}):
        raw = reader.table(name)
        if raw is not None:
            tables[name] = raw
    term_raws = reader.term_raws(_changed_terms(items))
    impacts = {}
    for change in items:
        if change.get("kind") in ("replace_term", "split_term", "delete_term"):
            for name in (change.get("terms") or []) if change["kind"] == "replace_term" else [change.get("term")]:
                if name and name in term_raws and name not in impacts:
                    impacts[name] = _impact(reader, name)
                    for column in impacts[name].columns:
                        if column.own and column.environment == "prod" and (raw := reader.table(column.table)) is not None:
                            tables[column.table] = raw
    term_raws |= reader.term_raws(t for raw in tables.values() for t in catalog.table_from_json(raw).entity_terms)
    term_raws |= reader.term_raws(t for raw in tables.values() for c in catalog.table_from_json(raw).columns for t in c.terms)
    return changes.State(tables, term_raws, reader.caller(), impacts)


def plan_changes(reader: Reader, items: list[dict]) -> dict:
    if not isinstance(items, list) or not items:
        raise ValueError("changes is a non-empty list")
    state = _state(reader, items)
    for raw in state.tables.values():
        _retired_note(reader, catalog.table_from_json(raw))
    describing = [c for c in items if c.get("kind") == "update_term" and c.get("description") is not None]
    refresh = _all_tables(reader) if describing else None
    if describing:
        reader.out.note("the change set refreshes the descriptions of the columns mapped to the changed terms in your own tables (GR-4); other owners' tables are reported as conflicts")
    planned = changes.plan_changes(items, state, refresh)
    for text in planned["unknowns"]:
        reader.out.unknown(text)
    return planned["change_set"]


def plan_refresh_descriptions(reader: Reader, term: str, environment: str) -> dict:
    term_raw = reader.term(term)
    if term_raw is None:
        raise LookupError(f"term {term} not found")
    wanted = {"both": ("prod", "uat")}.get(environment, (environment,))
    if any(e not in SERVICES for e in wanted):
        raise ValueError("environment is prod, uat or both")
    items = []
    for name, raw in sorted(_all_tables(reader).items()):
        if not any(name.startswith(SERVICES[e] + ".") for e in wanted):
            continue
        table = catalog.table_from_json(raw)
        reader.tables[name] = raw
        description = catalog.term_from_json(term_raw).description
        for column in table.columns:
            if column.term == term and column.description != description:
                items.append({"kind": "map_column", "table": name, "column": column.name, "term": term})
    if not items:
        return {"items": [], "findings": [], "blocked": False, "digest": changes.digest([]), "message": "every mapped column already has the term's description"}
    return plan_changes(reader, items)


def plan_copy_to_uat(reader: Reader, table: str | None, product: str | None, include_retired: bool = False) -> dict:
    prod_tables = [_require_table(reader, table)] if table else _focus(reader, reader.product_tables(product or "", "prod"), include_retired)
    items = []
    for raw in prod_tables:
        prod = catalog.table_from_json(raw)
        target = changes.uat_fqn(prod.fqn)
        uat_raw = reader.table(target) if target else None
        if uat_raw is None:
            reader.out.unknown(f"{prod.fqn} has no uat table{f' {target}' if target else ''}")
            continue
        copied, missing = changes.copy_to_uat_changes(prod, catalog.table_from_json(uat_raw))
        items += copied
        for text in missing:
            reader.out.unknown(text)
    if not items:
        return {"items": [], "findings": [], "blocked": False, "digest": changes.digest([]), "message": "nothing to copy"}
    return plan_changes(reader, items)


def verify_changes(reader: Reader, change_set: dict) -> dict:
    items = change_set.get("items") or []
    tables = {i["target"]: reader.table(i["target"]) for i in items if i["kind"] == "table"}
    terms = {i["target"]: (reader.client.get_or_none(f"/v1/glossaryTerms/{i['term_id']}") if i.get("term_id") else reader.term(i["target"]))
             for i in items if i["kind"] != "table"}
    return changes.verify_changes(change_set, {k: v for k, v in tables.items() if v}, {k: v for k, v in terms.items() if v})


def _scores(reader: Reader, product: str, environment: str, include_retired: bool = False) -> list[scoring.TableScore]:
    raws = _focus(reader, reader.product_tables(product, environment), include_retired)
    terms = reader.terms_of(raws)
    scores = []
    for raw in raws:
        table = catalog.table_from_json(raw)
        verdict = _entity_check(reader, raw, table.entity_terms[0], terms).verdict if len(table.entity_terms) == 1 else None
        scores.append(scoring.score_table(table, terms, verdict))
    reader.out.note(ICEBERG_NOTE)
    return scores


def score(reader: Reader, product: str, environment: str, include_retired: bool = False) -> dict:
    scores = _scores(reader, product, environment, include_retired)
    return {"product": product, "environment": environment, "tables": [s.json() for s in scores], "totals": scoring.totals(scores)}


def work_queue(reader: Reader, product: str, environment: str, limit: int, include_retired: bool = False) -> dict:
    scores = _scores(reader, product, environment, include_retired)
    one_step: dict[str, int] = {}
    for s in scores:
        if s.eligible or not s.onboarded:  # a table to onboard gets only its onboard item (BR-21)
            continue
        table = catalog.table_from_json(reader.tables[s.table])  # type: ignore[arg-type]
        edges, nodes = reader.lineage(s.table, 1, 1)
        mapped = set()
        for node in nodes:
            if (node_raw := reader.table(node)) is not None:
                node_table = catalog.table_from_json(node_raw)
                mapped |= {f"{node}.{c.name}" for c in node_table.columns if c.state == "mapped"}
        count = 0
        for column in table.columns:
            if not column.counted or column.state != "unmapped":
                continue
            fqn = f"{s.table}.{column.name}"
            for edge in edges:
                touching = (edge.to_column == fqn and any(c in mapped for c in edge.from_columns)) or \
                           (fqn in edge.from_columns and edge.to_column in mapped)
                if touching and evidence.edge_verdict(edge, (None, "other"), (None, "other")).verdict == evidence.SAME:
                    count += 1
                    break
        one_step[s.table] = count
    return {"product": product, "environment": environment, "queue": scoring.queue(scores, one_step, limit)}


def whoami(client: Client) -> catalog.Caller:
    return catalog.caller_from_json(client.get("/v1/users/loggedInUser", fields="teams"))
