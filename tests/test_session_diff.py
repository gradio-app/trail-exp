from __future__ import annotations

from typing import Annotated

import pytest

from trail import LabelingSession, Schema, Slider


class Review(Schema):
    summary: str
    score: Annotated[int, Slider(min=0, max=10)]


def test_diff_since_none_returns_all(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    s._submit_change("summary", "a")
    s._submit_change("score", 3)
    changes, cursor = s.diff(since=None)
    assert [c["kind"] for c in changes] == ["seed", "set", "set"]
    assert cursor == "3"


def test_diff_with_cursor_returns_delta(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    _, c1 = s.diff(since=None)
    s._submit_change("summary", "a")
    changes, c2 = s.diff(since=c1)
    assert [c["kind"] for c in changes] == ["set"]
    assert c2 == "2"
    # Further with c2 should be empty
    empty, c3 = s.diff(since=c2)
    assert empty == []
    assert c3 == "2"


def test_malformed_cursor_rejected(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    with pytest.raises(ValueError):
        s.diff(since="not-a-number")


def test_cursor_out_of_range_rejected(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    with pytest.raises(ValueError):
        s.diff(since="99")
