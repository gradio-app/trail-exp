"""JSON Schema -> trail ``Schema`` translator.

Owned by [[mcp-server-wrapper]] requirement 4: the wrapper is the documented
exception to [[schema-definition]] requirement 9. Agents emitting JSON Schema
drive sessions through this path; the public Python API stays one-way.

The translator accepts the subset of JSON Schema that maps onto the curated
v1 components and rejects everything else with a clear, specific error so an
agent never silently gets a schema with surprising semantics. Supported:
``type`` of string/integer/number/boolean/array/object, ``enum`` (rendered
as ``Literal``), ``required`` arrays, optional fields via the
``anyOf: [T, null]`` form Pydantic emits, and ``$ref`` resolution against
the document's ``$defs``. Unsupported: ``oneOf``, ``allOf``, non-trivial
``anyOf``, conditional schemas, and external references.

Curated ``x-trail`` markers are reconstructed when present so a round-trip
from a Python ``Schema`` -> JSON Schema -> Python ``Schema`` selects the same
components.
"""

from __future__ import annotations

import copy
import keyword
import re
from typing import Annotated, Any, Literal

from pydantic import create_model

from .base import Schema
from .errors import SchemaConstructionError
from .markers import Label, Markdown, Marker, Queue, Slider, Trajectory


class UnsupportedJsonSchema(SchemaConstructionError):
    """A JSON Schema construct is not supported by the v1 translator."""


_UNSUPPORTED_KEYS = ("oneOf", "allOf", "not", "if", "then", "else")


def schema_from_json_schema(
    js: dict[str, Any], name: str = "Schema"
) -> type[Schema]:
    """Build a ``Schema`` subclass from a JSON Schema document.

    ``name`` becomes the generated class's ``__name__``. Nested object
    schemas get auto-generated names derived from the parent field.
    """
    if not isinstance(js, dict):
        raise UnsupportedJsonSchema(
            f"top-level JSON Schema must be a dict, got {type(js).__name__}"
        )
    defs = js.get("$defs") or js.get("definitions") or {}
    resolved = _resolve_refs(js, defs, _seen=frozenset())
    if resolved.get("type") != "object":
        raise UnsupportedJsonSchema(
            "top-level JSON Schema must be type 'object'"
        )
    return _build_object_schema(resolved, _safe_class_name(name))


def _resolve_refs(
    node: Any, defs: dict[str, Any], _seen: frozenset[str]
) -> Any:
    if isinstance(node, dict):
        if "$ref" in node:
            ref = node["$ref"]
            if not isinstance(ref, str) or not ref.startswith("#/"):
                raise UnsupportedJsonSchema(
                    f"only intra-document $refs into $defs/definitions are "
                    f"supported, got {ref!r}"
                )
            key = ref.split("/")[-1]
            if key in _seen:
                raise UnsupportedJsonSchema(
                    f"recursive $ref to {ref!r} is not supported"
                )
            target = defs.get(key)
            if target is None:
                raise UnsupportedJsonSchema(
                    f"unresolved $ref {ref!r}: no matching entry in $defs"
                )
            resolved = _resolve_refs(target, defs, _seen | {key})
            # Pydantic also stores per-occurrence metadata (e.g. title) on
            # the referring node; merge them on top of the resolved target.
            extras = {k: v for k, v in node.items() if k != "$ref"}
            if extras:
                merged = copy.deepcopy(resolved)
                merged.update(extras)
                return merged
            return resolved
        return {k: _resolve_refs(v, defs, _seen) for k, v in node.items()}
    if isinstance(node, list):
        return [_resolve_refs(item, defs, _seen) for item in node]
    return node


def _build_object_schema(node: dict[str, Any], name: str) -> type[Schema]:
    _reject_unsupported(node, where=name)

    props = node.get("properties") or {}
    required = set(node.get("required") or [])
    xtrail = node.get("x-trail") or {}
    field_order = xtrail.get("field_order") or list(props.keys())

    field_definitions: dict[str, tuple[Any, Any]] = {}
    for field_name in field_order:
        prop = props.get(field_name)
        if prop is None:
            continue
        if not _is_identifier(field_name):
            raise UnsupportedJsonSchema(
                f"property name {field_name!r} in {name!r} is not a valid "
                f"Python identifier"
            )
        py_type, default = _convert_property(
            prop, parent_name=name, field_name=field_name,
            is_required=field_name in required,
        )
        field_definitions[field_name] = (py_type, default)

    if not field_definitions:
        raise UnsupportedJsonSchema(
            f"object {name!r} has no usable properties"
        )

    return create_model(name, __base__=Schema, **field_definitions)


