"""Glossary setup through the access sync, against the fake OpenMetadata (unit 1, FR-14, SR-1, SR-2, SR-4, SR-8)."""

from __future__ import annotations

from test_access_sync import BUILT_IN_RELATIONS, MEMBERS, FakeOpenMetadata, platform, products

from lakehouse_openmetadata import glossary_setup_model as gsm
from lakehouse_openmetadata.access import AccessSync
from lakehouse_openmetadata.glossary_setup import GlossarySetup

NAMES = sorted(p.name for p in products())


def term_properties(om: FakeOpenMetadata) -> dict[str, dict]:
    return {p["name"]: p for p in om.entity_types["glossaryTerm"]["customProperties"]}


def test_first_run_sets_everything_up_and_a_second_writes_nothing():
    om = platform(FakeOpenMetadata())
    report = AccessSync(om, products(), MEMBERS).run()
    assert report["glossary_setup_changes"] == 24
    relations = om.relation_setting["config_value"]["relationTypes"]
    assert relations[:10] == BUILT_IN_RELATIONS
    assert [r["name"] for r in relations[10:]] == ["identifies", "identifiedBy", "measureOf", "hasMeasure", "replacedBy", "replaces"]
    props = term_properties(om)
    assert props["coreOf"]["customPropertyConfig"]["config"]["values"] == NAMES
    assert props["formula"]["propertyType"]["name"] == "string" and props["allowedValues"]["propertyType"]["name"] == "markdown"
    tags = {t["name"] for t in om.store["tags"].values() if t["classification"] == gsm.LAYER}
    assert tags == {"Bronze", "Silver", "Gold"}
    lifecycle = {t["name"] for t in om.store["tags"].values() if t["classification"] == gsm.LIFECYCLE}
    assert lifecycle == {"Active", "EOL", "Obsolete"}
    assert om.find("classifications", gsm.LIFECYCLE)["mutuallyExclusive"] is True
    assert om.find("classifications", gsm.COLUMN_STATUS)["mutuallyExclusive"] is True
    certification = {t["name"] for t in om.store["tags"].values() if t["classification"] == gsm.CERTIFICATION}
    assert certification == {"Bronze", "Silver", "Gold", "Certified"}
    assert om.find("classifications", gsm.CERTIFICATION)["description"] == "Certification."

    om.writes.clear()
    assert GlossarySetup(om, NAMES).apply() == []
    assert om.writes == []


def test_built_ins_and_a_hand_made_relation_type_are_kept():
    om = platform(FakeOpenMetadata())
    hand = {"name": "replaces", "description": "Our own.", "isSystemDefined": False}
    om.relation_setting["config_value"]["relationTypes"].append(hand)
    changes = GlossarySetup(om, NAMES).apply()
    relations = om.relation_setting["config_value"]["relationTypes"]
    assert hand in relations and relations[:10] == BUILT_IN_RELATIONS
    assert [r["name"] for r in relations].count("replaces") == 1
    assert gsm.SetupChange("relation_type", "replaces", "conflict", "exists and is not managed") in changes


def test_a_removed_product_keeps_its_core_value_while_a_term_uses_it():
    om = platform(FakeOpenMetadata())
    GlossarySetup(om, NAMES + ["old"]).apply()
    glossary = om.add("glossaries", {"name": "g"})
    term = om.add("glossaryTerms", {"name": "t", "glossary": glossary["id"], "extension": {"coreOf": ["old"]}})
    changes = GlossarySetup(om, NAMES).apply()
    assert [c.action for c in changes] == ["keep"]
    assert term_properties(om)["coreOf"]["customPropertyConfig"]["config"]["values"] == NAMES + ["old"]
    del om.store["glossaryTerms"][term["id"]]
    assert [(c.action, c.detail) for c in GlossarySetup(om, NAMES).apply()] == [("update", "remove old")]
    assert term_properties(om)["coreOf"]["customPropertyConfig"]["config"]["values"] == NAMES


def test_dry_run_lists_the_setup_and_writes_nothing():
    om = platform(FakeOpenMetadata())
    report = AccessSync(om, products(), MEMBERS, dry_run=True).run()
    assert om.writes == []
    assert "create glossary relation type identifies" in report["glossary_setup_changes"]
    assert "create glossary tag LakehouseLayer.Gold" in report["glossary_setup_changes"]
    assert "create glossary tag LakehouseLifecycle.EOL" in report["glossary_setup_changes"]


def test_status_line_reads_the_same_state():
    om = platform(FakeOpenMetadata())
    setup = GlossarySetup(om, NAMES)
    assert gsm.status_line(setup.read()[0]).startswith("Glossary setup: 24 item(s)")
    setup.apply()
    assert gsm.status_line(setup.read()[0]).startswith("Glossary setup: ok")


def test_status_script_prints_the_glossary_setup_line():
    import importlib.util

    from om_strategies import ROOT

    spec = importlib.util.spec_from_file_location("openmetadata_status_for_glossary", ROOT / "scripts/operations/openmetadata-status.py")
    status = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(status)
    om = platform(FakeOpenMetadata())
    assert status.glossary_setup_line(om).startswith("  Glossary setup: 24 item(s)")
    GlossarySetup(om, NAMES).apply()
    assert status.glossary_setup_line(om).startswith("  Glossary setup: ok")


def test_a_refused_enum_value_removal_is_reported_and_the_run_goes_on():
    from lakehouse_openmetadata.om_client import OpenMetadataError

    om = platform(FakeOpenMetadata())
    GlossarySetup(om, NAMES + ["old"]).apply()
    put = om.put

    def refuse_shrink(path, body):
        if path.startswith("/v1/metadata/types/") and body["name"] == "coreOf":
            raise OpenMetadataError("PUT", path, 400)
        return put(path, body)

    om.put = refuse_shrink
    changes = GlossarySetup(om, NAMES).apply()
    assert changes == [gsm.SetupChange("property", "coreOf", "keep", "OpenMetadata refused removing old")]
    assert term_properties(om)["coreOf"]["customPropertyConfig"]["config"]["values"] == NAMES + ["old"]


def test_the_sync_adds_the_deprecation_step_once_and_puts_it_back_when_lost():
    """SR-10: the workflow, not the Steward, sets Deprecated (trial T-9); the sync keeps its step in place."""
    om = platform(FakeOpenMetadata())
    AccessSync(om, products(), MEMBERS).run()
    workflow = om.workflows[gsm.WORKFLOW]
    assert [n["name"] for n in workflow["nodes"]][-3:] == [gsm.CHECK_NODE, gsm.SET_NODE, gsm.END_NODE]
    assert workflow["trigger"]["config"]["exclude"] == ["entityStatus"]
    om.writes.clear()
    assert GlossarySetup(om, NAMES).apply() == [] and om.writes == []
    # Someone resets the workflow in OpenMetadata's screens: the next sync adds the step again.
    workflow["nodes"], workflow["edges"] = gsm.without_step(workflow["nodes"], workflow["edges"])
    changes = GlossarySetup(om, NAMES).apply()
    assert [(c.kind, c.action) for c in changes] == [("workflow_step", "create")]
    assert om.writes == [("PUT", "governance")]
