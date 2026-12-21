#!/usr/bin/env python3
"""OpenMetadata module status (BR-11), run by `scripts/lakehouse.sh openmetadata-status`.

Shows the sync DAG (paused or not, its last run and each task's state) through the Airflow CLI in
the scheduler container, and counts from OpenMetadata's API (tables per environment, dashboards,
pipelines, assets without a domain, data products per domain) with a 10-minute admin token signed
with the module's key.
Prints no secret; a part that can't be read says so and the rest still shows.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DAG_ID = "platform-openmetadata_sync"
SCHEDULER = "lakehouse-local-airflow-scheduler-1"


def airflow(*args: str) -> object | None:
    try:
        result = subprocess.run(["docker", "exec", SCHEDULER, "airflow", *args, "-o", "json"],
                                capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    try:
        return json.loads(result.stdout.strip().splitlines()[-1] if result.stdout.strip() else "null")
    except (json.JSONDecodeError, IndexError):
        return None


def dag_status() -> list[str]:
    lines = []
    details = airflow("dags", "details", DAG_ID)
    if not details:
        return [f"Sync DAG {DAG_ID}: not readable (Airflow stopped, or the module never started)."]
    info = details[0] if isinstance(details, list) and details else details
    # The CLI's JSON gives booleans as strings ("False" is truthy).
    paused = str(info.get("is_paused")).lower() == "true" if isinstance(info, dict) else False
    lines.append(f"Sync DAG {DAG_ID}: {'paused' if paused else 'active'}; schedule daily 03:00 UTC.")
    runs = airflow("dags", "list-runs", DAG_ID) or []
    if not runs:
        lines.append("  No run yet.")
        return lines
    last = runs[0]
    lines.append(f"  Last run {last.get('run_id')}: {last.get('state')} (started {last.get('start_date') or '-'}, ended {last.get('end_date') or '-'}).")
    states = airflow("tasks", "states-for-dag-run", DAG_ID, last["run_id"]) or []
    for task in sorted(states, key=lambda t: t.get("task_id", "")):
        lines.append(f"    {task.get('task_id', '?'):28s} {task.get('state') or 'not run'}")
    return lines


def catalog_counts() -> list[str]:
    spec = importlib.util.spec_from_file_location("bootstrap_openmetadata", ROOT / "infra/openmetadata/bootstrap-openmetadata.py")
    bootstrap = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(bootstrap)  # type: ignore[union-attr]
        om = bootstrap.OpenMetadata(f"http://127.0.0.1:{os.environ.get('OPENMETADATA_HOST_PORT', '8585')}/api", bootstrap.admin_token(), timeout=20)
        lines = ["Catalog:"]
        unassigned = 0
        with_grants: list[dict] = []
        for environment in ("prod", "uat"):
            tables = om.list_all("/v1/tables", service=f"starrocks_{environment}", fields="domains,extension")
            with_grants += tables + om.list_all("/v1/databaseSchemas", service=f"starrocks_{environment}", fields="extension")
            unassigned += sum(1 for t in tables if not t.get("domains"))
            lines.append(f"  StarRocks {environment}: {len(tables)} tables and views")
        dashboards = om.list_all("/v1/dashboards", service="metabase", fields="domains")
        pipelines = om.list_all("/v1/pipelines", service="airflow", fields="domains")
        unassigned += sum(1 for d in dashboards if not d.get("domains"))
        lines.append(f"  Metabase: {len(dashboards)} dashboards")
        lines.append(f"  Airflow: {len(pipelines)} pipelines ({sum(1 for p in pipelines if not p.get('domains'))} without a product, platform DAGs included)")
        lines.append(f"  Tables and dashboards without a product domain: {unassigned}")
        lines.append(access_grants_line(with_grants))
        servers = om.list_all("/v1/mcpServers", service="librechat_mcp", fields="tools")
        applications = [a for a in om.list_all("/v1/aiApplications") if a.get("sourceCode") == "infra/librechat/librechat.yaml"]
        lines.append(agent_catalog_line(servers, applications, om.list_all("/v1/llmModels", service="anthropic")))
        lines += data_product_lines(om)
        return lines
    except Exception as error:  # noqa: BLE001 - a safe message only
        return [f"Catalog: not readable ({type(error).__name__}); is OpenMetadata running?"]


def access_grants_line(entities: list[dict]) -> str:
    """BR-G9: schemas and tables holding the Access grants property, and its manual rows."""
    values = [(e.get("extension") or {}).get("accessGrants") for e in entities]
    held = [v for v in values if isinstance(v, dict)]
    manual = sum(1 for v in held for row in v.get("rows") or [] if isinstance(row, dict) and row.get("Origin") == "manual")
    if not held:
        return "  Access grants: not written yet (task grants)"
    return f"  Access grants: on {len(held)} schemas and tables; {manual} manual row(s) (grants not made by the platform)"


def agent_catalog_line(servers: list[dict], applications: list[dict], models: list[dict]) -> str:
    """BR-A9: the LibreChat data agent, its MCP servers with their tools, and its models."""
    if not servers and not applications:
        return "  Agent catalog: not written yet (task agents; it skips while LibreChat isn't running)"
    tools = sum(len(s.get("tools") or []) for s in servers)
    names = ", ".join(sorted(a.get("displayName") or a["name"] for a in applications)) or "no agent"
    return f"  Agent catalog: {names}; {len(servers)} MCP server(s) with {tools} tool(s); {len(models)} model(s)"


def data_product_lines(om) -> list[str]:
    """Data products per domain; hand-made domains and data products are marked (BR-D6)."""
    managed = "Managed by the lakehouse platform"
    domains = {d["name"]: d for d in om.list_all("/v1/domains")}
    products = om.list_all("/v1/dataProducts", fields="domains")
    by_domain: dict[str, list[str]] = {}
    for product in products:
        domain = ((product.get("domains") or [{}])[0]).get("name", "(no domain)")
        mark = "" if (product.get("description") or "").startswith(managed) else " (hand-made)"
        by_domain.setdefault(domain, []).append(product["name"] + mark)
    lines = ["Domains and data products:"]
    for name in sorted(set(domains) | set(by_domain)):
        domain = domains.get(name, {})
        label = domain.get("displayName") or name
        mark = "" if (domain.get("description") or "").startswith(managed) else " (hand-made)"
        lines.append(f"  {label}{mark}: {', '.join(sorted(by_domain.get(name, []))) or 'no data products'}")
    return lines


def main() -> int:
    for line in dag_status() + catalog_counts():
        print(line)
    return 0


if __name__ == "__main__":
    sys.exit(main())
