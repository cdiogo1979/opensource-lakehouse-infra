"""Agent logins: one OAuth2 login per person on the LibreChat agent subnet (FR-3, FD 3 and 5)."""

import pytest
from hypothesis import given, strategies as st

from starrocks_strategies import reconcile, sr

AGENT = "10.250.250.%"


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


# Subnet to host pattern


@pytest.mark.parametrize("subnet, pattern", [("10.250.250.0/24", "10.250.250.%"), ("10.250.0.0/16", "10.250.%"),
                                             ("10.0.0.0/8", "10.%"), (" 192.168.7.0/24 ", "192.168.7.%")])
def test_subnet_patterns(subnet, pattern):
    assert sr.agent_host_pattern(subnet) == pattern


@pytest.mark.parametrize("subnet", ["10.250.250.0/25", "10.250.250.0/23", "10.250.250.0/32", "10.250.250.0/0", "10.250.250.1/24",
                                    "10.250.0.0/8", "300.1.1.0/24", "10.250.250.0", "fd00::/64", "", "10.250.250.0/24; DROP"])
def test_other_subnets_are_refused(subnet):
    with pytest.raises(sr.StarRocksError):
        sr.agent_host_pattern(subnet)


@given(st.lists(st.integers(0, 255), min_size=4, max_size=4), st.integers(0, 32))
def test_pattern_matches_exactly_the_subnet(octets, prefix):
    """/8, /16, /24 with no host bits map to the kept octets plus %, and every other subnet is refused."""
    subnet = ".".join(map(str, octets)) + f"/{prefix}"
    kept = prefix // 8
    valid = prefix in (8, 16, 24) and not any(octets[kept:])
    if valid:
        assert sr.agent_host_pattern(subnet) == ".".join(map(str, octets[:kept])) + ".%"
    else:
        with pytest.raises(sr.StarRocksError):
            sr.agent_host_pattern(subnet)


