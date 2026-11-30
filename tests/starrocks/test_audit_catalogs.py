"""The StarRocks JDBC audit catalogs and their platform-source grants: polaris_audit (intent
20261126-polaris-audit-capture, BR-18 to BR-23) and airflow_audit (intent 20261130-airflow-audit-exposure,
AR-9, AR-12, AR-13, AR-15)."""

import dataclasses
import hashlib

import pytest
import yaml
from hypothesis import given, settings, strategies as st

from starrocks_strategies import ROOT, bootstrap, secrets, sr

catalog = bootstrap.audit_catalogs  # the module the bootstrap uses (one class identity)
POLARIS, AIRFLOW = catalog.POLARIS, catalog.AIRFLOW
SPECS = [POLARIS, AIRFLOW]
LOCK = catalog.verify_driver()
PASSWORD = "a" * 64
dp = sr.data_products
AUDIT = dp.load_product(ROOT / "data-products/audit.yaml")
DEFAULT = dp.load_product(ROOT / "data-products/default.yaml")


class FakeRunner:
    def __init__(self, existing=None, name="polaris_audit"):
        self.existing = existing  # rendered CREATE CATALOG text, or None
        self.name = name
        self.executed = []

    def query(self, sql, operation):
        if sql == "SHOW CATALOGS;":
            return [{"Catalog": "default_catalog"}] + ([{"Catalog": self.name}] if self.existing is not None else [])
        if sql.startswith("SHOW CREATE CATALOG"):
            return [{"Create Catalog": self.existing}]
        raise AssertionError(sql)

    def execute(self, sql, operation):
        self.executed.append(sql)


def shown(properties, name="polaris_audit"):
    """What SHOW CREATE CATALOG prints: the password masked."""
    masked = dict(properties, password="aa******aa")
    return f"CREATE EXTERNAL CATALOG `{name}`\n" + sr.render_catalog_properties(masked)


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
    properties = catalog.catalog_properties(POLARIS, PASSWORD, LOCK)
    assert properties["type"] == "jdbc" and properties["user"] == "polaris_audit_reader"
    assert properties["jdbc_uri"] == "jdbc:postgresql://polaris-db:5432/polaris?sslmode=verify-full&sslrootcert=/run/certs/polaris-db-ca.crt"
    assert properties["driver_url"] == "file:///opt/lakehouse/drivers/postgresql-42.7.14.jar"
    assert properties["driver_class"] == "org.postgresql.Driver"


def test_a_missing_catalog_is_created_and_its_fingerprint_stored(files):
    runner = FakeRunner()
    assert catalog.ensure_catalog(runner, POLARIS, **files) == "created"
    assert len(runner.executed) == 1 and runner.executed[0].startswith("CREATE EXTERNAL CATALOG `polaris_audit`")
    assert catalog.read_state(files["state_file"]) == catalog.fingerprint(POLARIS, PASSWORD, LOCK)
    assert oct(files["state_file"].stat().st_mode & 0o777) == "0o600"
    assert PASSWORD not in files["state_file"].read_text()


def test_an_unchanged_catalog_is_left_alone(files):
    runner = FakeRunner(shown(catalog.catalog_properties(POLARIS, PASSWORD, LOCK)))
    catalog.write_state(catalog.fingerprint(POLARIS, PASSWORD, LOCK), files["state_file"])
    assert catalog.ensure_catalog(runner, POLARIS, **files) == "unchanged"
    assert runner.executed == []


@pytest.mark.parametrize("change", ["password", "property", "no state"])
def test_a_changed_catalog_is_recreated(files, change):
    properties = catalog.catalog_properties(POLARIS, PASSWORD, LOCK)
    stored = catalog.fingerprint(POLARIS, PASSWORD, LOCK)
    if change == "password":
        stored = catalog.fingerprint(POLARIS, "b" * 64, LOCK)
    if change == "property":
        properties = dict(properties, jdbc_uri="jdbc:postgresql://polaris-db:5432/polaris")
    runner = FakeRunner(shown(properties))
    if change != "no state":
        catalog.write_state(stored, files["state_file"])
    assert catalog.ensure_catalog(runner, POLARIS, **files) == "recreated"
    assert runner.executed[0] == "DROP CATALOG `polaris_audit`;" and runner.executed[1].startswith("CREATE EXTERNAL CATALOG")


