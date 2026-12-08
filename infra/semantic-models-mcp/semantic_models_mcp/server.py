"""MCP server (Streamable HTTP) that serves the data products' semantic models to the agent.

Tools are read-only and touch no database: ``list_models`` and ``describe_model``.
Settings (environment variables):
  LAKEHOUSE_DATA_PRODUCTS_DIR      product files (mounted read-only)
  LAKEHOUSE_DATA_PRODUCTS_MODULE   path of data_products.py (mounted read-only)
  SEMANTIC_MODELS_CACHE_DIR        where the copies live (a volume)
  SEMANTIC_MODELS_REFRESH_SECONDS  refresh interval, default 900, minimum 60
  SEMANTIC_MODELS_MAX_CHARS        cap of a description, default 40000
  SEMANTIC_MODELS_ALLOWED_HOSTS    Host headers accepted, comma-separated
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

from .catalog import load_catalog
from .describe import describe_model_text, list_models_text
from .fetch import ModelStore

INSTRUCTIONS = (
    "Semantic models of the lakehouse data products: tables, fields, joins, metrics and known-good "
    "StarRocks SQL examples. Call list_models first, then describe_model for the model and, when "
    "needed, one dataset. Names are already rewritten to the chosen environment (default uat)."
)


def setting_int(name: str, default: int, minimum: int) -> int:
    raw = os.environ.get(name, "")
    try:
        value = int(raw) if raw else default
    except ValueError:
        raise SystemExit(f"{name} must be an integer") from None
    if value < minimum:
        raise SystemExit(f"{name} must be at least {minimum}")
    return value


def load_data_products_module(path: Path):
    spec = importlib.util.spec_from_file_location("data_products", path)
    if spec is None or spec.loader is None:
        raise SystemExit(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["data_products"] = module
    spec.loader.exec_module(module)
    return module


def build_server(store: ModelStore, max_chars: int):
    from mcp.server.mcpserver import MCPServer
    from starlette.requests import Request
    from starlette.responses import JSONResponse

    server = MCPServer(name="lakehouse-semantic-models", instructions=INSTRUCTIONS)

    @server.tool(description="List the semantic models of every data product for an environment ('uat' default, or 'prod'), "
                             "with their datasets and tables, and when each product's copy was last refreshed.")
    def list_models(environment: str = "uat") -> str:
        return list_models_text(store.states(environment), environment)

    @server.tool(description="Describe one semantic model ('product/model', for example 'default/tpch') for an environment: "
                             "instructions, known-good SQL examples, datasets, relationships (join keys) and metrics. "
                             "Pass dataset to get one dataset's fields with types, expressions and descriptions.")
    def describe_model(model: str, environment: str = "uat", dataset: str | None = None) -> str:
        return describe_model_text(store.states(environment), model, environment, dataset, max_chars)

    @server.custom_route("/healthz", methods=["GET"], include_in_schema=False)
    async def healthz(_request: Request) -> JSONResponse:
        loaded = store.any_loaded()
        return JSONResponse({"loaded": loaded}, status_code=200 if loaded else 503)

    return server


def main() -> None:
    products_dir = Path(os.environ.get("LAKEHOUSE_DATA_PRODUCTS_DIR", "/opt/lakehouse/data-products"))
    module_path = Path(os.environ.get("LAKEHOUSE_DATA_PRODUCTS_MODULE", "/opt/lakehouse/products/data_products.py"))
    cache_dir = Path(os.environ.get("SEMANTIC_MODELS_CACHE_DIR", "/var/cache/semantic-models"))
    interval = setting_int("SEMANTIC_MODELS_REFRESH_SECONDS", 900, 60)
    max_chars = setting_int("SEMANTIC_MODELS_MAX_CHARS", 40000, 2000)
    allowed_hosts = [h.strip() for h in os.environ.get("SEMANTIC_MODELS_ALLOWED_HOSTS", "semantic-models-mcp:8000").split(",") if h.strip()]

    catalog = load_catalog(products_dir, load_data_products_module(module_path))
    for name in catalog.skipped:
        print(f"Product {name} has no repository; it has no semantic models to serve.", flush=True)
    store = ModelStore(list(catalog.sources), cache_dir)
    store.start_refresher(interval)
    server = build_server(store, max_chars)

    import anyio
    from mcp.server.transport_security import TransportSecuritySettings

    security = TransportSecuritySettings(enable_dns_rebinding_protection=True, allowed_hosts=allowed_hosts + ["127.0.0.1:8000", "localhost:8000"], allowed_origins=[])
    anyio.run(lambda: server.run_streamable_http_async(host="0.0.0.0", port=8000, transport_security=security))


if __name__ == "__main__":
    main()