def test_agent_subnet_from_environment_then_env_file(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text("STARROCKS_AGENT_SUBNET=10.9.0.0/16\n")
    monkeypatch.delenv("STARROCKS_AGENT_SUBNET", raising=False)
    assert sr.env_setting("STARROCKS_AGENT_SUBNET", sr.DEFAULT_AGENT_SUBNET, env) == "10.9.0.0/16"
    assert sr.env_setting("STARROCKS_AGENT_SUBNET", sr.DEFAULT_AGENT_SUBNET, tmp_path / "none") == "10.250.250.0/24"
    monkeypatch.setenv("STARROCKS_AGENT_SUBNET", "10.8.8.0/24")
    assert sr.env_setting("STARROCKS_AGENT_SUBNET", sr.DEFAULT_AGENT_SUBNET, env) == "10.8.8.0/24"


# Planning and SQL


def test_agent_logins_for_people_not_writers():
    writers = frozenset({"srv-default-writer"})
    desired = {"srv-default-writer": frozenset({"role_default_writer"}), "joe-developer": frozenset({"role_default_developer"}),
               "pat-admin": frozenset({"role_default_owner", "db_admin"})}
    agents = reconcile.agent_desired(desired, writers)
    assert sorted(agents) == ["joe-developer", "pat-admin"]
    plan = reconcile.plan_users({}, agents, agent_host=AGENT)
    sql = [s for s, _ in reconcile.render_plan(plan)]
    assert sql[0] == "CREATE USER IF NOT EXISTS 'joe-developer'@'10.250.250.%' IDENTIFIED WITH authentication_oauth2;"
    assert "GRANT `role_default_developer` TO USER 'joe-developer'@'10.250.250.%';" in sql
    assert "GRANT `db_admin` TO USER 'pat-admin'@'10.250.250.%';" in sql
    assert "SET DEFAULT ROLE ALL TO 'pat-admin'@'10.250.250.%';" in sql
    assert not any("'%'" in s or " AS " in s or "srv-default-writer" in s for s in sql)
    assert reconcile.render_plan(plan)[0][1] == "create agent login joe-developer"


def test_agent_plan_converges_and_drops_people_who_left():
    current = {"joe-developer": reconcile.UserState("joe-developer", reconcile.OAUTH2_PLUGIN, frozenset({"role_default_developer", "role_default_owner"})),
               "gone": reconcile.UserState("gone", reconcile.OAUTH2_PLUGIN, frozenset()),
               "manual": reconcile.UserState("manual", "MYSQL_NATIVE_PASSWORD", frozenset())}
    desired = {"joe-developer": frozenset({"role_default_developer"}), "manual": frozenset({"role_default_analyst"})}
    plan = reconcile.plan_users(current, desired, agent_host=AGENT)
    assert plan.revoke == [("joe-developer", "role_default_owner")] and plan.drop == ["gone"] and plan.conflicts == ["manual"]
    assert not plan.switch and not plan.create
    sql = [s for s, _ in reconcile.render_plan(plan)]
    assert "DROP USER 'gone'@'10.250.250.%';" in sql and not any("manual" in s for s in sql)
    settled = {"joe-developer": reconcile.UserState("joe-developer", reconcile.OAUTH2_PLUGIN, frozenset({"role_default_developer"}))}
    assert reconcile.plan_users(settled, {"joe-developer": frozenset({"role_default_developer"})}, agent_host=AGENT).is_empty()


def test_reading_users_is_host_aware():
    runner = FakeRunner({
        "SHOW ALL AUTHENTICATION": [
            {"UserIdentity": "'joe-developer'@'%'", "AuthPlugin": "AUTHENTICATION_LDAP_SIMPLE"},
            {"UserIdentity": "'joe-developer'@'10.250.250.%'", "AuthPlugin": "AUTHENTICATION_OAUTH2"},
            {"UserIdentity": "'other'@'172.17.%'", "AuthPlugin": "AUTHENTICATION_LDAP_SIMPLE"},
            {"UserIdentity": "'root'@'%'", "AuthPlugin": "MYSQL_NATIVE_PASSWORD"},
        ],
        "SHOW GRANTS FOR 'joe-developer'@'%'": [{"Grants": "GRANT 'role_default_developer' TO 'joe-developer'@'%'"}],
        "SHOW GRANTS FOR 'joe-developer'@'10.250.250.%'": [{"Grants": "GRANT 'role_default_owner' TO 'joe-developer'@'10.250.250.%'"}],
    })
    people = reconcile.read_starrocks_users(runner)
    agents = reconcile.read_starrocks_users(runner, AGENT, reconcile.AGENT_PLUGINS)
    assert people == {"joe-developer": reconcile.UserState("joe-developer", reconcile.LDAP_PLUGIN, frozenset({"role_default_developer"}))}
    assert agents == {"joe-developer": reconcile.UserState("joe-developer", reconcile.OAUTH2_PLUGIN, frozenset({"role_default_owner"}))}
    # The person's own user is never dropped or changed by the agent plan, and vice versa.
    plan = reconcile.plan_users(people, {"joe-developer": frozenset({"role_default_developer"})})
    assert plan.is_empty()


def test_main_applies_agent_logins_after_users_and_dry_run_prints_them(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("STARROCKS_ENABLED", "true")
    monkeypatch.setenv("STARROCKS_AGENT_SUBNET", "10.250.250.0/24")
    secret = tmp_path / "admin"
    secret.write_text("x\n")
    monkeypatch.setattr(reconcile, "read_keycloak_memberships",
                        lambda *_: {"joe-developer": {"role-default-developer"}, "srv-default-writer": {"role-default-writer"}})
    roles = [{"Name": role} for role in sr.MANAGED_ROLES]
    runner = FakeRunner({"SHOW ROLES": roles, "ADMIN SHOW FRONTEND CONFIG": [{"Value": sr.LDAP_BIND_DN_PATTERN}]})
    monkeypatch.setattr(sr, "root_runner", lambda *_: runner)
    monkeypatch.setattr(sr, "ensure_ldap_login", lambda _runner: "already-set")

    assert reconcile.main(["--keycloak-admin-password-file", str(secret), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert runner.executed == []
    assert "would run: CREATE USER IF NOT EXISTS 'joe-developer'@'10.250.250.%' IDENTIFIED WITH authentication_oauth2;" in out
    assert "Agent logins (10.250.250.%): created ['joe-developer']" in out

    assert reconcile.main(["--keycloak-admin-password-file", str(secret)]) == 0
    creates = [s for s in runner.executed if s.startswith("CREATE USER")]
    assert creates[-1] == "CREATE USER IF NOT EXISTS 'joe-developer'@'10.250.250.%' IDENTIFIED WITH authentication_oauth2;"
    assert not any("srv-default-writer'@'10.250.250.%'" in s for s in runner.executed)
    assert runner.executed.index(creates[-1]) > runner.executed.index("CREATE USER IF NOT EXISTS 'joe-developer'@'%' IDENTIFIED WITH authentication_ldap_simple;")


def test_bad_agent_subnet_refuses_before_any_change(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("STARROCKS_ENABLED", "true")
    monkeypatch.setenv("STARROCKS_AGENT_SUBNET", "10.250.250.0/25")
    secret = tmp_path / "admin"
    secret.write_text("x\n")
    monkeypatch.setattr(reconcile, "read_keycloak_memberships", lambda *_: {"joe-developer": {"role-default-developer"}})
    monkeypatch.setattr(sr, "root_runner", lambda *_: pytest.fail("StarRocks must not be touched"))
    assert reconcile.main(["--keycloak-admin-password-file", str(secret)]) == 1
    assert "/8, /16 or /24" in capsys.readouterr().err
