from __future__ import annotations

import json
import tomllib
from typing import Annotated

from trail import LabelingSession, Schema, Slider


class Review(Schema):
    summary: str
    score: Annotated[int, Slider(min=0, max=10)]


def _events(tmp_path):
    return [json.loads(l) for l in (tmp_path / "events.jsonl").read_text().splitlines() if l]


def test_set_event_appended_per_write(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    s._submit_change("summary", "hi")
    s._submit_change("score", 7)
    events = _events(tmp_path)
    assert [e["index"] for e in events] == [0, 1, 2]
    assert events[1] == {**events[1], "kind": "set", "path": "summary", "value": "hi"}
    assert events[2]["path"] == "score" and events[2]["value"] == 7


def test_state_json_reflects_writes(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    s._submit_change("summary", "hi")
    s._submit_change("score", 4)
    snapshot = json.loads((tmp_path / "state.json").read_text())
    assert snapshot == {"summary": "hi", "score": 4}


def test_invalid_writes_are_still_persisted(tmp_path):
    """Spec: invalid edits are flagged, not rejected. They must hit the log."""
    s = LabelingSession(Review, working_dir=tmp_path)
    valid, message = s._submit_change("score", 99)
    assert valid is False
    assert message is not None
    events = _events(tmp_path)
    assert events[-1]["kind"] == "set" and events[-1]["value"] == 99


def test_underscore_prefixed_paths_bypass_schema_validation(tmp_path):
    """Top-level keys starting with `_` are UI overlay state and must persist
    without raising on unknown-field, since they don't live in the schema."""
    s = LabelingSession(Review, working_dir=tmp_path)
    valid, message = s._submit_change(
        "_ui_annotations", {"spans": [{"id": "sp1"}], "overall": {}}
    )
    assert valid is True
    assert message is None
    snapshot = json.loads((tmp_path / "state.json").read_text())
    assert snapshot["_ui_annotations"] == {
        "spans": [{"id": "sp1"}],
        "overall": {},
    }
    events = _events(tmp_path)
    assert events[-1]["path"] == "_ui_annotations"


def test_manifest_updated_at_changes_per_write(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    with open(tmp_path / "manifest.toml", "rb") as f:
        created = tomllib.load(f)["updated_at"]
    s._submit_change("summary", "hi")
    with open(tmp_path / "manifest.toml", "rb") as f:
        after = tomllib.load(f)
    assert after["updated_at"] >= created
    assert after["completion_status"] == "in_progress"


def test_recover_from_kill(tmp_path):
    """Reconstruct against the same dir; previously acknowledged writes survive."""
    s = LabelingSession(Review, working_dir=tmp_path)
    s._submit_change("summary", "persisted")
    s._submit_change("score", 5)
    # simulate crash: drop the in-memory session
    del s

    s2 = LabelingSession(Review, working_dir=tmp_path)
    assert s2.read() == {"summary": "persisted", "score": 5}


def test_state_json_regenerated_when_disagreeing(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    s._submit_change("summary", "x")
    # Corrupt state.json so it disagrees with events.
    (tmp_path / "state.json").write_text(json.dumps({"summary": "WRONG"}))
    del s
    s2 = LabelingSession(Review, working_dir=tmp_path)
    assert s2.read() == {"summary": "x"}
    snapshot = json.loads((tmp_path / "state.json").read_text())
    assert snapshot == {"summary": "x"}


def test_state_json_regenerated_when_missing(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    s._submit_change("summary", "x")
    (tmp_path / "state.json").unlink()
    del s
    s2 = LabelingSession(Review, working_dir=tmp_path)
    assert s2.read() == {"summary": "x"}
