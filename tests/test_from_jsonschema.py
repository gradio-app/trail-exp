from __future__ import annotations

from typing import Annotated, get_args, get_origin

import pytest

from trail import (
    Schema,
    Slider,
    Trajectory,
    UnsupportedJsonSchema,
    export,
    schema_from_json_schema,
)
from trail.schema.introspection import (
    KIND_LIST_SUB_SCHEMA,
    KIND_LITERAL,
    KIND_PRIMITIVE,
    KIND_SUB_SCHEMA,
)
from trail.schema.markers import Label, Markdown, Queue


def test_primitive_schema_round_trip():
    js = {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "count": {"type": "integer"},
            "ratio": {"type": "number"},
            "ok": {"type": "boolean"},
        },
        "required": ["summary", "count", "ratio", "ok"],
    }
    cls = schema_from_json_schema(js, name="Review")
    fields = {f.name: f for f in cls.__trail_fields__}
    assert fields["summary"].py_type is str
    assert fields["summary"].required
    assert fields["count"].py_type is int
    assert fields["ratio"].py_type is float
    assert fields["ok"].py_type is bool


def test_optional_via_anyof_null():
    js = {
        "type": "object",
        "properties": {
            "summary": {
                "anyOf": [{"type": "string"}, {"type": "null"}],
                "default": None,
            }
        },
        "required": [],
    }
    cls = schema_from_json_schema(js, name="Opt")
    [field] = cls.__trail_fields__
    assert field.optional
    assert not field.required


def test_optional_via_missing_required():
    js = {
        "type": "object",
        "properties": {
            "summary": {"type": "string"},
            "comment": {"type": "string"},
        },
        "required": ["summary"],
    }
    cls = schema_from_json_schema(js, name="ReviewWithOptional")
    fields = {f.name: f for f in cls.__trail_fields__}
    assert fields["summary"].required
    assert fields["comment"].optional


def test_enum_becomes_literal():
    js = {
        "type": "object",
        "properties": {
            "kind": {"enum": ["a", "b", "c"]},
        },
        "required": ["kind"],
    }
    cls = schema_from_json_schema(js)
    [field] = cls.__trail_fields__
    assert field.kind == KIND_LITERAL
    assert field.literal_values == ("a", "b", "c")


def test_nested_object_becomes_subschema():
    js = {
        "type": "object",
        "properties": {
            "child": {
                "type": "object",
                "properties": {"name": {"type": "string"}},
                "required": ["name"],
            }
        },
        "required": ["child"],
    }
    cls = schema_from_json_schema(js, name="Parent")
    [field] = cls.__trail_fields__
    assert field.kind == KIND_SUB_SCHEMA
    sub = field.sub_schema
    assert issubclass(sub, Schema)
    [sub_field] = sub.__trail_fields__
    assert sub_field.name == "name" and sub_field.py_type is str


def test_array_of_objects_becomes_list_sub_schema():
    js = {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"label": {"type": "string"}},
                    "required": ["label"],
                },
            }
        },
        "required": ["items"],
    }
    cls = schema_from_json_schema(js, name="Container")
    [field] = cls.__trail_fields__
    assert field.kind == KIND_LIST_SUB_SCHEMA
    assert issubclass(field.sub_schema, Schema)


def test_ref_resolution():
    js = {
        "$defs": {
            "Step": {
                "type": "object",
                "properties": {"role": {"type": "string"}},
                "required": ["role"],
            }
        },
        "type": "object",
        "properties": {
            "steps": {
                "type": "array",
                "items": {"$ref": "#/$defs/Step"},
            }
        },
        "required": ["steps"],
    }
    cls = schema_from_json_schema(js, name="Trace")
    [field] = cls.__trail_fields__
    assert field.kind == KIND_LIST_SUB_SCHEMA
    [step_field] = field.sub_schema.__trail_fields__
    assert step_field.name == "role"


def test_export_round_trip_preserves_markers():
    class Step(Schema):
        id: str
        role: str
        content: str | None = None

    class Trace(Schema):
        steps: Annotated[list[Step], Trajectory()]

    js = export(Trace)
    cls = schema_from_json_schema(js, name="Trace")
    [field] = cls.__trail_fields__
    assert field.kind == KIND_LIST_SUB_SCHEMA
    assert any(isinstance(m, Trajectory) for m in field.markers)
    inner_fields = {f.name for f in field.sub_schema.__trail_fields__}
    assert inner_fields == {"id", "role", "content"}


def test_slider_marker_round_trip():
    class Review(Schema):
        score: Annotated[int, Slider(min=0, max=10)]

    js = export(Review)
    cls = schema_from_json_schema(js, name="Review")
    [field] = cls.__trail_fields__
    [marker] = [m for m in field.markers if isinstance(m, Slider)]
    assert (marker.min, marker.max, marker.step) == (0, 10, 1)


