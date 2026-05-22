from __future__ import annotations

from .introspection import (
    KIND_LIST_SUB_SCHEMA,
    KIND_LITERAL,
    KIND_MULTI_LITERAL,
    KIND_PRIMITIVE,
    KIND_SUB_SCHEMA,
    FieldDescriptor,
)

_PRIMITIVE_DEFAULTS: dict[type, str] = {
    str: "text",
    bool: "boolean",
    int: "numeric",
    float: "numeric",
}

_DEFAULT_BY_KIND: dict[str, str] = {
    KIND_LITERAL: "single-select",
    KIND_MULTI_LITERAL: "multi-select",
    KIND_SUB_SCHEMA: "nested-form",
    KIND_LIST_SUB_SCHEMA: "stacked-list",
}


def resolve_component(field: FieldDescriptor) -> str:
    """Return the component id for a field.

    Marker-supplied ``component_id`` takes precedence over the default table.
    The first marker (in declaration order) that supplies a non-None
    ``component_id`` wins; this lets schema authors place purely-metadata
    markers (e.g. ``Label``) alongside a component-selecting marker.
    """
    for marker in field.markers:
        if marker.component_id is not None:
            return marker.component_id

    if field.kind == KIND_PRIMITIVE:
        try:
            return _PRIMITIVE_DEFAULTS[field.py_type]
        except KeyError as e:
            raise ValueError(
                f"no default component for primitive type {field.py_type!r}"
            ) from e

    return _DEFAULT_BY_KIND[field.kind]
