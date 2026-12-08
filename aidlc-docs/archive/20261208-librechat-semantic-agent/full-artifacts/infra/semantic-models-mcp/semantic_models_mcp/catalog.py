"""Products, their repositories and environment names, from the platform's product files.

The product files are read through ``data_products.py``, the platform's single loader,
mounted next to them. Only ``prod`` and ``uat`` are served: they are the environments
with a branch in the product file.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .rewrite import Prefix

ENVIRONMENTS = ("prod", "uat")


@dataclass(frozen=True)
class Source:
    """One product's semantic models in one environment."""

    product: str
    environment: str
    url: str
    branch: str
    mapping: dict[Prefix, Prefix]

    @property
    def key(self) -> str:
        return f"{self.product}/{self.environment}"


@dataclass(frozen=True)
class Catalog:
    sources: tuple[Source, ...]
    skipped: tuple[str, ...]  # products without a repository

    def for_environment(self, environment: str) -> list[Source]:
        return [source for source in self.sources if source.environment == environment]


def environment_mapping(product, environment: str) -> dict[Prefix, Prefix]:
    """Production prefixes of ``product`` mapped to ``environment``'s (identity for prod)."""
    prod = product.environment("prod")
    target = product.environment(environment)
    return {
        Prefix.of(prod.catalog, prod.namespace): Prefix.of(target.catalog, target.namespace),
        Prefix.of("default_catalog", prod.mv_database): Prefix.of("default_catalog", target.mv_database),
    }


def load_catalog(products_dir: Path, data_products_module) -> Catalog:
    """Every registered product with a repository, as one source per served environment."""
    products = data_products_module.load_all(products_dir)
    sources: list[Source] = []
    skipped: list[str] = []
    for product in products:
        if product.repo is None:
            skipped.append(product.name)
            continue
        branches = {"prod": product.repo.prod_branch, "uat": product.repo.uat_branch}
        for environment in ENVIRONMENTS:
            sources.append(Source(product.name, environment, product.repo.url, branches[environment],
                                  environment_mapping(product, environment)))
    return Catalog(tuple(sources), tuple(skipped))


def check_environment(environment: str) -> str | None:
    """An error message for an unknown environment, else None."""
    if environment in ENVIRONMENTS:
        return None
    return f"Unknown environment {environment!r}. Valid environments: {', '.join(ENVIRONMENTS)}."
