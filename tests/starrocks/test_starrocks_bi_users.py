"""Metabase's StarRocks service users and roles on the BI subnet (BR-10)."""

from pathlib import Path

import pytest
from hypothesis import given, strategies as st

from starrocks_strategies import bootstrap, reconcile, sr

ROOT = Path(__file__).resolve().parents[2]
BI = "10.250.251.%"
NATIVE = reconcile.NATIVE_PLUGIN


class FakeRunner:
    def __init__(self, responses=None):
        self.responses = responses or {}
        self.executed = []

    def query(self, sql, operation):
        for prefix, rows in self.responses.items():
            if sql.startswith(prefix):
                return rows
        return []

    def execute(self, sql, operation):
        self.executed.append(sql)


def user(product="default", env="prod"):
    return next(u for u in sr.BI_USERS if u.product == product and u.environment == env)


# Model


def test_one_bi_user_and_role_per_product_for_prod_and_uat():
    names = {(u.name, u.role, u.catalog, u.database) for u in sr.BI_USERS}
    assert ("srv-default-bi", "bi_default_prod", "lakehouse", "default_lh") in names
    assert ("srv-default-bi-uat", "bi_default_uat", "lakehouse_uat", "default_lhuat") in names
    assert len(names) == 2 * len(sr.PRODUCTS)
    assert not any(u.environment == "dev" for u in sr.BI_USERS)
    assert user().password_file == "starrocks-default-bi-password"
    assert user(env="uat").password_file == "starrocks-default-bi-uat-password"
    assert {u.role for u in sr.BI_USERS} <= set(sr.MANAGED_ROLES)


def test_bi_role_reads_only_its_environment_namespace():
    grants = {g for g in bootstrap.role_grants() if g.role == "bi_default_prod"}
    assert {(g.privilege, g.catalog, g.object) for g in grants} == {
        ("USAGE", "lakehouse", "CATALOG"),
        ("SELECT", "lakehouse", "ALL TABLES IN DATABASE default_lh"),
        ("SELECT", "lakehouse", "ALL TABLES IN DATABASE information_schema"),
    }


# Subnet


def test_bi_subnet_pattern_and_overlap_refusal():
    assert sr.bi_host_pattern("10.250.251.0/24", "10.250.250.0/24") == BI
    for bi, agent in [("10.250.0.0/16", "10.250.250.0/24"), ("10.250.250.0/24", "10.250.250.0/24"), ("10.0.0.0/8", "10.250.250.0/24")]:
        with pytest.raises(sr.StarRocksError, match="overlaps"):
            sr.bi_host_pattern(bi, agent)
    with pytest.raises(sr.StarRocksError, match="STARROCKS_BI_SUBNET must be"):
        sr.bi_host_pattern("10.250.251.0/25", "10.250.250.0/24")


@given(st.integers(0, 255), st.integers(0, 255))
def test_distinct_24s_never_overlap(a, b):
    bi, agent = f"10.{a}.1.0/24", f"10.{b}.2.0/24"
    assert sr.bi_host_pattern(bi, agent) == f"10.{a}.1.%"


# Planning and SQL


def test_scheduled_mode_creates_nothing():
    plan = reconcile.plan_bi_users({}, sr.BI_USERS, frozenset(u.name for u in sr.BI_USERS), create=False)
    assert plan.is_empty() and sorted(plan.waiting) == sorted(u.name for u in sr.BI_USERS)


def test_create_only_with_a_password_file_and_never_print_the_password():
    plan = reconcile.plan_bi_users({}, sr.BI_USERS, frozenset({"srv-default-bi"}), create=True)
    assert [u.name for u in plan.create] == ["srv-default-bi"] and "srv-default-bi-uat" in plan.waiting
    sql = [s for s, _ in reconcile.render_bi_plan(plan, BI, {"srv-default-bi": "s3cret"})]
    digest = reconcile.native_password_hash("s3cret")
    assert sql[0] == f"CREATE USER IF NOT EXISTS 'srv-default-bi'@'{BI}' IDENTIFIED BY PASSWORD '{digest}';"
    assert f"GRANT `bi_default_prod` TO USER 'srv-default-bi'@'{BI}';" in sql
    assert f"SET DEFAULT ROLE ALL TO 'srv-default-bi'@'{BI}';" in sql
    assert not any("s3cret" in s for s in sql)
    dry = [s for s, _ in reconcile.render_bi_plan(plan, BI, None)]
    assert "<hash of the password file>" in dry[0] and digest not in " ".join(dry)


def test_native_password_hash_matches_mysql():
    # SELECT PASSWORD('password') in MySQL 5.7.
    assert reconcile.native_password_hash("password") == "*2470C0C06DEE42FD1618BB99005ADCA2EC9D1E19"


