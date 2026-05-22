from __future__ import annotations

from typing import Annotated, Literal

from trail import (
    Schema,
    Slider,
    find_completion_blockers,
    validate_field,
)


class Item(Schema):
    label: str
    score: Annotated[int, Slider(min=0, max=10)]


class Form(Schema):
    title: str
    rating: Annotated[int, Slider(min=1, max=5)]
    verdict: Literal["yes", "no"]
    notes: str | None = None
    items: list[Item]


def test_validate_field_accepts_valid_value():
    result = validate_field(Form, "rating", 3)
    assert result.valid is True
    assert result.message is None


def test_validate_field_reports_invalid_without_raising():
    """Acceptance: an invalid edit is flagged, not rejected."""
    result = validate_field(Form, "rating", 99)
    assert result.valid is False
    assert result.message is not None
    assert "between" in result.message.lower() or "5" in result.message


def test_validate_field_reports_type_mismatch():
    result = validate_field(Form, "rating", "not a number")
    assert result.valid is False
    assert result.message is not None


def test_validate_field_walks_into_list_of_sub_schema():
    result = validate_field(Form, "items.0.score", 12)
    assert result.valid is False
    assert result.message is not None


def test_completion_blockers_empty_when_all_valid():
    state = {
        "title": "x",
        "rating": 3,
        "verdict": "yes",
        "items": [{"label": "a", "score": 5}],
    }
    assert find_completion_blockers(Form, state) == []


def test_completion_blockers_reports_missing_required():
    state = {"rating": 3, "verdict": "yes", "items": []}
    issues = find_completion_blockers(Form, state)
    paths = {i.path for i in issues if i.reason == "missing"}
    assert "title" in paths


def test_completion_blockers_reports_invalid_value():
    state = {
        "title": "x",
        "rating": 99,
        "verdict": "yes",
        "items": [],
    }
    issues = find_completion_blockers(Form, state)
    invalid = {i.path for i in issues if i.reason == "invalid"}
    assert "rating" in invalid


def test_completion_blockers_drills_into_nested_items():
    state = {
        "title": "x",
        "rating": 3,
        "verdict": "yes",
        "items": [
            {"label": "a", "score": 5},
            {"label": "b", "score": 200},
            {"score": 4},
        ],
    }
    issues = find_completion_blockers(Form, state)
    paths = {(i.path, i.reason) for i in issues}
    assert ("items.1.score", "invalid") in paths
    assert ("items.2.label", "missing") in paths


def test_optional_field_does_not_block():
    state = {
        "title": "x",
        "rating": 3,
        "verdict": "yes",
        "items": [],
    }
    issues = find_completion_blockers(Form, state)
    assert all(i.path != "notes" for i in issues)
