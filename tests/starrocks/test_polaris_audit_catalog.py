"""The StarRocks JDBC catalog polaris_audit and its platform-source grants (intent 20261126-polaris-audit-capture, BR-18 to BR-23)."""

import dataclasses
import hashlib

import pytest
import yaml
from hypothesis import given, settings, strategies as st

from starrocks_strategies import ROOT, bootstrap, load, secrets, sr

catalog = load("polaris_audit_catalog", "infra/starrocks/polaris_audit_catalog.py")
LOCK = catalog.verify_driver()
PASSWORD = "a" * 64
dp = sr.data_products
AUDIT = dp.load_product(ROOT / "data-products/audit.yaml")
DEFAULT = dp.load_product(ROOT / "data-products/default.yaml")


class FakeRunner:
    def __init__(self, existing=None):
        self.existing = existing  # rendered CREATE CATALOG text, or None
        self.executed = []

    def query(self, sql, operation):
        if sql == "SHOW CATALOGS;":
            return [{"Catalog": "default_catalog"}] + ([{"Catalog": "polaris_audit"}] if self.existing is not None else [])
        if sql.startswith("SHOW CREATE CATALOG"):
            return [{"Create Catalog": self.existing}]
        raise AssertionError(sql)

    def execute(self, sql, operation):
        self.executed.append(sql)


def shown(properties):
    """What SHOW CREATE CATALOG prints: the password masked."""
    masked = dict(properties, password="aa******aa")
    return "CREATE EXTERNAL CATALOG `polaris_audit`\n" + sr.render_catalog_properties(masked)


@pytest.fixture
def files(tmp_path):
    password = tmp_path / "polaris-audit-reader-password"
    password.write_text(PASSWORD + "\n")
    return {"password_file": password, "state_file": tmp_path / "state" / "polaris-audit-catalog.sha256"}


# --- Driver lock (BR-18) ------------------------------------------------------------------


def test_the_vendored_driver_matches_its_lock():
    assert LOCK.version == "42.7.14" and LOCK.license == "BSD-2-Clause"
    assert LOCK.source_url == "https://repo1.maven.org/maven2/org/postgresql/postgresql/42.7.14/postgresql-42.7.14.jar"
    assert hashlib.sha256((ROOT / "infra/starrocks/drivers" / LOCK.file).read_bytes()).hexdigest() == LOCK.sha256


def test_a_tampered_driver_is_refused(tmp_path):
    (tmp_path / LOCK.file).write_bytes(b"not the driver")
    (tmp_path / "postgresql.lock").write_text(catalog.render_lock(LOCK))
    with pytest.raises(catalog.CatalogError, match="does not match its locked SHA-256"):
        catalog.verify_driver(tmp_path / "postgresql.lock")


@pytest.mark.parametrize(
    "text",
    [
        "",
        "version: 1\n",
        catalog.render_lock(LOCK).replace(LOCK.sha256, "XYZ"),
        catalog.render_lock(LOCK).replace(LOCK.file, "../evil.jar"),
        catalog.render_lock(LOCK) + "version: 2\n",
        catalog.render_lock(LOCK) + "extra: 1\n",
    ],
)
def test_invalid_locks_are_refused(text):
    with pytest.raises(catalog.CatalogError):
        catalog.parse_lock(text)


# --- Properties and decisions (BR-19, BR-20) ----------------------------------------------


def test_catalog_properties_use_tls_with_verification_and_the_mounted_driver():
    properties = catalog.catalog_properties(PASSWORD, LOCK)
    assert properties["type"] == "jdbc" and properties["user"] == "polaris_audit_reader"
    assert properties["jdbc_uri"] == "jdbc:postgresql://polaris-db:5432/polaris?sslmode=verify-full&sslrootcert=/run/certs/polaris-db-ca.crt"
    assert properties["driver_url"] == "file:///opt/lakehouse/drivers/postgresql-42.7.14.jar"
    assert properties["driver_class"] == "org.postgresql.Driver"


def test_a_missing_catalog_is_created_and_its_fingerprint_stored(files):
    runner = FakeRunner()
    assert catalog.ensure_catalog(runner, **files) == "created"
    assert len(runner.executed) == 1 and runner.executed[0].startswith("CREATE EXTERNAL CATALOG `polaris_audit`")
    assert catalog.read_state(files["state_file"]) == catalog.fingerprint(PASSWORD, LOCK)
    assert oct(files["state_file"].stat().st_mode & 0o777) == "0o600"
    assert PASSWORD not in files["state_file"].read_text()


