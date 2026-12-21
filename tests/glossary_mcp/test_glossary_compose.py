"""Compose wiring of glossary-mcp (unit 2 infrastructure design, Q1 A)."""

from __future__ import annotations

import pytest

from glossary_strategies import ROOT

yaml = pytest.importorskip("yaml")  # the host suite runs it; the server image has no PyYAML

LIBRECHAT = yaml.safe_load((ROOT / "compose.librechat.yml").read_text())
OPENMETADATA = yaml.safe_load((ROOT / "compose.openmetadata.yml").read_text())


def test_the_openmetadata_network_is_declared_the_same_in_both_modules():
    """Either module may create it; Compose refuses a network whose declaration differs."""
    assert LIBRECHAT["networks"]["openmetadata-web"] == OPENMETADATA["networks"]["openmetadata-web"]
    assert LIBRECHAT["networks"]["openmetadata-web"]["name"] == "lakehouse-local_openmetadata-web"


def test_glossary_mcp_holds_no_secret_and_reaches_only_openmetadata():
    service = LIBRECHAT["services"]["glossary-mcp"]
    assert set(service["networks"]) == {"librechat", "openmetadata-web"}
    assert "volumes" not in service and "env_file" not in service and "ports" not in service
    environment = service["environment"]
    assert environment["GLOSSARY_MCP_OPENMETADATA_URL"] == "http://openmetadata:8585/api"
    assert environment["GLOSSARY_MCP_ALLOWED_HOSTS"] == "glossary-mcp:8000"
    assert not [k for k in environment if "TOKEN" in k or "SECRET" in k or "PASSWORD" in k]


def test_started_and_shown_with_the_librechat_module():
    lakehouse = (ROOT / "scripts/lakehouse.sh").read_text()
    assert "LIBRECHAT_SERVICES=(librechat-mongodb semantic-models-mcp starrocks-mcp glossary-mcp librechat)" in lakehouse
    assert "glossary-certify)" in lakehouse and "scripts/operations/glossary-certify.py" in lakehouse