def test_dry_run_changes_nothing(files):
    runner = FakeRunner()
    assert catalog.ensure_catalog(runner, POLARIS, dry_run=True, **files) == "create (dry run)"
    assert runner.executed == [] and not files["state_file"].exists()


def test_a_tampered_driver_stops_before_any_statement(files, tmp_path):
    (tmp_path / LOCK.file).write_bytes(b"x")
    (tmp_path / "postgresql.lock").write_text(catalog.render_lock(LOCK))
    runner = FakeRunner()
    with pytest.raises(catalog.CatalogError):
        catalog.ensure_catalog(runner, POLARIS, lock_file=tmp_path / "postgresql.lock", **files)
    assert runner.executed == []


def test_the_bootstrap_runs_each_catalog_step_non_fatally_and_grants_after_a_create():
    text = (ROOT / "infra/starrocks/bootstrap-starrocks.py").read_text()
    step = text[text.index("for spec in audit_catalogs.SPECS:\n                try:"):text.index("        if args.runtime_only:\n            return 0")]
    assert "audit_catalogs.ensure_catalog(runner, spec, dry_run=args.dry_run)" in step
    assert 'outcome in ("created", "recreated")' in step and "ensure_roles(runner, args.dry_run)" in step
    # The error is caught inside the loop: one catalog's failure never stops the other (AR-15).
    assert step.index("except sr.StarRocksError") < step.index("if args.runtime_only and changed")
    assert 'print(f"ERROR: StarRocks catalog {spec.name} not set up: {error}", file=sys.stderr)' in step


# --- Grants (BR-21, AR-13, AR-15) -----------------------------------------------------------

NAMES = [spec.name for spec in SPECS]


def test_the_specs_match_the_model_and_product_sources():
    assert tuple(NAMES) == sr.AUDIT_CATALOG_SOURCES
    assert set(NAMES) <= set(dp.PLATFORM_SOURCES)


@pytest.mark.parametrize("name", NAMES)
def test_the_audit_product_grants_usage_to_writer_owner_and_developer_only(name):
    grants = {g for g in bootstrap.role_grants(sr.build_model([DEFAULT, AUDIT])) if g.catalog == name}
    assert grants == {
        grant
        for role in ("owner", "developer", "writer")
        for grant in (
            bootstrap.Grant(f"role_audit_{role}", "USAGE", name, "CATALOG"),
            bootstrap.Grant(f"role_audit_{role}", "SELECT", name, "ALL TABLES IN DATABASE audit_export"),
        )
    }
    # Never the databases' own schemas, never catalog-wide table access.
    assert not any(g.object in ("ALL TABLES IN ALL DATABASES", "ALL DATABASES") or "polaris_schema" in g.object or "public" in g.object for g in grants)


@pytest.mark.parametrize("name", NAMES)
def test_products_without_the_source_get_no_grant_on_the_catalog(name):
    sales = dp.parse_product(yaml.safe_load(dp.render_template("sales")), "sales.yaml")
    assert not any(g.catalog == name for g in bootstrap.role_grants(sr.build_model([DEFAULT, sales])))