def test_an_unchanged_catalog_is_left_alone(files):
    runner = FakeRunner(shown(catalog.catalog_properties(PASSWORD, LOCK)))
    catalog.write_state(catalog.fingerprint(PASSWORD, LOCK), files["state_file"])
    assert catalog.ensure_catalog(runner, **files) == "unchanged"
    assert runner.executed == []


@pytest.mark.parametrize("change", ["password", "property", "no state"])
def test_a_changed_catalog_is_recreated(files, change):
    properties = catalog.catalog_properties(PASSWORD, LOCK)
    stored = catalog.fingerprint(PASSWORD, LOCK)
    if change == "password":
        stored = catalog.fingerprint("b" * 64, LOCK)
    if change == "property":
        properties = dict(properties, jdbc_uri="jdbc:postgresql://polaris-db:5432/polaris")
    runner = FakeRunner(shown(properties))
    if change != "no state":
        catalog.write_state(stored, files["state_file"])
    assert catalog.ensure_catalog(runner, **files) == "recreated"
    assert runner.executed[0] == "DROP CATALOG `polaris_audit`;" and runner.executed[1].startswith("CREATE EXTERNAL CATALOG")


def test_dry_run_changes_nothing(files):
    runner = FakeRunner()
    assert catalog.ensure_catalog(runner, dry_run=True, **files) == "create (dry run)"
    assert runner.executed == [] and not files["state_file"].exists()


def test_a_tampered_driver_stops_before_any_statement(files, tmp_path):
    (tmp_path / LOCK.file).write_bytes(b"x")
    (tmp_path / "postgresql.lock").write_text(catalog.render_lock(LOCK))
    runner = FakeRunner()
    with pytest.raises(catalog.CatalogError):
        catalog.ensure_catalog(runner, lock_file=tmp_path / "postgresql.lock", **files)
    assert runner.executed == []


def test_the_bootstrap_runs_the_catalog_step_non_fatally_and_grants_after_a_create():
    text = (ROOT / "infra/starrocks/bootstrap-starrocks.py").read_text()
    step = text[text.index("polaris_audit_catalog.ensure_catalog"):text.index("        if args.runtime_only:\n            return 0")]
    assert 'outcome in ("created", "recreated")' in step and "ensure_roles(runner, args.dry_run)" in step
    assert 'print(f"ERROR: StarRocks catalog {polaris_audit_catalog.CATALOG} not set up: {error}", file=sys.stderr)' in step


# --- Grants (BR-21) -------------------------------------------------------------------------


def test_the_audit_product_grants_usage_to_writer_owner_and_developer_only():
    grants = {g for g in bootstrap.role_grants(sr.build_model([DEFAULT, AUDIT])) if g.catalog == "polaris_audit"}
    assert grants == {
        grant
        for role in ("owner", "developer", "writer")
        for grant in (
            bootstrap.Grant(f"role_audit_{role}", "USAGE", "polaris_audit", "CATALOG"),
            bootstrap.Grant(f"role_audit_{role}", "SELECT", "polaris_audit", "ALL TABLES IN DATABASE audit_export"),
        )
    }
    # Never Polaris's own schema, never catalog-wide table access.
    assert not any(g.object in ("ALL TABLES IN ALL DATABASES", "ALL DATABASES") or "polaris_schema" in g.object for g in grants)


def test_products_without_the_source_get_no_grant_on_the_catalog():
    sales = dp.parse_product(yaml.safe_load(dp.render_template("sales")), "sales.yaml")
    assert not any(g.catalog == "polaris_audit" for g in bootstrap.role_grants(sr.build_model([DEFAULT, sales])))


def test_the_grants_render_as_statements_starrocks_accepts():
    grants = sorted(g for g in bootstrap.role_grants(sr.build_model([DEFAULT, AUDIT])) if g.catalog == "polaris_audit" and g.role == "role_audit_owner")
    assert [bootstrap.render_grant(g) for g in grants] == [
        "SET CATALOG `polaris_audit`;\nGRANT SELECT ON ALL TABLES IN DATABASE `audit_export` TO ROLE `role_audit_owner`;",
        "GRANT USAGE ON CATALOG `polaris_audit` TO ROLE `role_audit_owner`;",
    ]
    parsed, unknown = bootstrap.parse_role_grants("role_audit_owner", [
        {"Catalog": "polaris_audit", "Grants": "GRANT USAGE ON CATALOG polaris_audit TO ROLE 'role_audit_owner'"},
        {"Catalog": "polaris_audit", "Grants": "GRANT SELECT ON ALL TABLES IN DATABASE audit_export TO ROLE 'role_audit_owner'"},
    ])
    assert parsed == set(grants) and unknown == []


