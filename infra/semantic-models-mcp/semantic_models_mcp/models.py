"""Parse and validate Apache Ossie semantic model documents.

Only the structure the agent relies on is checked: the model's name, its datasets with
three-part sources and named fields, and relationships between existing datasets. Other
keys pass through unchanged.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

_NAME = re.compile(r"[a-z][a-z0-9_]*")
_IDENTIFIER = r"(?:`[^`]+`|[A-Za-z_][A-Za-z0-9_$]*)"
_SOURCE = re.compile(rf"{_IDENTIFIER}\.{_IDENTIFIER}\.{_IDENTIFIER}")


class ModelError(ValueError):
    """A model file that cannot be used; the message names the problem, not the content."""


@dataclass(frozen=True)
class Model:
    id: str
    product: str
    path: str
    document: dict[str, Any]

    @property
    def name(self) -> str:
        return self.document["name"]


def validate(document: Any) -> dict[str, Any]:
    """Return the document if it has the structure the agent needs, else raise ModelError."""
    if not isinstance(document, dict):
        raise ModelError("the file is not a YAML mapping")
    if not isinstance(document.get("version"), str):
        raise ModelError("'version' must be a string")
    name = document.get("name")
    if not isinstance(name, str) or not _NAME.fullmatch(name):
        raise ModelError("'name' must match [a-z][a-z0-9_]*")
    datasets = document.get("datasets")
    if not isinstance(datasets, list) or not datasets:
        raise ModelError("'datasets' must be a non-empty list")
    names: set[str] = set()
    for index, dataset in enumerate(datasets):
        where = f"datasets[{index}]"
        if not isinstance(dataset, dict) or not isinstance(dataset.get("name"), str) or not dataset["name"]:
            raise ModelError(f"{where} needs a 'name'")
        if dataset["name"] in names:
            raise ModelError(f"dataset {dataset['name']!r} is defined twice")
        names.add(dataset["name"])
        source = dataset.get("source")
        if not isinstance(source, str) or not _SOURCE.fullmatch(source.strip()):
            raise ModelError(f"dataset {dataset['name']!r} needs a 'source' of the form catalog.database.table")
        fields = dataset.get("fields")
        if not isinstance(fields, list) or any(not isinstance(f, dict) or not isinstance(f.get("name"), str) for f in fields):
            raise ModelError(f"dataset {dataset['name']!r} needs a list of 'fields', each with a 'name'")
    relationships = document.get("relationships")
    if relationships is None:
        relationships = []
    if not isinstance(relationships, list):
        raise ModelError("'relationships' must be a list")
    for index, relation in enumerate(relationships):
        if not isinstance(relation, dict):
            raise ModelError(f"relationships[{index}] must be a mapping")
        for key in ("from", "to"):
            if relation.get(key) not in names:
                raise ModelError(f"relationships[{index}] '{key}' must name a dataset of this model")
        for key in ("from_columns", "to_columns"):
            columns = relation.get(key)
            if not isinstance(columns, list) or not columns or not all(isinstance(c, str) for c in columns):
                raise ModelError(f"relationships[{index}] needs a non-empty '{key}' list")
    return document


def parse_text(text: str) -> dict[str, Any]:
    try:
        document = yaml.safe_load(text)
    except yaml.YAMLError as error:
        mark = getattr(error, "problem_mark", None)
        where = f" at line {mark.line + 1}" if mark is not None else ""
        raise ModelError(f"not valid YAML{where}") from None
    return validate(document)


def load_models(product: str, root: Path) -> tuple[list[Model], list[tuple[str, str]]]:
    """Valid models under ``root/semantic_models`` and (relative path, reason) for the rest."""
    models: list[Model] = []
    errors: list[tuple[str, str]] = []
    base = root / "semantic_models"
    if not base.is_dir():
        return models, errors
    files = sorted(p for p in base.rglob("*") if p.suffix in (".yml", ".yaml") and p.is_file() and not p.is_symlink())
    seen: dict[str, str] = {}
    for path in files:
        relative = path.relative_to(root).as_posix()
        try:
            document = parse_text(path.read_text(encoding="utf-8"))
        except (ModelError, UnicodeDecodeError, OSError) as error:
            errors.append((relative, str(error) if isinstance(error, ModelError) else "unreadable file"))
            continue
        model_id = f"{product}/{document['name']}"
        if model_id in seen:
            # Every file of a duplicated name is refused, so no copy is picked at random.
            errors.append((relative, f"model name {document['name']!r} is also defined in {seen[model_id]}"))
            if any(m.id == model_id for m in models):
                errors.append((seen[model_id], f"model name {document['name']!r} is also defined in {relative}"))
                models = [m for m in models if m.id != model_id]
            continue
        seen[model_id] = relative
        models.append(Model(model_id, product, relative, document))
    return models, errors
