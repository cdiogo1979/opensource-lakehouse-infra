"""Change sets: proposed changes -> the exact OpenMetadata MCP calls, checked before they are offered
(BR-13 to BR-18; pure, standard library only).

The agent runs the items in order through OpenMetadata's MCP server (``create_entity``,
``patch_entity``; schemas in tests/glossary_mcp/fixtures/openmetadata-mcp-tools.json) once the
owner approved the preview, then calls ``verify_changes``. glossary-mcp itself writes only one
thing: a delete item names glossary-mcp's ``delete_unused_term`` (BR-24, BR-32), because OpenMetadata's
MCP server has no delete and OpenMetadata's own delete drops the column tags of a term in use (T-8).

Glossary management (GR-11, change request 2026-12-22): ``move_term``, ``replace_term`` (also combine),
``split_term``, ``delete_term`` and ``unrelate_terms`` plan the glossary change together with the moves
of the caller's own prod columns; other owners' columns are ``other_owner`` conflicts, never written.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from dataclasses import dataclass, field

from .catalog import NOT_RELEVANT, NOT_RELEVANT_PREFIX, OBSOLETE, LAYER_CLASSIFICATION, LAYERS, LIFECYCLE_CLASSIFICATION, LIFECYCLES, \
    Caller, Label, Table, Term, TermImpact, table_from_json, term_from_json
from .rules import BLOCK, WARN, Finding, core_finding, table_findings

TERM_TYPES = ("entity", "identifier", "attribute", "code", "measure", "metric", "technical")
AGGREGATIONS = ("sum", "average", "min", "max", "count", "countDistinct", "none")
RELATION_TYPES = ("identifies", "identifiedBy", "measureOf", "hasMeasure", "replacedBy", "replaces", "calculatedFrom",
                  "usedToCalculate", "relatedTo", "synonym", "antonym", "broader", "narrower", "partOf", "hasPart", "seeAlso")
REQUIRED_RELATION = {"identifier": "identifies", "measure": "measureOf", "metric": "calculatedFrom"}
EXTENSION_FIELDS = {"term_type": "termType", "core_of": "coreOf", "default_aggregation": "defaultAggregation",
                    "formula": "formula", "allowed_values": "allowedValues"}
ENUM_FIELDS = ("termType", "coreOf", "defaultAggregation")
STATUSES = {"NotRelevant": NOT_RELEVANT, "Obsolete": OBSOLETE}
SHORT_DESCRIPTION = 600  # characters; longer gives a warn finding (unit 2 CR-Q4)
TABLE_KINDS = ("set_table_entity", "set_table_layer", "set_table_lifecycle", "set_table_description")
MANAGEMENT_KINDS = ("move_term", "replace_term", "split_term", "delete_term", "unrelate_terms")  # GR-11
NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 _&()'-]*$")  # no dots: a dot splits an FQN


@dataclass
class State:
    """What the planner reads: raw table and term JSON by FQN, and the caller."""

    tables: dict[str, dict]
    term_raw: dict[str, dict]
    caller: Caller
    impacts: dict[str, TermImpact] = field(default_factory=dict)  # GR-11: by term FQN, for the management kinds
    terms: dict[str, Term] = field(init=False)

    def __post_init__(self) -> None:
        self.terms = {fqn: term_from_json(raw) for fqn, raw in self.term_raw.items()}


# JSON patch (the subset OpenMetadata's patches here use) ---------------------------------------
def _pointer(path: str) -> list[str]:
    return [p.replace("~1", "/").replace("~0", "~") for p in path.lstrip("/").split("/")]


def apply_ops(document: dict, ops: list[dict]) -> dict:
    """RFC 6902 ``add``, ``replace`` and ``remove`` on a copy (for planning checks and tests)."""
    doc = copy.deepcopy(document)
    for op in ops:
        *parents, last = _pointer(op["path"])
        node = doc
        for part in parents:
            node = node[int(part)] if isinstance(node, list) else node.setdefault(part, {})
        if isinstance(node, list):
            if op["op"] == "remove":
                node.pop(int(last))
            elif last == "-":
                node.append(copy.deepcopy(op["value"]))
            elif op["op"] == "add":
                node.insert(int(last), copy.deepcopy(op["value"]))
            else:
                node[int(last)] = copy.deepcopy(op["value"])
        elif op["op"] == "remove":
            node.pop(last, None)
        else:
            node[last] = copy.deepcopy(op["value"])
    return doc


# Summaries compared by verify_changes ----------------------------------------------------------
def column_summary(table: Table, name: str) -> dict | None:
    column = table.column(name)
    if column is None:
        return None
    return {"terms": list(column.terms), "status": column.status, "description": column.description}


def table_summary(table: Table, columns: list[str], table_level: bool) -> dict:
    summary: dict = {"columns": {name: column_summary(table, name) for name in columns}}
    if table_level:
        summary["entity_terms"] = list(table.entity_terms)
        summary["layer"] = table.layer
        summary["lifecycle"] = table.lifecycle
        summary["description"] = table.description
    return summary


def term_summary(raw: dict | None, fields: list[str]) -> dict | None:
    if raw is None:
        return None
    term = term_from_json(raw)
    values = {"description": term.description, "status": term.status, "relations": sorted(map(list, term.relations)),
              "displayName": raw.get("displayName"), "synonyms": sorted(raw.get("synonyms") or []),
              "extension": raw.get("extension") or {}}
    return {f: values[f] for f in fields}


# Planning --------------------------------------------------------------------------------------
@dataclass
class _TablePlan:
    raw: dict
    columns: dict[str, dict] = field(default_factory=dict)  # name -> {"terms": [...], "status": fqn|None, "description": str|None}
    entity_terms: list[str] | None = None
    layer: str | None = None
    lifecycle: str | None = None
    description: str | None = None
    sources: list[int] = field(default_factory=list)


def _finding(severity: str, target: str, message: str, rule: str = "change") -> Finding:
    return Finding(rule, severity, target, (), message)


def term_fqn(change: dict) -> str:
    return f"{change['parent']}.{change['name']}" if change.get("parent") else f"{change['glossary']}.{change['name']}"


def _check_create(change: dict, state: State, new_terms: set[str]) -> list[Finding]:
    """BR-13."""
    found, target = [], change.get("name") or "?"
    for key in ("glossary", "name", "description", "term_type"):
        if not change.get(key):
            found.append(_finding(BLOCK, target, f"create_term needs {key}", "GR-1"))
    if found:
        return found
    if not NAME.match(change["name"]):
        found.append(_finding(BLOCK, target, "a term name has letters, digits, spaces, _ & ( ) ' - and no dots", "GR-1"))
    if change["term_type"] not in TERM_TYPES:
        found.append(_finding(BLOCK, target, f"term_type is one of {', '.join(TERM_TYPES)}", "GR-1"))
    fqn = term_fqn(change)
    if fqn in state.terms:
        found.append(_finding(BLOCK, fqn, "a term with this name exists; change it with update_term", "GR-1"))
    if change.get("parent") and change["parent"] not in state.terms and change["parent"] not in new_terms:
        found.append(_finding(BLOCK, fqn, f"parent {change['parent']} not found", "GR-1"))
    kinds = {r.get("type") for r in change.get("relations") or []}
    required = REQUIRED_RELATION.get(change["term_type"])
    if required and required not in kinds:
        found.append(_finding(BLOCK, fqn, f"a {change['term_type']} term needs a {required} relation", "GR-1"))
    if change["term_type"] == "measure" and change.get("default_aggregation") not in AGGREGATIONS:
        found.append(_finding(BLOCK, fqn, f"a measure needs default_aggregation, one of {', '.join(AGGREGATIONS)}", "GR-1"))
    if change["term_type"] == "metric" and not change.get("formula"):
        found.append(_finding(BLOCK, fqn, "a metric needs a formula over term names", "GR-1"))
    if change["term_type"] == "code" and not change.get("allowed_values"):
        found.append(_finding(BLOCK, fqn, "a code term needs allowed_values, one `code: meaning` per line", "GR-1"))
    return found


def _relation_value(kind: str, other: Term) -> dict:
    return {"relationType": kind, "term": {"id": other.id, "type": "glossaryTerm"}}


def _relation_ops(fqn: str, relations: list[dict], state: State, current: tuple = ()) -> tuple[list[dict], list[Finding]]:
    ops, found = [], []
    for relation in relations:
        kind, other_fqn = relation.get("type"), relation.get("term")
        if kind not in RELATION_TYPES:
            found.append(_finding(BLOCK, fqn, f"relation type {kind} is not one of {', '.join(RELATION_TYPES)}", "GR-1"))
            continue
        other = state.terms.get(other_fqn or "")
        if other is None:
            found.append(_finding(BLOCK, fqn, f"related term {other_fqn} not found; relate to a term created in this set in a second change set", "GR-1"))
            continue
        if (kind, other.fqn) in current:
            continue
        ops.append({"op": "add", "path": "/relatedTerms/-", "value": _relation_value(kind, other)})
    return ops, found


def _extension(change: dict, base: dict | None = None) -> dict:
    extension = dict(base or {})
    for key, name in EXTENSION_FIELDS.items():
        if change.get(key) is not None:
            extension[name] = [change[key]] if name in ENUM_FIELDS else change[key]
    return extension


def referenced_terms(change: dict) -> set[str]:
    """Every term FQN a change names."""
    names = {change[k] for k in ("term", "other", "parent", "by") if isinstance(change.get(k), str) and change.get(k)}
    for key in ("replaced_by", "terms", "into"):
        names |= {t for t in change.get(key) or [] if isinstance(t, str)}
    names |= {r.get("term") for r in change.get("relations") or [] if isinstance(r, dict) and r.get("term")}
    names |= {a.get("term") for a in change.get("assignments") or [] if isinstance(a, dict) and a.get("term")}
    return names


def _conflict(severity: str, target: str, kind: str, message: str) -> Finding:
    return _finding(severity, target, f"conflict {kind}: {message}", "GR-11")


def _other_owner_findings(impact: TermImpact) -> list[Finding]:
    """BR-26: columns of tables the caller does not own are reported, not written."""
    found, by_table = [], {}
    for column in impact.columns:
        if not column.own:
            by_table.setdefault(column.table, (column.owners, []))[1].append(column.column or "(entity term of the table)")
    for table, (owners, columns) in sorted(by_table.items()):
        found.append(_conflict(WARN, table, "other_owner", f"{', '.join(columns)} on {impact.term.fqn}; not written; owners to contact: "
                                                          f"{', '.join(owners) or 'none set'}; the old term stays deprecated until they remap"))
    return found


def _expand(changes: list[dict], state: State, new_terms: set[str]) -> tuple[list[dict], list[dict], list[dict], list[Finding], list[str]]:
    """GR-11 kinds -> the base changes they imply, plus move and delete items (BR-27 to BR-32)."""
    expanded, moves, deletes, found, unknowns = [], [], [], [], []
    uat_note = False
    for index, change in enumerate(changes):
        kind = change.get("kind")
        if kind not in MANAGEMENT_KINDS:
            expanded.append({**change, "_from": index})
            continue
        fqn = change.get("term", "") if kind != "replace_term" else ""
        if kind == "unrelate_terms":
            term = state.terms.get(fqn)
            if term is None:
                found.append(_finding(BLOCK, fqn or "?", "term not found or not visible to you", "GR-1"))
                continue
            core = core_finding(term, state.caller)
            if core:
                found.append(core)
                continue
            raw = state.term_raw.get(fqn, {})
            related = [r for r in raw.get("relatedTerms") or [] if isinstance(r, dict)]
            wanted = (change.get("type"), change.get("other"))
            positions = [i for i, r in enumerate(related) if ((r.get("relationType") or "relatedTo"), (r.get("term") or {}).get("fullyQualifiedName")) == wanted]
            if not positions:
                unknowns.append(f"unrelate_terms on {fqn}: no relation {wanted[0]} {wanted[1]}")
                continue
            ops = [{"op": "remove", "path": f"/relatedTerms/{i}"} for i in sorted(positions, reverse=True)]
            before = sorted(map(list, term.relations))
            after = sorted(r for r in before if tuple(r) != wanted)
            moves.append({"kind": "unrelate_terms", "target": fqn, "target_version": term.version, "before": {"relations": before},
                          "after": {"relations": after}, "tool": "patch_entity",
                          "arguments": {"entityType": "glossaryTerm", "fqn": fqn, "patch": json.dumps(ops)}, "changes": [index]})
            continue
        if kind == "move_term":
            term, parent = state.terms.get(fqn), change.get("parent") or ""
            if term is None:
                found.append(_finding(BLOCK, fqn or "?", "term not found or not visible to you", "GR-1"))
                continue
            core = core_finding(term, state.caller)
            if core:
                found.append(core)
                continue
            if parent.split(".", 1)[0] != term.glossary:
                found.append(_finding(BLOCK, fqn, f"a term moves only within its glossary {term.glossary} (GR-11)", "GR-11"))
                continue
            if parent == fqn or parent.startswith(fqn + "."):
                found.append(_finding(BLOCK, fqn, "a term cannot move under itself or one of its children", "GR-11"))
                continue
            top = "." not in parent
            if not top and parent not in state.terms:
                found.append(_finding(BLOCK, fqn, f"parent {parent} not found (create it first, in its own change set)", "GR-11"))
                continue
            if parent == term.parent:
                unknowns.append(f"move_term on {fqn}: already under {parent}")
                continue
            target = f"{parent}.{term.name}"
            if target in state.terms:
                found.append(_finding(BLOCK, fqn, f"{parent} already has a term named {term.name}", "GR-11"))
                continue
            others = [c for i, c in enumerate(changes) if i != index and any(n == fqn or n.startswith(fqn + ".") for n in referenced_terms(c))]
            if others:
                found.append(_finding(BLOCK, fqn, "plan the move on its own: other changes in this set name the term or its children", "GR-11"))
                continue
            value = {"id": state.terms[parent].id, "type": "glossaryTerm"} if not top else None
            ops = [{"op": "remove", "path": "/parent"}] if top else [{"op": "add", "path": "/parent", "value": value}]
            moves.append({"kind": "move_term", "target": fqn, "term_id": term.id, "target_version": term.version,
                          "before": {"fqn": fqn}, "after": {"fqn": target}, "tool": "patch_entity",
                          "arguments": {"entityType": "glossaryTerm", "fqn": fqn, "patch": json.dumps(ops)}, "changes": [index]})
            continue
        if kind == "delete_term":
            term, impact = state.terms.get(fqn), state.impacts.get(fqn)
            if term is None or impact is None:
                found.append(_finding(BLOCK, fqn or "?", "term not found or not visible to you", "GR-1"))
                continue
            core = core_finding(term, state.caller)
            if core:
                found.append(core)
                continue
            if not impact.can_delete:
                for reason in impact.can_delete_reasons:
                    found.append(_conflict(BLOCK, fqn, "dangling_relation" if reason.startswith("dangling_relation") else "in_use",
                                           f"{reason}; replace or deprecate it instead (replace_term), or clear it first"))
                continue
            deletes.append({"kind": "delete_term", "target": fqn, "term_id": term.id, "target_version": term.version,
                            "before": {"exists": True}, "after": {"exists": False}, "tool": "delete_unused_term",
                            "arguments": {"term": fqn, "version": term.version}, "changes": [index]})
            continue
        # replace_term (also combine) and split_term
        olds = list(change.get("terms") or []) if kind == "replace_term" else [fqn]
        targets = [change.get("by")] if kind == "replace_term" else list(change.get("into") or [])
        problem = False
        if not olds or not all(targets):
            found.append(_finding(BLOCK, fqn or "?", "replace_term needs terms and by" if kind == "replace_term" else "split_term needs term and into", "GR-11"))
            continue
        if kind == "split_term" and len(targets) < 2:
            found.append(_finding(BLOCK, fqn, "a split needs two or more new terms; one is replace_term", "GR-11"))
            continue
        for new in targets:
            if new in olds:
                found.append(_finding(BLOCK, new, "a term cannot replace itself", "GR-11"))
                problem = True
            elif new not in state.terms:
                found.append(_finding(BLOCK, new, "create the new term first (its own change set), then plan this change" if new in new_terms
                                      else "term not found or not visible to you", "GR-11"))
                problem = True
        for old in olds:
            term = state.terms.get(old)
            if term is None or old not in state.impacts:
                found.append(_finding(BLOCK, old, "term not found or not visible to you", "GR-1"))
                problem = True
                continue
            core = core_finding(term, state.caller)
            if core:
                found.append(core)
                problem = True
        if problem:
            continue
        assignments = {}
        if kind == "split_term":
            for a in change.get("assignments") or []:
                assignments[(a.get("table"), a.get("column"))] = a
        for old in olds:
            impact = state.impacts[old]
            expanded.append({"kind": "deprecate_term", "term": old, "replaced_by": targets, "_from": index, "_moves": True})
            found += _other_owner_findings(impact)
            if any(c.own and c.environment != "prod" for c in impact.columns):
                uat_note = True
            for column in impact.own_columns("prod"):
                if column.column is None:
                    if kind == "replace_term":
                        expanded.append({"kind": "set_table_entity", "table": column.table, "term": targets[0], "_from": index})
                    else:
                        found.append(_conflict(BLOCK, column.table, "unassigned", f"the table's entity term is {old}; set it with set_table_entity first"))
                    continue
                if kind == "replace_term":
                    expanded.append({"kind": "map_column", "table": column.table, "column": column.column, "term": targets[0], "_from": index})
                    continue
                choice = assignments.pop((column.table, column.column), None)
                if choice is None:
                    found.append(_conflict(BLOCK, column.table, "unassigned", f"{column.column} needs one of {', '.join(targets)} or not relevant (with a reason)"))
                elif choice.get("term"):
                    if choice["term"] not in targets:
                        found.append(_conflict(BLOCK, column.table, "unassigned", f"{column.column}: {choice['term']} is not one of the new terms"))
                    else:
                        expanded.append({"kind": "map_column", "table": column.table, "column": column.column, "term": choice["term"], "_from": index})
                elif choice.get("status") == "NotRelevant":
                    expanded.append({"kind": "set_column_status", "table": column.table, "column": column.column, "status": "NotRelevant",
                                     "reason": choice.get("reason"), "_from": index})
                else:
                    found.append(_conflict(BLOCK, column.table, "unassigned", f"{column.column}: give a term of into or status NotRelevant with a reason"))
        for (table, column), _ in sorted(assignments.items(), key=lambda kv: (str(kv[0][0]), str(kv[0][1]))):
            found.append(_finding(BLOCK, str(table), f"{column} is not one of your prod columns on {fqn}", "GR-11"))
    if uat_note:
        unknowns.append("your uat tables keep the old term until the uat copy: run plan_copy_to_uat for them after the apply")
    return expanded, moves, deletes, found, unknowns


def plan_changes(changes: list[dict], state: State, refresh_tables: dict[str, dict] | None = None) -> dict:
    """The change set for ``changes`` (BR-13 to BR-17). ``refresh_tables``: tables to refresh when a term's description changes."""
    findings: list[Finding] = []
    unknowns: list[str] = []
    term_items: list[dict] = []
    tables: dict[str, _TablePlan] = {}
    new_terms = {term_fqn(c) for c in changes if c.get("kind") == "create_term" and c.get("glossary") and c.get("name")}
    new_descriptions: dict[str, str] = {}
    changes, move_items, delete_items, expanded_findings, expanded_unknowns = _expand(changes, state, new_terms)
    findings += expanded_findings
    unknowns += expanded_unknowns

    def table_plan(fqn: str, index: int) -> _TablePlan | None:
        if fqn not in state.tables:
            findings.append(_finding(BLOCK, fqn, "table not found or not visible to you"))
            return None
        plan = tables.setdefault(fqn, _TablePlan(state.tables[fqn]))
        plan.sources.append(index)
        return plan

    for position, change in enumerate(changes):
        index = change.get("_from", position)
        kind = change.get("kind")
        if kind == "create_term":
            problems = _check_create(change, state, new_terms)
            findings += problems
            if problems:
                continue
            fqn = term_fqn(change)
            attributes: dict = {"glossary": {"type": "glossary", "fullyQualifiedName": change["glossary"]}}
            if change.get("synonyms"):
                attributes["synonyms"] = list(change["synonyms"])
            if change.get("parent"):
                attributes["parent"] = {"type": "glossaryTerm", "fullyQualifiedName": change["parent"]}
            arguments = {"entityType": "glossaryTerm", "name": change["name"], "description": change["description"],
                         "attributes": attributes, "extension": _extension(change)}
            if change.get("display_name"):
                arguments["displayName"] = change["display_name"]
            term_items.append({"kind": "create_term", "target": fqn, "target_version": None, "before": None,
                               "after": {"description": change["description"]},
                               "tool": "create_entity", "arguments": arguments, "changes": [index]})
            ops, problems = _relation_ops(fqn, change.get("relations") or [], state)
            findings += problems
            if ops:
                relations = sorted([op["value"]["relationType"], r["term"]] for op, r in zip(ops, change["relations"]))
                term_items.append({"kind": "relate_terms", "target": fqn, "target_version": None,
                                   "before": {"relations": []}, "after": {"relations": relations},
                                   "tool": "patch_entity", "arguments": {"entityType": "glossaryTerm", "fqn": fqn, "patch": json.dumps(ops)},
                                   "changes": [index]})
            new_descriptions[fqn] = change["description"]
        elif kind in ("update_term", "relate_terms", "deprecate_term"):
            fqn = change.get("term", "")
            term = state.terms.get(fqn)
            if term is None:
                findings.append(_finding(BLOCK, fqn or "?", "term not found or not visible to you", "GR-1"))
                continue
            core = core_finding(term, state.caller)
            if core:
                findings.append(core)
                continue
            raw = state.term_raw.get(fqn, {})
            ops, fields = [], []
            if kind == "update_term":
                if change.get("description") is not None and change["description"] != term.description:
                    ops.append({"op": "add", "path": "/description", "value": change["description"]})
                    fields.append("description")
                    new_descriptions[fqn] = change["description"]
                if change.get("display_name") is not None:
                    ops.append({"op": "add", "path": "/displayName", "value": change["display_name"]})
                    fields.append("displayName")
                if change.get("synonyms") is not None:
                    ops.append({"op": "add", "path": "/synonyms", "value": list(change["synonyms"])})
                    fields.append("synonyms")
                extension = _extension(change, raw.get("extension"))
                if extension != (raw.get("extension") or {}):
                    if change.get("term_type") and change["term_type"] not in TERM_TYPES:
                        findings.append(_finding(BLOCK, fqn, f"term_type is one of {', '.join(TERM_TYPES)}", "GR-1"))
                        continue
                    ops.append({"op": "add", "path": "/extension", "value": extension})
                    fields.append("extension")
            else:
                if kind == "relate_terms" and change.get("type") == "replacedBy":
                    findings.append(_finding(BLOCK, fqn, "a replacedBy relation deprecates the term: use deprecate_term "
                                             "(or replace_term to move its columns too)", "GR-1"))
                    continue
                relations = [{"type": change.get("type"), "term": change.get("other")}] if kind == "relate_terms" else \
                    [{"type": "replacedBy", "term": t} for t in change.get("replaced_by") or []]
                if kind == "deprecate_term":
                    if not relations:
                        findings.append(_finding(BLOCK, fqn, "deprecate_term needs replaced_by (one or more terms)", "GR-1"))
                        continue
                    # No status op: OpenMetadata lets only its approval workflow set the status (403 for owners).
                    # The workflow deprecates a term once it has a replacedBy relation (setup SR-10, trial T-9).
                    unknowns.append(f"deprecate_term on {fqn}: OpenMetadata's approval workflow sets it to Deprecated "
                                    "a few seconds after the replacedBy relation is saved")
                    using = [t for t, raw_table in state.tables.items()
                             if any(c.term == fqn for c in table_from_json(raw_table).columns)]
                    if using and not change.get("_moves"):
                        findings.append(_finding(WARN, fqn, f"{len(using)} table(s) still map columns to it; map them to the replacement", "GR-1"))
                relation_ops, problems = _relation_ops(fqn, relations, state, term.relations)
                findings += problems
                if problems:
                    continue
                ops += relation_ops
                fields.append("relations")
            if not ops:
                unknowns.append(f"{kind} on {fqn}: nothing to change")
                continue
            after_raw = apply_ops(raw, [o for o in ops if o["path"] != "/relatedTerms/-"])
            after = term_summary(after_raw, fields) or {}
            if "relations" in fields:
                added = [[o["value"]["relationType"], next(t.fqn for t in state.terms.values() if t.id == o["value"]["term"]["id"])]
                         for o in ops if o["path"] == "/relatedTerms/-"]
                after["relations"] = sorted(map(list, term.relations)) + sorted(added)
                after["relations"].sort()
            term_items.append({"kind": kind, "target": fqn, "target_version": term.version, "before": term_summary(raw, fields),
                               "after": after, "tool": "patch_entity",
                               "arguments": {"entityType": "glossaryTerm", "fqn": fqn, "patch": json.dumps(ops)}, "changes": [index]})
        elif kind in ("map_column", "unmap_column", "set_column_status"):
            plan = table_plan(change.get("table", ""), index)
            if plan is None:
                continue
            table = table_from_json(plan.raw)
            column = table.column(change.get("column", ""))
            if column is None:
                findings.append(_finding(BLOCK, table.fqn, f"column {change.get('column')} not found"))
                continue
            current = plan.columns.get(column.name, {}).get("labels", list(column.tags))
            other = [t for t in current if t.source != "Glossary" and t.fqn not in (NOT_RELEVANT, OBSOLETE)]
            if kind == "map_column":
                term_name = change.get("term", "")
                if term_name not in state.terms and term_name not in new_terms:
                    findings.append(_finding(BLOCK, table.fqn, f"term {term_name} not found", "GR-3"))
                    continue
                description = state.terms[term_name].description if term_name in state.terms else new_descriptions.get(term_name, "")
                plan.columns[column.name] = {"labels": other + [Label(term_name, "Glossary")], "description": description}
            elif kind == "unmap_column":
                plan.columns[column.name] = {"labels": other, "description": None}
            else:
                status = STATUSES.get(change.get("status", ""))
                if status is None:
                    findings.append(_finding(BLOCK, table.fqn, "status is NotRelevant or Obsolete", "GR-3"))
                    continue
                if status == NOT_RELEVANT:
                    reason = (change.get("reason") or "").strip()
                    if not reason:
                        findings.append(_finding(BLOCK, table.fqn, f"a not-relevant column needs a reason ({column.name})", "GR-3"))
                        continue
                    plan.columns[column.name] = {"labels": other + [Label(status, "Classification")], "description": f"{NOT_RELEVANT_PREFIX} {reason}"}
                else:  # obsolete keeps its term and description (GR-5 exception)
                    keep = [t for t in current if t.source == "Glossary"]
                    description = plan.columns.get(column.name, {}).get("description", column.description)
                    plan.columns[column.name] = {"labels": other + keep + [Label(status, "Classification")], "description": description}
        elif kind in TABLE_KINDS:
            plan = table_plan(change.get("table", ""), index)
            if plan is None:
                continue
            if kind == "set_table_entity":
                term_name = change.get("term")
                if term_name and term_name not in state.terms:
                    findings.append(_finding(BLOCK, plan.raw["fullyQualifiedName"], f"term {term_name} not found", "GR-6"))
                    continue
                if term_name and state.terms[term_name].term_type not in (None, "entity"):
                    findings.append(_finding(BLOCK, plan.raw["fullyQualifiedName"], f"{term_name} is not an entity term", "GR-6"))
                    continue
                plan.entity_terms = [term_name] if term_name else []
            elif kind == "set_table_layer":
                layer = change.get("layer")
                if layer not in LAYERS:
                    findings.append(_finding(BLOCK, plan.raw["fullyQualifiedName"], f"layer is one of {', '.join(LAYERS)}", "GR-9"))
                    continue
                plan.layer = layer
            elif kind == "set_table_lifecycle":
                lifecycle = change.get("lifecycle")
                if lifecycle not in LIFECYCLES:
                    findings.append(_finding(BLOCK, plan.raw["fullyQualifiedName"], f"lifecycle is one of {', '.join(LIFECYCLES)}", "GR-9"))
                    continue
                plan.lifecycle = lifecycle
            else:
                text = (change.get("description") or "").strip()
                if not text:
                    findings.append(_finding(BLOCK, plan.raw["fullyQualifiedName"], "a table description is not blank: the table's content and purpose", "GR-9"))
                    continue
                if len(text) > SHORT_DESCRIPTION:
                    findings.append(_finding(WARN, plan.raw["fullyQualifiedName"],
                                             f"the description has {len(text)} characters; it is meant to be short (enhance it later)", "GR-9"))
                plan.description = text
        else:
            findings.append(_finding(BLOCK, "?", f"unknown change kind {kind!r}"))

    # Descriptions follow terms (BR-15): refresh columns of terms whose description changes.
    for fqn, description in new_descriptions.items():
        for table_fqn, raw in sorted((refresh_tables or {}).items()):
            table = table_from_json(raw)
            stale = [c for c in table.columns if c.term == fqn and c.description != description]
            if not stale:
                continue
            if not state.caller.owns_table(table):  # BR-26: reported, not written
                findings.append(_conflict(WARN, table_fqn, "other_owner", f"{', '.join(c.name for c in stale)} keep the old description of {fqn}; "
                                                                         f"owners to contact: {', '.join(table.owners) or 'none set'}"))
                continue
            for column in stale:
                plan = tables.setdefault(table_fqn, _TablePlan(raw))
                plan.columns.setdefault(column.name, {"labels": list(column.tags), "description": description})

    table_items = []
    for fqn, plan in sorted(tables.items()):
        item, problems = _table_item(fqn, plan, state)
        findings += problems
        if item:
            table_items.append(item)
    items = term_items + move_items + table_items + delete_items
    block = [f for f in findings if f.severity == BLOCK]
    if block:
        items = []
    change_set = {"items": items, "findings": [f.json() for f in findings], "blocked": bool(block)}
    change_set["digest"] = digest(items)
    return {"change_set": change_set, "unknowns": unknowns}


