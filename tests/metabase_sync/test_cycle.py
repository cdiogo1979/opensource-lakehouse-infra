"""One sync cycle end to end against a fake Metabase and Keycloak, with the models in a local git
repository (BR-7 to BR-9): first cycle applies, second changes nothing, removals archive only
when the models are valid, and unmanaged objects are never touched."""

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from sync_strategies import ROOT

from metabase_sync import cycle  # noqa: E402 - path set up by sync_strategies
from metabase_sync.keycloak_groups import KeycloakError  # noqa: E402
from semantic_models_mcp.catalog import Catalog, Source, environment_mapping  # noqa: E402

SPEC = importlib.util.spec_from_file_location("data_products_cycle", ROOT / "infra/products/data_products.py")
dp = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = dp
SPEC.loader.exec_module(dp)
PRODUCTS_DIR = Path(os.environ["LAKEHOUSE_DATA_PRODUCTS_DIR"])
MODEL = yaml.safe_load((ROOT / "tests/metabase_sync/fixtures/tpch-excerpt.yml").read_text())
COLUMNS = {
    "tpch_lineitem": ["l_orderkey", "l_partkey", "l_suppkey", "l_extendedprice", "l_discount", "l_returnflag", "l_comment"],
    "tpch_orders": ["o_orderkey", "o_orderpriority"],
    "tpch_partsupp": ["ps_partkey", "ps_suppkey"],
}


class FakeMetabase:
    def __init__(self):
        self.group_ids = {"All Users": 1, "Administrators": 2, "custom": 50}
        self.user_list = [
            {"id": 1, "email": "Joe-Developer@lakehouse.local", "is_superuser": False, "sso_source": "ldap"},
            {"id": 2, "email": "metabase-admin@lakehouse.local", "is_superuser": True, "sso_source": None},
            {"id": 3, "email": "pat@lakehouse.local", "is_superuser": True, "sso_source": "ldap"},
        ]
        self.member = {1: [(1001, 1), (1002, 50)], 2: [(2001, 1), (2002, 2)], 3: [(3001, 1)]}
        self.dbs = [{"id": 10, "name": "default (prod)", "engine": "starrocks"}, {"id": 11, "name": "default (uat)", "engine": "starrocks"},
                    {"id": 12, "name": "Sample", "engine": "h2"}]
        self.schemas = {10: "default_lh", 11: "default_lhuat"}
        self.synced: set[int] = set()
        self.tables: dict[int, list[dict]] = {}
        self.data = {"revision": 1, "groups": {"1": {"10": {"view-data": "unrestricted", "create-queries": "query-builder-and-native"},
                                                     "12": {"view-data": "unrestricted", "create-queries": "query-builder-and-native"}}}}
        self.colls = {"revision": 1, "groups": {"1": {"root": "none", "900": "write"}}}
        self.collection_list = [{"id": 900, "name": "Someone's", "location": "/"}]
        self.cards: dict[int, dict] = {77: {"name": "hand made", "archived": False}}
        self.writes: list[tuple] = []
        self.next_id = 1000

    def _id(self):
        self.next_id += 1
        return self.next_id

    def databases(self):
        return self.dbs

    def metadata(self, db):
        return {"tables": self.tables.get(db, [])}

    def sync_schema(self, db):
        self.writes.append(("sync_schema", db))
        tables = []
        for name, columns in COLUMNS.items():
            fields = [{"id": self._id(), "name": c, "display_name": c, "description": None, "semantic_type": None,
                       "fk_target_field_id": None, "visibility_type": "normal"} for c in columns]
            tables.append({"id": self._id(), "name": name, "schema": self.schemas[db], "description": None, "fields": fields})
        self.tables[db] = tables

    def update_table(self, table_id, body):
        self.writes.append(("table", table_id))
        next(t for ts in self.tables.values() for t in ts if t["id"] == table_id).update(body)

    def update_field(self, field_id, body):
        self.writes.append(("field", field_id))
        next(f for ts in self.tables.values() for t in ts for f in t["fields"] if f["id"] == field_id).update(body)

    def groups(self):
        return dict(self.group_ids)

    def create_group(self, name):
        self.writes.append(("group", name))
        self.group_ids[name] = self._id()
        return self.group_ids[name]

    def users(self):
        return self.user_list

    def memberships(self):
        return {user: list(items) for user, items in self.member.items()}

    def add_membership(self, user, group):
        self.writes.append(("add", user, group))
        self.member.setdefault(user, []).append((self._id(), group))

    def remove_membership(self, membership_id):
        self.writes.append(("remove", membership_id))
        for user, items in self.member.items():
            self.member[user] = [m for m in items if m[0] != membership_id]

    def set_superuser(self, user, value):
        self.writes.append(("superuser", user, value))
        next(u for u in self.user_list if u["id"] == user)["is_superuser"] = value

    def data_graph(self):
        return json.loads(json.dumps(self.data))

    def put_data_graph(self, revision, groups):
        assert revision == self.data["revision"]
        self.writes.append(("data", json.dumps(groups, sort_keys=True)))
        for group, entries in groups.items():  # Metabase leaves the default create-queries ("no") out
            self.data["groups"].setdefault(group, {}).update(
                {db: {k: v for k, v in entry.items() if not (k == "create-queries" and v == "no")} for db, entry in entries.items()})
        self.data["revision"] += 1

    def collection_graph(self):
        return json.loads(json.dumps(self.colls))

    def put_collection_graph(self, revision, groups):
        self.writes.append(("collections", json.dumps(groups, sort_keys=True)))
        for group, entries in groups.items():  # Metabase leaves "none" out
            merged = {**self.colls["groups"].get(group, {}), **entries}
            self.colls["groups"][group] = {c: level for c, level in merged.items() if level != "none"}
        self.colls["revision"] += 1

    def collections(self):
        return [dict(c) for c in self.collection_list]

    def create_collection(self, name, parent):
        self.writes.append(("collection", name))
        new = {"id": self._id(), "name": name, "location": f"/{parent}/" if parent else "/"}
        self.collection_list.append(new)
        return new["id"]

    def card_ids(self):
        return {card_id for card_id, card in self.cards.items() if not card.get("archived")}

    def create_card(self, body):
        self.writes.append(("card", body["name"]))
        card_id = self._id()
        self.cards[card_id] = {**body, "archived": False}
        return card_id

    def update_card(self, card_id, body):
        self.writes.append(("update card", card_id))
        self.cards[card_id].update(body)

    def archive_card(self, card_id):
        self.writes.append(("archive", card_id))
        self.cards[card_id]["archived"] = True


