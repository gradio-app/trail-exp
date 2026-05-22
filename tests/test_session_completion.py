from __future__ import annotations

import asyncio
import threading
from typing import Annotated

import pytest

from trail import (
    LabelingSession,
    Schema,
    SessionAlreadyCompleted,
    Slider,
)


class Review(Schema):
    summary: str
    score: Annotated[int, Slider(min=0, max=10)]


def _valid(s):
    s._submit_change("summary", "x")
    s._submit_change("score", 5)


def test_completion_blocked_on_missing(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    success, blockers = s._submit_complete()
    assert success is False
    paths = {b["path"] for b in blockers}
    assert "summary" in paths and "score" in paths
    assert s.is_completed is False
    assert s.complete().is_set() is False


def test_completion_blocked_on_invalid(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    s._submit_change("summary", "x")
    s._submit_change("score", 99)
    success, blockers = s._submit_complete()
    assert success is False
    assert any(b["reason"] == "invalid" for b in blockers)
    assert s.is_completed is False


def test_handle_resolves_on_completion(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    _valid(s)
    success, blockers = s._submit_complete()
    assert success is True
    assert blockers == []
    assert s.is_completed is True
    assert s.complete().is_set() is True


def test_complete_handle_is_idempotent(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    h1 = s.complete()
    h2 = s.complete()
    assert h1 is h2


def test_read_after_complete(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    _valid(s)
    s._submit_complete()
    assert s.read() == {"summary": "x", "score": 5}


def test_writes_refused_after_complete(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    _valid(s)
    s._submit_complete()
    with pytest.raises(SessionAlreadyCompleted):
        s._submit_change("summary", "later")


def test_resume_of_completed_pre_sets_handle(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    _valid(s)
    s._submit_complete()
    del s
    s2 = LabelingSession(Review, working_dir=tmp_path)
    assert s2.is_completed
    assert s2.complete().is_set()


def test_sync_wait_blocks_until_set(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    handle = s.complete()

    def worker():
        _valid(s)
        s._submit_complete()

    t = threading.Thread(target=worker)
    t.start()
    handle.wait(timeout=2.0)
    t.join()
    assert handle.is_set()


def test_async_await_resolves(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)

    async def runner():
        handle = s.complete()

        def worker():
            _valid(s)
            s._submit_complete()

        t = threading.Thread(target=worker)
        t.start()
        await handle
        t.join()

    asyncio.run(asyncio.wait_for(runner(), timeout=2.0))
    assert s.is_completed


def test_wait_timeout_raises(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    with pytest.raises(TimeoutError):
        s.complete().wait(timeout=0.05)