def test_label_and_markdown_markers_round_trip():
    js = {
        "type": "object",
        "properties": {
            "note": {
                "type": "string",
                "x-trail": {"label": "Note", "component": "markdown"},
            }
        },
        "required": ["note"],
    }
    cls = schema_from_json_schema(js)
    [field] = cls.__trail_fields__
    assert any(isinstance(m, Markdown) for m in field.markers)
    [label] = [m for m in field.markers if isinstance(m, Label)]
    assert label.text == "Note"


def test_optional_field_with_marker_keeps_marker():
    """Regression: optional fields with x-trail markers used to crash
    introspection because Pydantic doesn't lift Annotated metadata
    when the type is wrapped in ``Optional[...]`` — the marker stayed
    inside the Optional and ``_classify`` rejected it. Now ``notes``
    here survives as a primitive str with the Markdown marker attached.
    """
    js = {
        "type": "object",
        "properties": {
            "title": {"type": "string"},
            "notes": {
                "type": "string",
                "x-trail": {"component": "markdown"},
            },
        },
        "required": ["title"],  # `notes` is optional
    }
    cls = schema_from_json_schema(js)
    notes = next(f for f in cls.__trail_fields__ if f.name == "notes")
    assert notes.optional is True
    assert notes.kind == "primitive"
    assert any(isinstance(m, Markdown) for m in notes.markers)


def test_field_order_preserved_from_x_trail():
    js = {
        "type": "object",
        "properties": {
            "z": {"type": "string"},
            "a": {"type": "string"},
            "m": {"type": "string"},
        },
        "required": ["z", "a", "m"],
        "x-trail": {"field_order": ["a", "m", "z"]},
    }
    cls = schema_from_json_schema(js)
    assert [f.name for f in cls.__trail_fields__] == ["a", "m", "z"]


def test_queue_marker_round_trip():
    js = {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {"label": {"type": "string"}},
                    "required": ["label"],
                },
                "x-trail": {"component": "annotation-queue"},
            }
        },
        "required": ["items"],
    }
    cls = schema_from_json_schema(js, name="Q")
    [field] = cls.__trail_fields__
    assert any(isinstance(m, Queue) for m in field.markers)


def test_oneof_rejected():
    js = {
        "type": "object",
        "properties": {"x": {"oneOf": [{"type": "string"}, {"type": "integer"}]}},
        "required": ["x"],
    }
    with pytest.raises(UnsupportedJsonSchema):
        schema_from_json_schema(js)


def test_allof_rejected():
    js = {
        "type": "object",
        "properties": {"x": {"allOf": [{"type": "string"}]}},
        "required": ["x"],
    }
    with pytest.raises(UnsupportedJsonSchema):
        schema_from_json_schema(js)


def test_non_optional_anyof_rejected():
    js = {
        "type": "object",
        "properties": {"x": {"anyOf": [{"type": "string"}, {"type": "integer"}]}},
        "required": ["x"],
    }
    with pytest.raises(UnsupportedJsonSchema):
        schema_from_json_schema(js)


def test_external_ref_rejected():
    js = {
        "type": "object",
        "properties": {"x": {"$ref": "https://example.com/Step.json"}},
        "required": ["x"],
    }
    with pytest.raises(UnsupportedJsonSchema):
        schema_from_json_schema(js)


def test_missing_ref_target_rejected():
    js = {
        "type": "object",
        "properties": {"x": {"$ref": "#/$defs/Nope"}},
        "required": ["x"],
    }
    with pytest.raises(UnsupportedJsonSchema):
        schema_from_json_schema(js)


def test_non_object_top_level_rejected():
    js = {"type": "string"}
    with pytest.raises(UnsupportedJsonSchema):
        schema_from_json_schema(js)


def test_invalid_property_name_rejected():
    js = {
        "type": "object",
        "properties": {"not-an-ident": {"type": "string"}},
        "required": ["not-an-ident"],
    }
    with pytest.raises(UnsupportedJsonSchema):
        schema_from_json_schema(js)


def test_unsupported_array_item_rejected():
    """List of primitive scalars is not a v1 component shape."""
    js = {
        "type": "object",
        "properties": {
            "tags": {"type": "array", "items": {"type": "string"}}
        },
        "required": ["tags"],
    }
    with pytest.raises(UnsupportedJsonSchema):
        schema_from_json_schema(js)


def test_array_of_enum_supported():
    """List of literals (multi-select) is supported."""
    js = {
        "type": "object",
        "properties": {
            "tags": {
                "type": "array",
                "items": {"enum": ["red", "blue", "green"]},
            }
        },
        "required": ["tags"],
    }
    cls = schema_from_json_schema(js)
    [field] = cls.__trail_fields__
    # Multi-literal classification: list of Literal[...]
    origin = get_origin(field.py_type)
    assert origin in (list,)
    inner = get_args(field.py_type)[0]
    assert get_origin(inner).__name__ == "Literal"