class FakeKeycloak:
    def __init__(self):
        self.members = {"joe-developer@lakehouse.local": {"role-default-developer"}, "pat@lakehouse.local": {"role-default-owner"}}
        self.fail = False

    def memberships(self, groups):
        if self.fail:
            raise KeycloakError("Keycloak is unreachable during: service account login")
        return {email: kc & set(groups) for email, kc in self.members.items()}


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True,
                   env={**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"})


@pytest.fixture
def world(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    (repo / "semantic_models/tpch").mkdir(parents=True)
    git("init", "-q", "-b", "main", cwd=repo)
    (repo / "semantic_models/tpch/tpch.yml").write_text(yaml.safe_dump(MODEL))
    git("add", ".", cwd=repo)
    git("commit", "-q", "-m", "models", cwd=repo)
    git("branch", "uat", cwd=repo)
    product = dp.load_all(PRODUCTS_DIR)[0]
    sources = tuple(Source("default", env, f"file://{repo}", branch, environment_mapping(product, env))
                    for env, branch in (("prod", "main"), ("uat", "uat")))
    monkeypatch.setattr(cycle, "load_catalog", lambda *_: Catalog(sources, ()))
    ticks = iter(range(0, 100000, 1))
    state_file = tmp_path / "state/state.json"
    metabase, keycloak, copies = FakeMetabase(), FakeKeycloak(), cycle.ModelCopies(tmp_path / "cache")

    def run():
        return cycle.run_cycle(metabase, keycloak, dp, PRODUCTS_DIR, copies, state_file, sleep=lambda _s: None, clock=lambda: next(ticks))

    return metabase, keycloak, repo, run, state_file


def test_first_cycle_applies_and_second_changes_nothing(world):
    metabase, _, _, run, state_file = world
    result = run()
    assert result["result"] == "ok", result["errors"]
    # Groups and memberships.
    for name in ("default-owner", "default-developer", "default-analyst"):
        assert name in metabase.group_ids
    developer, owner = metabase.group_ids["default-developer"], metabase.group_ids["default-owner"]
    assert ("add", 1, developer) in metabase.writes and ("add", 3, owner) in metabase.writes
    assert (1002, 50) in metabase.member[1] and metabase.member[2] == [(2001, 1), (2002, 2)]
    assert ("superuser", 3, False) in metabase.writes and not any(w[:2] == ("superuser", 2) for w in metabase.writes)
    # Data permissions: All Users closed on managed connections only; analyst queries prod only.
    groups = metabase.data["groups"]

    def queries(group, db):  # Metabase leaves the default ("no") out
        return groups[group][db].get("create-queries", "no")

    assert queries("1", "10") == queries("1", "11") == "no" and groups["1"]["10"]["view-data"] == "unrestricted"
    assert queries("1", "12") == "query-builder-and-native"
    analyst = str(metabase.group_ids["default-analyst"])
    assert queries(analyst, "10") == "query-builder-and-native" and queries(analyst, "11") == "no"
    # Collections: the product and one metrics collection per connection; others untouched.
    names = {c["name"]: c for c in metabase.collection_list}
    assert {"default", "prod metrics", "uat metrics"} <= set(names)
    assert metabase.colls["groups"]["1"]["900"] == "write"
    assert metabase.colls["groups"][str(developer)][str(names["default"]["id"])] == "write"
    assert str(names["uat metrics"]["id"]) not in metabase.colls["groups"][analyst]  # "none" is left out
    # Metadata, foreign keys, and metrics in the right collections.
    lineitem = next(t for t in metabase.tables[10] if t["name"] == "tpch_lineitem")
    orders = next(t for t in metabase.tables[10] if t["name"] == "tpch_orders")
    order_key = next(f for f in lineitem["fields"] if f["name"] == "l_orderkey")
    assert order_key["semantic_type"] == "type/FK" and order_key["fk_target_field_id"] == orders["fields"][0]["id"]
    assert next(f for f in lineitem["fields"] if f["name"] == "l_comment")["visibility_type"] == "details-only"
    assert lineitem["description"] == "One row per line of an order."
    metrics = [c for c in metabase.cards.values() if c.get("type") == "metric"]
    assert sorted(c["name"] for c in metrics) == sorted(["Revenue", "Returned revenue", "Orders"] * 2)
    assert {c["collection_id"] for c in metrics} == {names["prod metrics"]["id"], names["uat metrics"]["id"]}
    uat_revenue = next(c for c in metrics if c["name"] == "Revenue" and c["dataset_query"]["database"] == 11)
    assert uat_revenue["dataset_query"]["query"]["source-table"] == next(t["id"] for t in metabase.tables[11] if t["name"] == "tpch_lineitem")
    assert {s["key"] for s in result["skips"]} >= {"tpch.tpch_lineitem.median_price", "tpch.tpch_lineitem.net_price", "tpch.lineitem_partsupp"}
    assert result["connections"]["default (prod)"]["created"] == 3
    assert json.loads(state_file.read_text())["last_cycle"]["result"] == "ok"

    metabase.writes.clear()
    again = run()
    assert again["result"] == "ok" and metabase.writes == []
    assert metabase.cards[77] == {"name": "hand made", "archived": False}


def test_removed_metric_is_archived_but_not_while_a_model_is_invalid(world):
    metabase, _, repo, run, _ = world
    run()
    changed = json.loads(json.dumps(MODEL))
    changed["datasets"][1]["metrics"] = []
    (repo / "semantic_models/tpch/tpch.yml").write_text(yaml.safe_dump(changed))
    (repo / "semantic_models/broken.yml").write_text("name: [unclosed\n")
    git("add", ".", cwd=repo)
    git("commit", "-q", "-m", "drop orders, break a file", cwd=repo)
    result = run()
    assert not any(w[0] == "archive" for w in metabase.writes)
    assert any("invalid model file" in s["reason"] for s in result["skips"])
    (repo / "semantic_models/broken.yml").unlink()
    git("commit", "-q", "-am", "fix", cwd=repo)
    metabase.writes.clear()
    run()
    archived = [w for w in metabase.writes if w[0] == "archive"]
    assert len(archived) == 1 and metabase.cards[archived[0][1]]["name"] == "Orders"
    assert metabase.cards[archived[0][1]]["dataset_query"]["database"] == 10  # prod only; uat's branch didn't change


def test_a_deleted_card_is_recreated(world):
    metabase, _, _, run, _ = world
    run()
    revenue = next(i for i, c in metabase.cards.items() if c.get("name") == "Revenue")
    metabase.cards[revenue]["archived"] = True
    metabase.writes.clear()
    run()
    assert metabase.writes == [("card", "Revenue")]


def test_keycloak_failure_leaves_memberships_and_the_rest_goes_on(world):
    metabase, keycloak, _, run, _ = world
    keycloak.fail = True
    result = run()
    assert result["result"] == "partial" and any("memberships unchanged" in e for e in result["errors"])
    assert not any(w[0] in ("add", "remove", "superuser") for w in metabase.writes)
    assert any(w[0] == "card" for w in metabase.writes)


def test_missing_connection_is_reported(world):
    metabase, _, _, run, _ = world
    metabase.dbs = [db for db in metabase.dbs if db["id"] != 11]
    result = run()
    assert "default (uat): connection missing; run scripts/lakehouse.sh start-metabase" in result["errors"]
    assert result["result"] == "partial"