@pytest.mark.parametrize("name", NAMES)
def test_the_grants_render_as_statements_starrocks_accepts(name):
    grants = sorted(g for g in bootstrap.role_grants(sr.build_model([DEFAULT, AUDIT])) if g.catalog == name and g.role == "role_audit_owner")
    assert [bootstrap.render_grant(g) for g in grants] == [
        f"SET CATALOG `{name}`;\nGRANT SELECT ON ALL TABLES IN DATABASE `audit_export` TO ROLE `role_audit_owner`;",
        f"GRANT USAGE ON CATALOG `{name}` TO ROLE `role_audit_owner`;",
    ]
    parsed, unknown = bootstrap.parse_role_grants("role_audit_owner", [
        {"Catalog": name, "Grants": f"GRANT USAGE ON CATALOG {name} TO ROLE 'role_audit_owner'"},
        {"Catalog": name, "Grants": "GRANT SELECT ON ALL TABLES IN DATABASE audit_export TO ROLE 'role_audit_owner'"},
    ])
    assert parsed == set(grants) and unknown == []


@pytest.mark.parametrize("missing", [[], ["polaris_audit"], ["airflow_audit"], ["polaris_audit", "airflow_audit"]])
def test_only_the_grants_of_a_missing_catalog_are_skipped(capsys, missing):
    model = sr.build_model([DEFAULT, AUDIT])

    class Runner(FakeRunner):
        def query(self, sql, operation):
            if sql == "SHOW ROLES;":
                return [{"Name": role} for role in model.managed_roles]
            if sql.startswith("SHOW GRANTS FOR ROLE"):
                return []
            if sql == "SHOW CATALOGS;":
                return [{"Catalog": name} for name in ["default_catalog", *NAMES] if name not in missing]
            return super().query(sql, operation)

    runner = Runner()
    bootstrap.ensure_roles(runner, False, model)
    out = capsys.readouterr().out
    for name in NAMES:
        granted = any(f"`{name}`" in sql for sql in runner.executed)
        assert granted == (name not in missing)
        assert (f"catalog {name} is missing; its grants are skipped" in out) == (name in missing)


@pytest.mark.parametrize("name", NAMES)
def test_the_source_is_accepted_and_refused_like_the_others(name):
    data = yaml.safe_load(dp.render_template("sales"))
    data["platform_sources"] = {name: {"owner": "read", "developer": "none", "analyst": "none", "writer": "read"}}
    product = dp.parse_product(data, "sales.yaml")
    assert product.platform_source_level(name, "owner") == "read"
    data["platform_sources"][name]["analyst"] = "write"
    with pytest.raises(dp.ProductError, match="analyst must be one of none, read"):
        dp.parse_product(data, "sales.yaml")


# --- airflow_audit (AR-9, AR-12) ------------------------------------------------------------


def test_the_airflow_catalog_uses_tls_with_verification_and_its_own_login_ca_and_state():
    properties = catalog.catalog_properties(AIRFLOW, PASSWORD, LOCK)
    assert properties["user"] == "airflow_audit_reader"
    assert properties["jdbc_uri"] == "jdbc:postgresql://airflow-postgres:5432/airflow?sslmode=verify-full&sslrootcert=/run/certs/airflow-db-ca.crt"
    assert {k: v for k, v in properties.items() if k not in ("user", "jdbc_uri")} == {
        k: v for k, v in catalog.catalog_properties(POLARIS, PASSWORD, LOCK).items() if k not in ("user", "jdbc_uri")
    }
    assert AIRFLOW.password_file.name == "airflow-audit-reader-password" and AIRFLOW.state_file.name == "airflow-audit-catalog.sha256"


def test_the_airflow_catalog_is_created_recreated_and_left_alone(tmp_path):
    files = {"password_file": tmp_path / "pw", "state_file": tmp_path / "state" / "airflow.sha256"}
    files["password_file"].write_text(PASSWORD + "\n")
    runner = FakeRunner(name="airflow_audit")
    assert catalog.ensure_catalog(runner, AIRFLOW, **files) == "created"
    assert runner.executed[0].startswith("CREATE EXTERNAL CATALOG `airflow_audit`")
    runner = FakeRunner(shown(catalog.catalog_properties(AIRFLOW, PASSWORD, LOCK), "airflow_audit"), "airflow_audit")
    assert catalog.ensure_catalog(runner, AIRFLOW, **files) == "unchanged" and runner.executed == []
    files["password_file"].write_text("c" * 64 + "\n")
    assert catalog.ensure_catalog(runner, AIRFLOW, **files) == "recreated"
    assert runner.executed[0] == "DROP CATALOG `airflow_audit`;"