def test_plan_converges_rotates_only_on_request_and_leaves_others_alone():
    current = {
        "srv-default-bi": reconcile.UserState("srv-default-bi", NATIVE, frozenset({"bi_default_prod", "role_default_owner"})),
        "srv-default-bi-uat": reconcile.UserState("srv-default-bi-uat", "AUTHENTICATION_LDAP_SIMPLE", frozenset()),
        "srv-gone-bi": reconcile.UserState("srv-gone-bi", NATIVE, frozenset({"bi_gone_prod"})),
        "someone": reconcile.UserState("someone", NATIVE, frozenset()),
    }
    users = (user(), user(env="uat"))
    available = frozenset({"srv-default-bi"})
    plan = reconcile.plan_bi_users(current, users, available)
    assert plan.revoke == [("srv-default-bi", "role_default_owner")] and plan.defaults == ["srv-default-bi"]
    assert plan.conflicts == ["srv-default-bi-uat"] and plan.drop == ["srv-gone-bi"] and not plan.rotate
    rotated = reconcile.plan_bi_users(current, users, available, rotate=frozenset({"default"}))
    assert [u.name for u in rotated.rotate] == ["srv-default-bi"]
    sql = [s for s, _ in reconcile.render_bi_plan(rotated, BI, {"srv-default-bi": "new"})]
    assert sql[0].startswith(f"ALTER USER 'srv-default-bi'@'{BI}' IDENTIFIED BY PASSWORD '*")
    assert not any("someone" in s for s in sql)
    settled = {"srv-default-bi": reconcile.UserState("srv-default-bi", NATIVE, frozenset({"bi_default_prod"}))}
    assert reconcile.plan_bi_users(settled, (user(),)).is_empty()


def test_people_and_agents_lose_bi_roles():
    current = {"joe": reconcile.UserState("joe", reconcile.LDAP_PLUGIN, frozenset({"role_default_developer", "bi_default_prod"}))}
    plan = reconcile.plan_users(current, {"joe": frozenset({"role_default_developer"})})
    assert plan.revoke == [("joe", "bi_default_prod")]


# Main


def _main_setup(monkeypatch, tmp_path):
    monkeypatch.setenv("STARROCKS_ENABLED", "true")
    monkeypatch.setenv("STARROCKS_AGENT_SUBNET", "10.250.250.0/24")
    monkeypatch.setenv("STARROCKS_BI_SUBNET", "10.250.251.0/24")
    secret = tmp_path / "admin"
    secret.write_text("x\n")
    credentials = tmp_path / "credentials"
    credentials.mkdir()
    (credentials / "starrocks-default-bi-password").write_text("pw-default\n")
    monkeypatch.setattr(reconcile, "read_keycloak_memberships", lambda *_: {"joe-developer": {"role-default-developer"}})
    runner = FakeRunner({"SHOW ROLES": [{"Name": role} for role in sr.MANAGED_ROLES]})
    monkeypatch.setattr(sr, "root_runner", lambda *_: runner)
    monkeypatch.setattr(sr, "ensure_ldap_login", lambda _runner: "already-set")
    return ["--keycloak-admin-password-file", str(secret), "--credentials-dir", str(credentials)], runner


def test_main_creates_bi_users_only_with_create_bi(monkeypatch, tmp_path, capsys):
    args, runner = _main_setup(monkeypatch, tmp_path)
    assert reconcile.main(args) == 0
    assert not any("srv-default-bi" in s for s in runner.executed)
    assert f"not created {sorted(u.name for u in sr.BI_USERS)}" in capsys.readouterr().out

    assert reconcile.main([*args, "--create-bi", "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert f"would run: CREATE USER IF NOT EXISTS 'srv-default-bi'@'{BI}' IDENTIFIED BY PASSWORD '<hash of the password file>';" in out
    assert "pw-default" not in out and not any("srv-default-bi" in s for s in runner.executed)

    assert reconcile.main([*args, "--create-bi"]) == 0
    out = capsys.readouterr().out
    expected = f"CREATE USER IF NOT EXISTS 'srv-default-bi'@'{BI}' IDENTIFIED BY PASSWORD '{reconcile.native_password_hash('pw-default')}';"
    assert expected in runner.executed and "pw-default" not in out
    assert "created ['srv-default-bi']" in out


def test_rotate_bi_rejects_unknown_products_before_any_change(monkeypatch, tmp_path, capsys):
    args, _ = _main_setup(monkeypatch, tmp_path)
    monkeypatch.setattr(sr, "root_runner", lambda *_: pytest.fail("StarRocks must not be touched"))
    assert reconcile.main([*args, "--rotate-bi", "nope"]) == 1
    assert "--rotate-bi names no product" in capsys.readouterr().err


def test_overlapping_bi_subnet_refuses_before_any_change(monkeypatch, tmp_path, capsys):
    args, _ = _main_setup(monkeypatch, tmp_path)
    monkeypatch.setenv("STARROCKS_BI_SUBNET", "10.250.0.0/16")
    monkeypatch.setattr(sr, "root_runner", lambda *_: pytest.fail("StarRocks must not be touched"))
    assert reconcile.main(args) == 1
    assert "overlaps" in capsys.readouterr().err


def test_compose_bi_network_and_env_example():
    compose = (ROOT / "compose.starrocks.yml").read_text()
    network = compose[compose.index("  starrocks-bi:\n"):]
    assert "name: lakehouse-local_starrocks-bi" in network and "internal: true" in network
    assert "- subnet: ${STARROCKS_BI_SUBNET:-10.250.251.0/24}" in network
    assert "starrocks-agent, starrocks-bi, openmetadata-ingest]" in compose
    assert "STARROCKS_BI_SUBNET=10.250.251.0/24" in (ROOT / ".env.example").read_text()
