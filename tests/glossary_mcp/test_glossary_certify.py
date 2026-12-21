"""glossary-certify (BR-22): set, remove and renew Certification.Certified from the score, as admin."""

from __future__ import annotations

import importlib.util
import json

from glossary_strategies import GLOSSARY, PROD, ROOT, FakeOpenMetadata, all_terms, column, table
from glossary_mcp import catalog, changes

SPEC = importlib.util.spec_from_file_location("glossary_certify", ROOT / "scripts/operations/glossary-certify.py")
certify = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(certify)
NOW = 1_800_000_000_000
DAY = 24 * 3600 * 1000


class Recording(FakeOpenMetadata):
    def patch(self, path: str, operations: list[dict]) -> None:
        raw = next(t for t in self.tables.values() if t["id"] == path.rsplit("/", 1)[1])
        self.patches.append((raw["name"], [o["op"] for o in operations]))
        updated = changes.apply_ops(raw, operations)
        if "certification" in updated and "expiryDate" not in updated["certification"]:
            updated["certification"]["expiryDate"] = NOW + 30 * DAY
        self.tables[raw["fullyQualifiedName"]] = updated


def world() -> Recording:
    key = f"{GLOSSARY}.order key"
    good = table("good", [column("a", description=all_terms()[key]["description"], tags=[key])])
    gone_bad = table("gone_bad", [column("a"), column("b")], certified_expiry=NOW + 20 * DAY)
    expiring = table("expiring", [column("a", description=all_terms()[key]["description"], tags=[key])], certified_expiry=NOW + 2 * DAY)
    other = table("other", [column("a")], product="audit")
    fake = Recording([good, gone_bad, expiring, other], list(all_terms().values()))
    fake.patches = []
    return fake


def test_dry_run_changes_nothing(capsys):
    fake = world()
    assert certify.main(["default", "--dry-run"], client=fake, now_ms=NOW) == 0
    out = capsys.readouterr().out
    assert fake.patches == [] and "Would certify product default in prod" in out
    assert "set    starrocks_prod.lakehouse.default_lh.good" in out and "remove starrocks_prod.lakehouse.default_lh.gone_bad" in out
    assert "renew  starrocks_prod.lakehouse.default_lh.expiring" in out and "other" not in out


def test_run_sets_removes_and_renews():
    fake = world()
    assert certify.main(["default"], client=fake, now_ms=NOW) == 0
    assert sorted(fake.patches) == [("expiring", ["add"]), ("expiring", ["remove"]), ("gone_bad", ["remove"]), ("good", ["add"])]
    tables = {t["name"]: catalog.table_from_json(t) for t in fake.tables.values()}
    assert tables["good"].certification == catalog.CERTIFIED and tables["gone_bad"].certification is None
    assert tables["expiring"].certification_expiry == NOW + 30 * DAY
    assert json.dumps(certify.CERTIFIED_LABEL["tagFQN"]) == '"Certification.Certified"'
    fake.patches.clear()
    certify.main(["default"], client=fake, now_ms=NOW)  # a second run changes nothing
    assert fake.patches == []