def test_polaris_keeps_its_properties_fingerprint_and_files():
    """AR-9: generalizing the module must not recreate polaris_audit (same properties and fingerprint input)."""
    assert catalog.catalog_properties(POLARIS, PASSWORD, LOCK) == {
        "type": "jdbc",
        "user": "polaris_audit_reader",
        "password": PASSWORD,
        "jdbc_uri": "jdbc:postgresql://polaris-db:5432/polaris?sslmode=verify-full&sslrootcert=/run/certs/polaris-db-ca.crt",
        "driver_url": "file:///opt/lakehouse/drivers/postgresql-42.7.14.jar",
        "driver_class": "org.postgresql.Driver",
    }
    assert catalog.fingerprint(POLARIS, PASSWORD, LOCK) == hashlib.sha256(f"polaris_audit\0{PASSWORD}\0{LOCK.sha256}".encode()).hexdigest()
    assert POLARIS.password_file == ROOT / ".runtime/credentials/polaris-audit-reader-password"
    assert POLARIS.state_file == ROOT / ".runtime/state/polaris-audit-catalog.sha256"


def test_status_lines_keep_the_polaris_format():
    runner = FakeRunner(existing="x")
    assert catalog.status_line(runner, POLARIS) == "polaris-audit    catalog polaris_audit present"
    assert catalog.status_line(runner, AIRFLOW) == "airflow-audit    catalog airflow_audit missing"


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
@given(st.sampled_from(SPECS), secrets, locks)
def test_properties_round_trip_through_create_catalog_text(spec, password, lock):
    properties = catalog.catalog_properties(spec, password, lock)
    assert sr.parse_catalog_properties("CREATE EXTERNAL CATALOG x\n" + sr.render_catalog_properties(properties)) == properties


@settings(max_examples=100, deadline=None)
@given(st.sampled_from(SPECS), secrets, secrets, locks, hex_digests)
def test_fingerprint_changes_exactly_with_password_driver_or_catalog(spec, first, second, lock, other):
    assert catalog.fingerprint(spec, first, lock) == catalog.fingerprint(spec, first, lock)
    assert (catalog.fingerprint(spec, first, lock) == catalog.fingerprint(spec, second, lock)) == (first == second)
    changed = dataclasses.replace(lock, sha256=other)
    assert (catalog.fingerprint(spec, first, lock) == catalog.fingerprint(spec, first, changed)) == (other == lock.sha256)
    assert catalog.fingerprint(POLARIS, first, lock) != catalog.fingerprint(AIRFLOW, first, lock)


@settings(max_examples=100, deadline=None)
@given(st.dictionaries(st.sampled_from(NAMES), st.dictionaries(st.sampled_from(dp.ROLES), st.sampled_from(dp.PLATFORM_SOURCE_LEVELS), min_size=4), max_size=2))
def test_grants_follow_the_declared_levels(sources):
    data = yaml.safe_load(dp.render_template("sales"))
    data["platform_sources"] = sources
    product = dp.parse_product(data, "sales.yaml")
    grants = {g for g in bootstrap.role_grants(sr.build_model([DEFAULT, product])) if g.catalog in NAMES}
    assert grants == {
        grant
        for name, levels in sources.items()
        for role, level in levels.items()
        if level == "read"
        for grant in (
            bootstrap.Grant(f"role_sales_{role}", "USAGE", name, "CATALOG"),
            bootstrap.Grant(f"role_sales_{role}", "SELECT", name, "ALL TABLES IN DATABASE audit_export"),
        )
    }