def test_grants_are_skipped_while_the_catalog_is_missing(capsys):
    class Runner(FakeRunner):
        def query(self, sql, operation):
            if sql == "SHOW ROLES;":
                return [{"Name": role} for role in model.managed_roles]
            if sql.startswith("SHOW GRANTS FOR ROLE"):
                return []
            return super().query(sql, operation)

    model = sr.build_model([DEFAULT, AUDIT])
    runner = Runner()
    bootstrap.ensure_roles(runner, False, model)
    assert not any("polaris_audit" in sql for sql in runner.executed)
    assert "catalog polaris_audit is missing; its grants are skipped" in capsys.readouterr().out


def test_the_source_is_accepted_and_refused_like_the_others():
    data = yaml.safe_load(dp.render_template("sales"))
    data["platform_sources"] = {"polaris_audit": {"owner": "read", "developer": "none", "analyst": "none", "writer": "read"}}
    product = dp.parse_product(data, "sales.yaml")
    assert product.platform_source_level("polaris_audit", "owner") == "read"
    data["platform_sources"]["polaris_audit"]["analyst"] = "write"
    with pytest.raises(dp.ProductError, match="analyst must be one of none, read"):
        dp.parse_product(data, "sales.yaml")


# --- Properties (PBT-02, PBT-03, PBT-07) --------------------------------------------------

hex_digests = st.text("0123456789abcdef", min_size=64, max_size=64)
locks = st.builds(
    catalog.DriverLock,
    version=st.from_regex(r"42\.[0-9]{1,2}\.[0-9]{1,2}", fullmatch=True),
    file=st.from_regex(r"postgresql-42\.[0-9]\.[0-9]{1,2}\.jar", fullmatch=True),
    source_url=st.from_regex(r"https://repo1\.maven\.org/[a-z0-9/._-]{1,40}", fullmatch=True),
    sha256=hex_digests,
    license=st.sampled_from(["BSD-2-Clause"]),
    retrieved=st.from_regex(r"20[0-9]{2}-[01][0-9]-[0-3][0-9]", fullmatch=True),
)


@settings(max_examples=100, deadline=None)
@given(locks)
def test_lock_round_trip(lock):
    assert catalog.parse_lock(catalog.render_lock(lock)) == lock


@settings(max_examples=100, deadline=None)
@given(secrets, locks)
def test_properties_round_trip_through_create_catalog_text(password, lock):
    properties = catalog.catalog_properties(password, lock)
    assert sr.parse_catalog_properties("CREATE EXTERNAL CATALOG x\n" + sr.render_catalog_properties(properties)) == properties


@settings(max_examples=100, deadline=None)
@given(secrets, secrets, locks, hex_digests)
def test_fingerprint_changes_exactly_with_password_or_driver(first, second, lock, other):
    assert catalog.fingerprint(first, lock) == catalog.fingerprint(first, lock)
    assert (catalog.fingerprint(first, lock) == catalog.fingerprint(second, lock)) == (first == second)
    changed = dataclasses.replace(lock, sha256=other)
    assert (catalog.fingerprint(first, lock) == catalog.fingerprint(first, changed)) == (other == lock.sha256)


@settings(max_examples=100, deadline=None)
@given(st.dictionaries(st.sampled_from(dp.ROLES), st.sampled_from(dp.PLATFORM_SOURCE_LEVELS), min_size=4))
def test_grants_follow_the_declared_levels(levels):
    data = yaml.safe_load(dp.render_template("sales"))
    data["platform_sources"] = {"polaris_audit": levels}
    product = dp.parse_product(data, "sales.yaml")
    grants = {g for g in bootstrap.role_grants(sr.build_model([DEFAULT, product])) if g.catalog == "polaris_audit"}
    assert grants == {
        grant
        for role, level in levels.items()
        if level == "read"
        for grant in (
            bootstrap.Grant(f"role_sales_{role}", "USAGE", "polaris_audit", "CATALOG"),
            bootstrap.Grant(f"role_sales_{role}", "SELECT", "polaris_audit", "ALL TABLES IN DATABASE audit_export"),
        )
    }
