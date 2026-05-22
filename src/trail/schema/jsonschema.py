from __future__ import annotations

from typing import Any

from .components import resolve_component
from .introspection import KIND_LIST_SUB_SCHEMA, KIND_SUB_SCHEMA


def export(schema_cls: type) -> dict[str, Any]:
    """Return a JSON Schema for ``schema_cls`` with trail metadata embedded.

    Marker-supplied metadata and the resolved component id are written under
    an ``x-trail`` key on each field's property schema. Sub-schemas are
    annotated recursively (Pydantic places them in ``$defs``).
    """
    root = schema_cls.model_json_schema()
    _annotate(schema_cls, root, root)
    return root


def _annotate(cls: type, root: dict[str, Any], node: dict[str, Any]) -> None:
    properties = node.get("properties", {})
    node.setdefault("x-trail", {})["field_order"] = [
        f.name for f in cls.__trail_fields__
    ]
    for field in cls.__trail_fields__:
        prop = properties.get(field.name)
        if prop is None:
            continue

        meta = prop.setdefault("x-trail", {})
        meta["component"] = resolve_component(field)
        for marker in field.markers:
            marker.extend_json_schema(prop)

        if field.kind == KIND_SUB_SCHEMA:
            sub_node = _resolve_ref(prop, root)
            if sub_node is not None and field.sub_schema is not None:
                _annotate(field.sub_schema, root, sub_node)
        elif field.kind == KIND_LIST_SUB_SCHEMA:
            items = prop.get("items", {})
            sub_node = _resolve_ref(items, root)
            if sub_node is not None and field.sub_schema is not None:
                _annotate(field.sub_schema, root, sub_node)


def _resolve_ref(node: dict[str, Any], root: dict[str, Any]) -> dict[str, Any] | None:
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/$defs/"):
        return root.get("$defs", {}).get(ref[len("#/$defs/") :])
    if "properties" in node:
        return node
    return None