def _table_item(fqn: str, plan: _TablePlan, state: State) -> tuple[dict | None, list[Finding]]:
    raw = plan.raw
    table = table_from_json(raw)
    ops = []
    for name, wanted in plan.columns.items():
        column = table.column(name)
        index = column.index  # type: ignore[union-attr]
        ops.append({"op": "add", "path": f"/columns/{index}/tags", "value": [label.json() for label in wanted["labels"]]})
        if wanted["description"] is None:
            if raw["columns"][index].get("description"):
                ops.append({"op": "remove", "path": f"/columns/{index}/description"})
        else:
            ops.append({"op": "add", "path": f"/columns/{index}/description", "value": wanted["description"]})
    table_level = any(v is not None for v in (plan.entity_terms, plan.layer, plan.lifecycle, plan.description))
    if table_level:
        if any(v is not None for v in (plan.entity_terms, plan.layer, plan.lifecycle)):
            ours = (LAYER_CLASSIFICATION + ".", LIFECYCLE_CLASSIFICATION + ".")
            tags = [t for t in table.tags if t.source != "Glossary" and not t.fqn.startswith(ours)]
            entity = plan.entity_terms if plan.entity_terms is not None else list(table.entity_terms)
            layer = plan.layer if plan.layer is not None else table.layer
            lifecycle = plan.lifecycle if plan.lifecycle is not None else table.lifecycle
            tags += [Label(t, "Glossary") for t in entity]
            if layer:
                tags.append(Label(f"{LAYER_CLASSIFICATION}.{layer}", "Classification"))
            if lifecycle:
                tags.append(Label(f"{LIFECYCLE_CLASSIFICATION}.{lifecycle}", "Classification"))
            ops.append({"op": "add", "path": "/tags", "value": [t.json() for t in tags]})
        if plan.description is not None and plan.description != table.description:
            ops.append({"op": "add", "path": "/description", "value": plan.description})
    after_table = table_from_json(apply_ops(raw, ops))
    findings = [f for f in table_findings(after_table, state.terms) if f.severity == BLOCK and f.rule in ("GR-3", "GR-5")]
    before_findings = {(f.rule, f.columns) for f in table_findings(table, state.terms)}
    findings = [f for f in findings if (f.rule, f.columns) not in before_findings or set(f.columns) & set(plan.columns)]
    findings = [Finding(f.rule, f.severity, f.table, f.columns, f"conflict one_live_term: {f.message}; mark one column obsolete or not relevant, "
                        "or keep the terms apart, then plan again") if f.rule == "GR-5" else f for f in findings]
    columns = sorted(plan.columns)
    before, after = table_summary(table, columns, table_level), table_summary(after_table, columns, table_level)
    if before == after:
        return None, findings
    return ({"kind": "table", "target": fqn, "target_version": table.version, "before": before, "after": after,
             "tool": "patch_entity", "arguments": {"entityType": "table", "fqn": fqn, "patch": json.dumps(ops)},
             "changes": sorted(set(plan.sources))}, findings)


