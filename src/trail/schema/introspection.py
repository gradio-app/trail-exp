from __future__ import annotations

import dataclasses
from types import NoneType, UnionType
from typing import Annotated, Any, Literal, Union, get_args, get_origin

from .errors import CyclicSchema, MarkerTypeMismatch, UnknownFieldType
from .markers import Marker

PRIMITIVE_TYPES: tuple[type, ...] = (str, int, float, bool)

KIND_PRIMITIVE = "primitive"
KIND_LITERAL = "literal"
KIND_MULTI_LITERAL = "multi_literal"
KIND_SUB_SCHEMA = "sub_schema"
KIND_LIST_SUB_SCHEMA = "list_sub_schema"


@dataclasses.dataclass(frozen=True)
class FieldDescriptor:
    name: str
    kind: str
    py_type: Any
    optional: bool
    required: bool
    markers: tuple[Marker, ...]
    literal_values: tuple[Any, ...] | None = None
    sub_schema: Any = None


def introspect(cls: type) -> list[FieldDescriptor]:
    return _walk(cls, path=(), seen=frozenset())


def _is_schema(t: Any) -> bool:
    return isinstance(t, type) and getattr(t, "__trail_schema__", False)


def _unwrap_optional(t: Any, path: tuple[str, ...]) -> tuple[bool, Any]:
    origin = get_origin(t)
    if origin is Union or origin is UnionType:
        args = get_args(t)
        non_none = [a for a in args if a is not NoneType]
        if len(args) == 2 and len(non_none) == 1:
            return True, non_none[0]
        raise UnknownFieldType(
            f"only Optional[T] / T | None unions are supported, got {t!r}", path
        )
    return False, t


def _walk(cls: type, path: tuple[str, ...], seen: frozenset[type]) -> list[FieldDescriptor]:
    if cls in seen:
        raise CyclicSchema(f"cyclic schema reference to {cls.__name__}", path)
    seen = seen | {cls}

    model_fields = getattr(cls, "model_fields", {})

    descriptors: list[FieldDescriptor] = []
    for name, field_info in model_fields.items():
        field_path = (*path, name)
        descriptors.append(
            _build_descriptor(name, field_info, field_path, seen)
        )
    return descriptors


def field_annotation(field_info: Any) -> Any:
    """Reconstruct the full ``Annotated[T, *markers]`` form for a Pydantic field.

    Pydantic v2 stores the inner type on ``field_info.annotation`` and the
    ``Annotated`` metadata on ``field_info.metadata``. We rebuild the original
    annotation so downstream tooling (e.g. ``TypeAdapter``) sees the markers.
    """
    inner = field_info.annotation
    metadata = list(getattr(field_info, "metadata", []) or [])
    if not metadata:
        return inner
    return Annotated[(inner, *metadata)]


def _build_descriptor(
    name: str,
    field_info: Any,
    path: tuple[str, ...],
    seen: frozenset[type],
) -> FieldDescriptor:
    inner = field_info.annotation
    metadata = list(getattr(field_info, "metadata", []) or [])
    markers: list[Marker] = [m for m in metadata if isinstance(m, Marker)]

    optional, inner = _unwrap_optional(inner, path)

    # Optional[Annotated[T, *markers]] survives Pydantic's metadata
    # flattening because the markers live *inside* the Optional. Pull
    # them out by hand so the marker / kind classification below sees
    # the bare type. (Required fields with markers go through Pydantic's
    # native ``field_info.metadata`` path, which we already handled.)
    inner_origin = get_origin(inner)
    if inner_origin is Annotated:
        inner_args = get_args(inner)
        inner = inner_args[0]
        markers.extend(m for m in inner_args[1:] if isinstance(m, Marker))

    kind, literal_values, sub_schema = _classify(inner, path, seen)
    type_for_marker_check = _marker_check_type(kind, inner)

    for m in markers:
        if not m.accepts(type_for_marker_check):
            raise MarkerTypeMismatch(
                f"marker {type(m).__name__} does not apply to "
                f"{getattr(type_for_marker_check, '__name__', type_for_marker_check)!r}",
                path,
            )

    pydantic_required = bool(getattr(field_info, "is_required", lambda: True)())
    required = pydantic_required and not optional

    return FieldDescriptor(
        name=name,
        kind=kind,
        py_type=inner,
        optional=optional,
        required=required,
        markers=tuple(markers),
        literal_values=literal_values,
        sub_schema=sub_schema,
    )


def _classify(
    t: Any, path: tuple[str, ...], seen: frozenset[type]
) -> tuple[str, tuple[Any, ...] | None, Any]:
    if t in PRIMITIVE_TYPES:
        return KIND_PRIMITIVE, None, None

    origin = get_origin(t)
    args = get_args(t)

    if origin is Literal:
        return KIND_LITERAL, tuple(args), None

    if origin is list:
        if len(args) != 1:
            raise UnknownFieldType(f"list must have a single element type, got {t!r}", path)
        inner = args[0]
        if get_origin(inner) is Literal:
            return KIND_MULTI_LITERAL, tuple(get_args(inner)), None
        if _is_schema(inner):
            _walk(inner, path, seen)
            return KIND_LIST_SUB_SCHEMA, None, inner
        raise UnknownFieldType(
            f"list element type {inner!r} is not renderable", path
        )

    if _is_schema(t):
        _walk(t, path, seen)
        return KIND_SUB_SCHEMA, None, t

    raise UnknownFieldType(f"type {t!r} is not renderable", path)


def _marker_check_type(kind: str, inner: Any) -> Any:
    if kind == KIND_PRIMITIVE:
        return inner
    if kind == KIND_LITERAL:
        return Literal
    if kind == KIND_MULTI_LITERAL:
        return list
    if kind == KIND_SUB_SCHEMA:
        return inner
    if kind == KIND_LIST_SUB_SCHEMA:
        return list
    return inner
