from __future__ import annotations

import json
from typing import Annotated

import pytest

from trail import LabelingSession, Schema, Slider


class Review(Schema):
    summary: str
    score: Annotated[int, Slider(min=0, max=10)]


def test_construct_does_not_bind(tmp_path):
    """Construct must not allocate a port or open the server."""
    s = LabelingSession(Review, working_dir=tmp_path)
    assert s._server is None
    assert s.session_id


def test_construct_writes_required_artifact_files(tmp_path):
    LabelingSession(Review, working_dir=tmp_path)
    for name in ("schema.json", "state.json", "events.jsonl", "manifest.toml", "README.md"):
        assert (tmp_path / name).exists(), f"missing {name}"


def test_seed_event_is_index_zero(tmp_path):
    LabelingSession(Review, working_dir=tmp_path, data={"summary": "hello"})
    lines = (tmp_path / "events.jsonl").read_text().strip().splitlines()
    assert len(lines) == 1
    event = json.loads(lines[0])
    assert event["index"] == 0
    assert event["kind"] == "seed"
    assert event["value"] == {"summary": "hello"}


def test_read_returns_seed_shape(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path, data={"summary": "x"})
    assert s.read() == {"summary": "x"}


def test_read_returns_empty_when_no_seed(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    assert s.read() == {}


def test_default_working_dir_uses_session_id(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    s = LabelingSession(Review)
    assert s.working_dir == tmp_path / "trail" / s.session_id
    assert s.working_dir.exists()


def test_schema_must_be_schema_subclass():
    class NotASchema:
        pass

    with pytest.raises(TypeError):
        LabelingSession(NotASchema, working_dir="/tmp/nope")