def digest(items: list[dict]) -> str:
    return hashlib.sha256(json.dumps(items, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


# Verification ----------------------------------------------------------------------------------
def observe(item: dict, tables: dict[str, dict], terms: dict[str, dict]) -> dict | None:
    """The item's summary as OpenMetadata holds it now."""
    if item["kind"] == "table":
        raw = tables.get(item["target"])
        if raw is None:
            return None
        before = item["before"] or {}
        return table_summary(table_from_json(raw), sorted((before.get("columns") or {})), "layer" in before)
    if item["kind"] == "move_term":
        raw = terms.get(item["target"])
        return {"fqn": raw["fullyQualifiedName"]} if raw else None
    if item["kind"] == "delete_term":
        return {"exists": terms.get(item["target"]) is not None}
    fields = sorted((item["after"] or {}).keys())
    return term_summary(terms.get(item["target"]), fields)


def verify_changes(change_set: dict, tables: dict[str, dict], terms: dict[str, dict]) -> dict:
    """BR-17: per item applied, missing (run it again) or changed since preview (plan again)."""
    items = change_set.get("items") or []
    if digest(items) != change_set.get("digest"):
        return {"digest_ok": False, "items": [], "message": "the change set was edited after planning; plan it again"}
    results = []
    for number, item in enumerate(items):
        now = observe(item, tables, terms)
        if now == item["after"]:
            status = "applied"
        elif now == item["before"]:
            status = "missing"
        else:
            status = "changed since preview"
        results.append({"item": number, "kind": item["kind"], "target": item["target"], "status": status})
    return {"digest_ok": True, "items": results, "all_applied": all(r["status"] == "applied" for r in results)}


# Copy to uat (BR-18) ---------------------------------------------------------------------------
def uat_fqn(prod_fqn: str) -> str | None:
    """starrocks_prod.<catalog>.<product>_lh.<table> -> starrocks_uat.<uat catalog>.<product>_lhuat.<table>."""
    parts = prod_fqn.split(".")
    if len(parts) != 4 or parts[0] != "starrocks_prod" or not parts[2].endswith("_lh"):
        return None
    catalog = "lakehouse_uat" if parts[1] == "lakehouse" else parts[1]
    return f"starrocks_uat.{catalog}.{parts[2]}uat.{parts[3]}"


def copy_to_uat_changes(prod: Table, uat: Table) -> tuple[list[dict], list[str]]:
    changes, unknowns = [], []
    for column in prod.columns:
        if not column.counted or column.state in ("unmapped", "invalid"):
            continue
        if uat.column(column.name) is None:
            unknowns.append(f"{prod.name}.{column.name} has no uat column of that name")
            continue
        if column.state == "mapped":
            changes.append({"kind": "map_column", "table": uat.fqn, "column": column.name, "term": column.term})
        elif column.state == "not_relevant":
            changes.append({"kind": "set_column_status", "table": uat.fqn, "column": column.name, "status": "NotRelevant",
                            "reason": column.description[len(NOT_RELEVANT_PREFIX):].strip() or "as in prod"})
        else:
            if column.term:
                changes.append({"kind": "map_column", "table": uat.fqn, "column": column.name, "term": column.term})
            changes.append({"kind": "set_column_status", "table": uat.fqn, "column": column.name, "status": "Obsolete"})
    if prod.entity_terms:
        changes.append({"kind": "set_table_entity", "table": uat.fqn, "term": prod.entity_terms[0]})
    if prod.layer:
        changes.append({"kind": "set_table_layer", "table": uat.fqn, "layer": prod.layer})
    if prod.lifecycle:
        changes.append({"kind": "set_table_lifecycle", "table": uat.fqn, "lifecycle": prod.lifecycle})
    if prod.description.strip():
        changes.append({"kind": "set_table_description", "table": uat.fqn, "description": prod.description})
    return changes, unknowns
