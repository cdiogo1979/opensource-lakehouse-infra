"""Glossary setup, I/O part (unit 1 of intent 20261221-openmetadata-glossary-stewardship).

Called by the access sync right after its classifications, as ``lakehouse-sync-bot`` (admin).
Reads the relation setting, the ``glossaryTerm`` type and the classifications (with
OpenMetadata's ``Certification``, which only gets the ``Certified`` tag), plans with
``glossary_setup_model`` and writes only what differs: the whole relation list in one request
(SR-8), one ``PUT /v1/metadata/types/{id}`` per property to add or update (add-or-update), and
classifications and tags by ``PUT``, and ``GlossaryTermApprovalWorkflow`` with the deprecation step
by one ``PUT`` of the workflow as read (SR-10). Terms are read only when an enum value would be
dropped, to keep the values still in use (SR-4).
"""

from __future__ import annotations

from . import glossary_setup_model as gsm
from .om_client import OpenMetadata, OpenMetadataError

SETTING_PATH = f"/v1/system/settings/{gsm.RELATION_SETTING}"


class GlossarySetup:
    def __init__(self, om: OpenMetadata, product_names) -> None:
        self.om = om
        self.desired = gsm.desired_setup(product_names)

    # Read ---------------------------------------------------------------------------------------
    def read(self) -> tuple[gsm.Current, dict, dict]:
        """The model's current state, the setting as read and the ``glossaryTerm`` type."""
        setting = self.om.get(SETTING_PATH)
        term_type = self.om.get(f"/v1/metadata/types/name/{gsm.TERM_TYPE}", fields="customProperties")
        properties = {p["name"]: gsm.property_from_type(p) for p in term_type.get("customProperties") or []}  # type: ignore[union-attr]
        classifications = {}
        for spec in self.desired.classifications:
            found = self.om.get_or_none(f"/v1/classifications/name/{spec.name}")
            if found is not None:
                tags = frozenset(t["name"] for t in self.om.list_all("/v1/tags", parent=spec.name))
                classifications[spec.name] = gsm.CurrentClassification(found.get("description") or "", bool(found.get("mutuallyExclusive")), tags)
        relation_types = tuple(((setting or {}).get("config_value") or {}).get("relationTypes") or ())  # type: ignore[union-attr]
        workflow = self.om.get_or_none(f"{gsm.WORKFLOW_PATH}/name/{gsm.WORKFLOW}")
        return gsm.Current(relation_types, properties, classifications, workflow), setting, term_type  # type: ignore[return-value]

    def used_values(self, current: gsm.Current) -> dict[tuple[str, str], int]:
        """Terms per (property, value), only for values a run would drop."""
        pairs = gsm.removed_values(self.desired, current)
        if not pairs:
            return {}
        counts: dict[tuple[str, str], int] = {}
        names = {name for name, _ in pairs}
        for term in self.om.list_all("/v1/glossaryTerms", fields="extension"):
            for name in names:
                value = (term.get("extension") or {}).get(name)
                for item in value if isinstance(value, list) else [value] if value else []:
                    counts[(name, item)] = counts.get((name, item), 0) + 1
        return counts

    # Plan and apply -----------------------------------------------------------------------------
    def plan(self) -> list[gsm.SetupChange]:
        current, _, _ = self.read()
        return gsm.plan_setup(self.desired, current, self.used_values(current))

    def apply(self) -> list[gsm.SetupChange]:
        current, setting, term_type = self.read()
        used = self.used_values(current)
        changes = gsm.plan_setup(self.desired, current, used)
        writes = {(c.kind, c.name) for c in changes if c.action in gsm.SETUP_WRITES}
        if any(kind == "relation_type" for kind, _ in writes):
            value = dict(setting.get("config_value") or {})
            value["relationTypes"] = gsm.merge_relation_types(current.relation_types, self.desired.relation_types)
            self.om.put("/v1/system/settings", {"config_type": gsm.RELATION_SETTING, "config_value": value})
        if any(kind == "property" for kind, _ in writes):
            field_types = {t["name"]: t["id"] for t in self.om.get("/v1/metadata/types", category="field", limit=100).get("data") or []}  # type: ignore[union-attr]
            for spec in self.desired.properties:
                if ("property", spec.name) in writes:
                    have = current.properties.get(spec.name)
                    values = gsm.target_values(spec, have, used)
                    try:
                        self.om.put(f"/v1/metadata/types/{term_type['id']}", gsm.property_body(spec, values, field_types[spec.type_name]))
                    except OpenMetadataError as error:
                        dropped = [v for v in (have.values or ()) if v not in (values or ())] if have else []
                        if not dropped or error.status != 400:
                            raise
                        # OpenMetadata may refuse to drop enum values: keep them, report, go on (SR-4).
                        changes = [c for c in changes if (c.kind, c.name) != ("property", spec.name) or c.action != "update"]
                        changes.append(gsm.SetupChange("property", spec.name, "keep", f"OpenMetadata refused removing {', '.join(dropped)}"))
        for spec in self.desired.classifications:
            if spec.owned and ("classification", spec.name) in writes:
                classification = self.om.put("/v1/classifications", {"name": spec.name, "description": spec.description, "mutuallyExclusive": True})
                if (classification.get("description") or "") != spec.description:  # type: ignore[union-attr]  # PUT keeps a description
                    self.om.patch(f"/v1/classifications/{classification['id']}",  # type: ignore[index]
                                  [{"op": "replace", "path": "/description", "value": spec.description}])
            for tag, meaning in spec.tags:
                if ("tag", f"{spec.name}.{tag}") in writes:
                    self.om.put("/v1/tags", {"classification": spec.name, "name": tag, "description": f"{gsm.MANAGED}: {meaning}"})
        if ("workflow_step", gsm.WORKFLOW) in writes:
            self.om.put(gsm.WORKFLOW_PATH, gsm.workflow_body(current.workflow))  # type: ignore[arg-type]
        return changes
