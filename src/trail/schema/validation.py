from __future__ import annotations

import dataclasses
from typing import Any

from pydantic import TypeAdapter, ValidationError

from .introspection import (
    KIND_LIST_SUB_SCHEMA,
    KIND_SUB_SCHEMA,
    FieldDescriptor,
    field_annotation,
)


@dataclasses.dataclass(frozen=True)
class FieldValidation:
    valid: bool
    message: str | None = None


@dataclasses.dataclass(frozen=True)
class FieldIssue:
    path: str
    reason: str
    message: str | None = None


def validate_field(schema_cls: type, field_path: str, value: Any) -> FieldValidation:
    """Validate a single field value without raising.

    ``field_path`` uses dotted notation; integer indices address into
    list-of-sub-schema fields (e.g. ``"items.3.score"``). Sub-schema container
    fields cannot be validated as a whole — call this on their leaves.
    """
    segments = field_path.split(".") if field_path else []
    descriptor, owning_cls = _locate(schema_cls, segments)
    if descriptor.kind in (KIND_SUB_SCHEMA, KIND_LIST_SUB_SCHEMA):
        raise ValueError(
            f"validate_field requires a leaf path; {field_path!r} resolves to a "
            f"sub-schema container"
        )

    field_info = owning_cls.model_fields[descriptor.name]
    adapter = TypeAdapter(field_annotation(field_info))
    try:
        adapter.validate_python(value)
    except ValidationError as e:
        return FieldValidation(valid=False, message=_format_error(e))
    return FieldValidation(valid=True)


def find_completion_blockers(
    schema_cls: type, state: dict[str, Any] | None
) -> list[FieldIssue]:
    """Return missing-required and invalid fields preventing completion.

    Returns an empty list when every required field is present and every
    declared value validates.
    """
    issues: list[FieldIssue] = []
    _walk_state(schema_cls, state or {}, path=(), issues=issues)
    return issues


def _locate(cls: type, segments: list[str]) -> tuple[FieldDescriptor, type]:
    if not segments:
        raise KeyError("field path is empty")
    seg = segments[0]
    matches = [f for f in cls.__trail_fields__ if f.name == seg]
    if not matches:
        raise KeyError(f"unknown field {seg!r} on {cls.__name__}")
    desc = matches[0]
    if len(segments) == 1:
        return desc, cls
    rest = segments[1:]
    if desc.kind == KIND_SUB_SCHEMA and desc.sub_schema is not None:
        return _locate(desc.sub_schema, rest)
    if desc.kind == KIND_LIST_SUB_SCHEMA and desc.sub_schema is not None:
        if not rest[0].isdigit():
            raise KeyError(
                f"list field {seg!r} requires an integer index segment, "
                f"got {rest[0]!r}"
            )
        return _locate(desc.sub_schema, rest[1:])
    raise KeyError(f"cannot descend into leaf field {seg!r}")


def _walk_state(
    cls: type,
    state: Any,
    path: tuple[str, ...],
    issues: list[FieldIssue],
) -> None:
    if not isinstance(state, dict):
        state = {}
    for field in cls.__trail_fields__:
        field_path = (*path, field.name)
        value = state.get(field.name)

        if value is None:
            if field.required:
                issues.append(FieldIssue(path=".".join(field_path), reason="missing"))
            continue

        if field.kind == KIND_SUB_SCHEMA and field.sub_schema is not None:
            _walk_state(field.sub_schema, value, field_path, issues)
            continue
        if field.kind == KIND_LIST_SUB_SCHEMA and field.sub_schema is not None:
            if not isinstance(value, list):
                issues.append(
                    FieldIssue(
                        path=".".join(field_path),
                        reason="invalid",
                        message="expected a list",
                    )
                )
                continue
            for i, item in enumerate(value):
                _walk_state(field.sub_schema, item, (*field_path, str(i)), issues)
            continue

        field_info = cls.model_fields[field.name]
        adapter = TypeAdapter(field_annotation(field_info))
        try:
            adapter.validate_python(value)
        except ValidationError as e:
            issues.append(
                FieldIssue(
                    path=".".join(field_path),
                    reason="invalid",
                    message=_format_error(e),
                )
            )


def _format_error(e: ValidationError) -> str:
    errs = e.errors()
    if not errs:
        return str(e)
    return errs[0].get("msg", str(e))
