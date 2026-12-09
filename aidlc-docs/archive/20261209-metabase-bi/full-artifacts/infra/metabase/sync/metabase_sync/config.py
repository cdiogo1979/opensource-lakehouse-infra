"""Settings of the sync, from the environment and mounted files (C2)."""

from __future__ import annotations

import importlib.util
import os
import sys
from dataclasses import dataclass
from pathlib import Path

MINIMUM_INTERVAL = 60


class ConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    metabase_url: str
    keycloak_url: str
    api_key_file: Path
    client_secret_file: Path
    products_dir: Path
    products_module: Path
    state_dir: Path
    interval_seconds: int
    realm: str = "lakehouse"
    client_id: str = "metabase-sync"

    @property
    def state_file(self) -> Path:
        return self.state_dir / "state.json"

    @property
    def cache_dir(self) -> Path:
        return self.state_dir / "models"


def interval(raw: str | None, default: int = 900) -> int:
    try:
        value = int(raw) if raw else default
    except ValueError:
        raise ConfigError("METABASE_SYNC_SECONDS must be an integer") from None
    if value < MINIMUM_INTERVAL:
        raise ConfigError(f"METABASE_SYNC_SECONDS must be at least {MINIMUM_INTERVAL}")
    return value


def from_environment(environ: dict[str, str] | None = None) -> Settings:
    env = os.environ if environ is None else environ
    return Settings(
        metabase_url=env.get("METABASE_URL", "http://metabase:3000"),
        keycloak_url=env.get("KEYCLOAK_URL", "http://keycloak:8080"),
        api_key_file=Path(env.get("METABASE_API_KEY_FILE", "/run/secrets/metabase_api_key")),
        client_secret_file=Path(env.get("METABASE_SYNC_CLIENT_SECRET_FILE", "/run/secrets/metabase_sync_client_secret")),
        products_dir=Path(env.get("LAKEHOUSE_DATA_PRODUCTS_DIR", "/opt/lakehouse/data-products")),
        products_module=Path(env.get("LAKEHOUSE_DATA_PRODUCTS_MODULE", "/opt/lakehouse/products/data_products.py")),
        state_dir=Path(env.get("METABASE_SYNC_STATE_DIR", "/var/lib/metabase-sync")),
        interval_seconds=interval(env.get("METABASE_SYNC_SECONDS")),
    )


def read_secret(path: Path) -> str:
    if path.is_symlink() or not path.is_file():
        raise ConfigError(f"Protected file is unavailable: {path.name}")
    value = path.read_text(encoding="utf-8").strip()
    if not value:
        raise ConfigError(f"Protected file is empty: {path.name}")
    return value


def load_data_products(path: Path):
    """The platform's product loader, mounted read-only next to the product files."""
    if "data_products" in sys.modules:
        return sys.modules["data_products"]
    spec = importlib.util.spec_from_file_location("data_products", path)
    if spec is None or spec.loader is None:
        raise ConfigError(f"cannot load {path.name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules["data_products"] = module
    spec.loader.exec_module(module)
    return module
