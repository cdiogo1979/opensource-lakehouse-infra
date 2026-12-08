"""Text the tools return: model lists and model descriptions, rewritten to an environment."""

from __future__ import annotations

import datetime as _dt
from typing import Any

from .catalog import check_environment
from .fetch import CopyState
from .models import Model
from .rewrite import contains_prefix, rewrite_value

DESCRIPTION_PREVIEW = 300


def _when(timestamp: float | None) -> str:
    if timestamp is None:
        return "never"
    return _dt.datetime.fromtimestamp(timestamp, _dt.timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _short(text: Any, limit: int = DESCRIPTION_PREVIEW) -> str:
    value = " ".join(str(text or "").split())
    return value if len(value) <= limit else value[: limit - 1] + "…"


def rewritten(model: Model, state: CopyState) -> dict[str, Any]:
    return rewrite_value(model.document, state.source.mapping)


def list_models_text(states: list[CopyState], environment: str) -> str:
    error = check_environment(environment)
    if error:
        return error
    lines = [f"# Semantic models for environment `{environment}`", ""]
    if not states:
        return "No data product with a repository is registered."
    for state in sorted(states, key=lambda s: s.source.product):
        source = state.source
        status = f"commit {state.commit[:12]}, refreshed {_when(state.refreshed_at)}" if state.loaded else "not loaded yet"
        lines.append(f"## Product `{source.product}` (branch `{source.branch}`; {status})")
        if state.last_error:
            lines.append(f"- Last refresh failed: {state.last_error}" + (" (showing the last good copy)" if state.loaded else ""))
        for model in state.models:
            document = rewritten(model, state)
            tables = ", ".join(f"`{d['source']}`" for d in document["datasets"])
            lines.append(f"- **{model.id}**: {_short(document.get('description'))}")
            lines.append(f"  - datasets: {', '.join(d['name'] for d in document['datasets'])}")
            lines.append(f"  - tables: {tables}")
        for path, reason in state.invalid:
            lines.append(f"- invalid file `{path}`: {reason}")
        if state.loaded and not state.models and not state.invalid:
            lines.append("- no semantic models in this branch")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _find(states: list[CopyState], model_id: str) -> tuple[Model, CopyState] | None:
    for state in states:
        for model in state.models:
            if model.id == model_id:
                return model, state
    return None


def _expression(value: Any) -> str:
    """The SQL of an Ossie expression ({sql: ...}, or a plain string)."""
    if isinstance(value, dict):
        value = value.get("sql", "")
    return " ".join(str(value or "").split())


def _field_line(field: dict[str, Any]) -> str:
    parts = [f"`{field['name']}`"]
    if field.get("datatype"):
        parts.append(str(field["datatype"]))
    if "dimension" in field:
        dimension = field.get("dimension")
        parts.append("time dimension" if isinstance(dimension, dict) and dimension.get("is_time") else "dimension")
    expression = _expression(field.get("expression"))
    if expression and expression != field["name"]:
        parts.append(f"expression `{expression}`")
    text = ", ".join(parts)
    if field.get("description"):
        text += f": {_short(field['description'], 400)}"
    return f"  - {text}"


def _metrics(metrics: Any) -> list[str]:
    lines = []
    for metric in metrics or []:
        if isinstance(metric, dict):
            expression = _expression(metric.get("expression"))
            lines.append(f"- `{metric.get('name')}`: `{expression}`" + (f": {_short(metric.get('description'), 300)}" if metric.get("description") else ""))
    return lines


def _ai_context(context: Any, heading: str) -> list[str]:
    if not isinstance(context, dict):
        return []
    lines = []
    if context.get("instructions"):
        lines += [f"{heading} Instructions", "", str(context["instructions"]).strip(), ""]
    examples = context.get("examples") or []
    if examples:
        lines += [f"{heading} Known-good examples", ""]
        for example in examples:
            lines += ["```sql" if "SELECT" in str(example).upper() else "```", str(example).strip(), "```", ""]
    return lines


def describe_model_text(states: list[CopyState], model_id: str, environment: str, dataset: str | None, max_chars: int) -> str:
    error = check_environment(environment)
    if error:
        return error
    found = _find(states, model_id)
    if found is None:
        valid = sorted(m.id for s in states for m in s.models)
        loading = [s.source.product for s in states if not s.loaded]
        hint = f" Not loaded yet: {', '.join(loading)}." if loading else ""
        return f"Unknown model {model_id!r} in `{environment}`. Valid models: {', '.join(valid) or 'none'}.{hint}"
    model, state = found
    document = rewritten(model, state)
    datasets = {d["name"]: d for d in document["datasets"]}
    header = [f"# Model `{model.id}` in `{environment}`", "",
              f"Source: `{model.path}` at commit {state.commit[:12] if state.commit else '?'} (branch `{state.source.branch}`).", ""]
    targets = [target for source, target in state.source.mapping.items() if source != target]
    if any(contains_prefix(str(model.document), target) for target in targets):
        header += ["Note: the model already names this environment's objects in places; those were kept as written.", ""]
    if dataset is not None:
        if dataset not in datasets:
            return f"Unknown dataset {dataset!r} in model {model.id}. Datasets: {', '.join(datasets)}."
        item = datasets[dataset]
        lines = header + [f"## Dataset `{dataset}`", "", f"Table: `{item['source']}`", ""]
        if item.get("description"):
            lines += [str(item["description"]).strip(), ""]
        for key in ("primary_key", "unique_keys"):
            if item.get(key):
                lines.append(f"{key.replace('_', ' ').capitalize()}: {item[key]}")
        lines += ["", "Fields:"] + [_field_line(f) for f in item["fields"]] + [""]
        metric_lines = _metrics(item.get("metrics"))
        if metric_lines:
            lines += ["Metrics:"] + metric_lines + [""]
        lines += _ai_context(item.get("ai_context"), "###")
        related = [r for r in document.get("relationships") or [] if dataset in (r["from"], r["to"])]
        if related:
            lines += ["Relationships:"] + [_relationship(r) for r in related]
        return _cap("\n".join(lines), max_chars, model.id)
    lines = header
    if document.get("description"):
        lines += [str(document["description"]).strip(), ""]
    lines += _ai_context(document.get("ai_context"), "##")
    lines += ["## Datasets", ""]
    for item in document["datasets"]:
        lines.append(f"- **{item['name']}** → `{item['source']}`: {_short(item.get('description'), 400)}")
        if item.get("primary_key"):
            lines.append(f"  - primary key: {item['primary_key']}")
        lines.append(f"  - fields: {', '.join(f['name'] for f in item['fields'])}")
        metric_names = [m.get("name") for m in item.get("metrics") or [] if isinstance(m, dict)]
        if metric_names:
            lines.append(f"  - metrics: {', '.join(map(str, metric_names))}")
    relationships = document.get("relationships") or []
    if relationships:
        lines += ["", "## Relationships", ""] + [_relationship(r) for r in relationships]
    model_metrics = _metrics(document.get("metrics"))
    if model_metrics:
        lines += ["", "## Metrics", ""] + model_metrics
    lines += ["", "Ask for one dataset (`dataset=...`) for its fields' types, expressions and descriptions."]
    return _cap("\n".join(lines), max_chars, model.id)


def _relationship(relation: dict[str, Any]) -> str:
    pairs = ", ".join(f"{relation['from']}.{a} = {relation['to']}.{b}" for a, b in zip(relation["from_columns"], relation["to_columns"]))
    cardinality = f" ({relation['cardinality']})" if relation.get("cardinality") else ""
    return f"- {relation.get('name', relation['from'] + '→' + relation['to'])}: {pairs}{cardinality}"


def _cap(text: str, max_chars: int, model_id: str) -> str:
    if len(text) <= max_chars:
        return text + "\n"
    return text[:max_chars].rsplit("\n", 1)[0] + f"\n\n[Cut at {max_chars} characters. Call describe_model('{model_id}', dataset=...) for one dataset.]\n"
