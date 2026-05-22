from __future__ import annotations

from typing import Annotated, Literal

import pytest

from trail import (
    CyclicSchema,
    Label,
    Markdown,
    MarkerTypeMismatch,
    Queue,
    Schema,
    Slider,
    Trajectory,
    UnknownFieldType,
    resolve_component,
)


class Inner(Schema):
    note: str


class Sample(Schema):
    summary: str
    description: Annotated[str, Markdown()]
    score: Annotated[int, Slider(min=0, max=10)]
    reviewer: Annotated[str, Label("Reviewer name")]
    verdict: Literal["yes", "no", "maybe"]
    tags: list[Literal["a", "b", "c"]]
    inner: Inner
    inners: list[Inner]
    optional_note: str | None = None


def test_class_definition_yields_descriptors():
    by_name = {f.name: f for f in Sample.__trail_fields__}
    assert set(by_name) == {
        "summary",
        "description",
        "score",
        "reviewer",
        "verdict",
        "tags",
        "inner",
        "inners",
        "optional_note",
    }
    assert by_name["summary"].required is True
    assert by_name["optional_note"].required is False
    assert by_name["optional_note"].optional is True


def test_default_components_match_types():
    components = {f.name: resolve_component(f) for f in Sample.__trail_fields__}
    assert components == {
        "summary": "text",
        "description": "markdown",
        "score": "slider",
        "reviewer": "text",
        "verdict": "single-select",
        "tags": "multi-select",
        "inner": "nested-form",
        "inners": "stacked-list",
        "optional_note": "text",
    }


def test_markdown_marker_swaps_only_that_field():
    """Acceptance criterion: marker swap changes only the targeted field."""
    components = {f.name: resolve_component(f) for f in Sample.__trail_fields__}
    assert components["description"] == "markdown"
    assert components["summary"] == "text"
    assert components["reviewer"] == "text"


def test_list_of_subschema_resolves_to_stacked_list():
    desc = next(f for f in Sample.__trail_fields__ if f.name == "inners")
    assert desc.kind == "list_sub_schema"
    assert desc.sub_schema is Inner
    assert resolve_component(desc) == "stacked-list"


def test_unknown_field_type_raises_at_class_definition():
    class Custom:
        pass

    with pytest.raises(UnknownFieldType):
        class Bad(Schema):
            value: Custom


def test_marker_type_mismatch_raises_at_class_definition():
    with pytest.raises(MarkerTypeMismatch):
        class Bad(Schema):
            label: Annotated[str, Slider(min=0, max=1)]


def test_cyclic_schema_raises_at_class_definition():
    with pytest.raises(CyclicSchema):
        class Node(Schema):
            children: "list[Node]"


def test_self_reference_via_sub_schema_field_raises():
    with pytest.raises(CyclicSchema):
        class Loop(Schema):
            child: "Loop"


def test_trajectory_marker_selects_trajectory_viewer_for_list_of_subschema():
    class Step(Schema):
        role: str
        content: str

    class Run(Schema):
        steps: Annotated[list[Step], Trajectory()]

    field = next(f for f in Run.__trail_fields__ if f.name == "steps")
    assert resolve_component(field) == "trajectory-viewer"


def test_trajectory_marker_rejects_non_list_field():
    with pytest.raises(MarkerTypeMismatch):
        class Bad(Schema):
            content: Annotated[str, Trajectory()]


def test_queue_marker_selects_annotation_queue_for_list_of_subschema():
    class Item(Schema):
        note: str

    class Batch(Schema):
        items: Annotated[list[Item], Queue()]

    field = next(f for f in Batch.__trail_fields__ if f.name == "items")
    assert resolve_component(field) == "annotation-queue"


def test_queue_marker_rejects_non_list_field():
    with pytest.raises(MarkerTypeMismatch):
        class Bad(Schema):
            note: Annotated[str, Queue()]


def test_label_marker_accepts_any_type():
    """Acceptance: a marker with applies_to=None can decorate any field type."""

    class WithLabels(Schema):
        a: Annotated[str, Label("A")]
        b: Annotated[int, Label("B")]
        c: Annotated[bool, Label("C")]

    assert {f.name for f in WithLabels.__trail_fields__} == {"a", "b", "c"}