def _convert_property(
    prop: dict[str, Any],
    parent_name: str,
    field_name: str,
    is_required: bool,
) -> tuple[Any, Any]:
    _reject_unsupported(prop, where=f"{parent_name}.{field_name}")

    optional_from_anyof, prop = _strip_optional_anyof(prop, parent_name, field_name)
    optional = optional_from_anyof or not is_required

    markers = _markers_from_x_trail(prop)
    py_type = _py_type_for(
        prop, parent_name=parent_name, field_name=field_name
    )

    if markers:
        py_type = Annotated[(py_type, *markers)]
    if optional:
        py_type = py_type | None
        default = prop.get("default", None)
    else:
        default = ...  # ellipsis marks a required field in create_model

    return py_type, default


def _strip_optional_anyof(
    prop: dict[str, Any], parent: str, field: str
) -> tuple[bool, dict[str, Any]]:
    """If ``prop`` is the Pydantic-style ``anyOf: [T, null]`` shape, return
    ``(True, T)``. Other ``anyOf`` shapes are unsupported."""
    if "anyOf" not in prop:
        return False, prop
    options = prop["anyOf"]
    if not isinstance(options, list) or not options:
        raise UnsupportedJsonSchema(
            f"anyOf on {parent}.{field} must be a non-empty list"
        )
    non_null = [o for o in options if not (isinstance(o, dict) and o.get("type") == "null")]
    if len(non_null) != 1 or len(non_null) == len(options):
        raise UnsupportedJsonSchema(
            f"anyOf on {parent}.{field} is only supported in the "
            f"'[T, null]' optional shape"
        )
    merged = {**non_null[0]}
    # Preserve outer x-trail and default if present, since Pydantic places
    # them on the referring (anyOf) node, not on each alternative.
    for key in ("x-trail", "title", "description", "default"):
        if key in prop and key not in merged:
            merged[key] = prop[key]
    return True, merged


def _py_type_for(
    prop: dict[str, Any], parent_name: str, field_name: str
) -> Any:
    if "enum" in prop:
        return _literal_from_enum(prop["enum"], parent_name, field_name)

    t = prop.get("type")
    if t == "string":
        return str
    if t == "integer":
        return int
    if t == "number":
        return float
    if t == "boolean":
        return bool
    if t == "array":
        items = prop.get("items") or {}
        if not isinstance(items, dict):
            raise UnsupportedJsonSchema(
                f"array.items on {parent_name}.{field_name} must be an object"
            )
        if "enum" in items:
            literal = _literal_from_enum(
                items["enum"], parent_name, field_name
            )
            return list[literal]
        if items.get("type") == "object":
            inner = _build_object_schema(
                items, _safe_class_name(f"{parent_name}_{field_name}_item")
            )
            return list[inner]
        raise UnsupportedJsonSchema(
            f"array.items on {parent_name}.{field_name} must be either an "
            f"enum or a typed object (got {items!r})"
        )
    if t == "object":
        return _build_object_schema(
            prop, _safe_class_name(f"{parent_name}_{field_name}")
        )
    raise UnsupportedJsonSchema(
        f"unsupported type {t!r} on {parent_name}.{field_name}"
    )


def _literal_from_enum(
    values: Any, parent_name: str, field_name: str
) -> Any:
    if not isinstance(values, list) or not values:
        raise UnsupportedJsonSchema(
            f"enum on {parent_name}.{field_name} must be a non-empty list"
        )
    return Literal[tuple(values)]


def _markers_from_x_trail(prop: dict[str, Any]) -> list[Marker]:
    xtrail = prop.get("x-trail") or {}
    markers: list[Marker] = []
    if "label" in xtrail:
        markers.append(Label(xtrail["label"]))
    if "slider" in xtrail:
        s = xtrail["slider"]
        if not isinstance(s, dict) or "min" not in s or "max" not in s:
            raise UnsupportedJsonSchema(
                f"x-trail.slider must be a dict with min/max, got {s!r}"
            )
        markers.append(
            Slider(min=s["min"], max=s["max"], step=s.get("step", 1))
        )
    component = xtrail.get("component")
    if component == "markdown":
        markers.append(Markdown())
    elif component == "trajectory-viewer":
        markers.append(Trajectory())
    elif component == "annotation-queue":
        markers.append(Queue())
    return markers


def _reject_unsupported(node: dict[str, Any], where: str) -> None:
    for key in _UNSUPPORTED_KEYS:
        if key in node:
            raise UnsupportedJsonSchema(
                f"{key!r} in {where} is not supported by the v1 translator"
            )


_IDENT = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")


def _is_identifier(name: str) -> bool:
    return bool(_IDENT.match(name)) and not keyword.iskeyword(name)


def _safe_class_name(name: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_") or "Schema"
    if cleaned[0].isdigit():
        cleaned = "_" + cleaned
    return cleaned[:1].upper() + cleaned[1:]
