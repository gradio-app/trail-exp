from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Annotated

import pytest

from trail import LabelingSession, Schema, Slider


class Review(Schema):
    summary: str
    score: Annotated[int, Slider(min=0, max=10)]


def _request(url, method="GET", body=None):
    data = None
    headers = {}
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.getcode(), resp.read().decode("utf-8")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8")


@pytest.fixture
def started_session(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    url = s.start(open_browser=False)
    try:
        yield s, url
    finally:
        s.stop()


def test_start_returns_localhost_url(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    url = s.start(open_browser=False)
    try:
        assert url.startswith("http://127.0.0.1:")
        assert url.endswith("/")
    finally:
        s.stop()


def test_start_is_idempotent(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    url1 = s.start(open_browser=False)
    url2 = s.start(open_browser=False)
    try:
        assert url1 == url2
    finally:
        s.stop()


def test_two_sessions_get_distinct_ports(tmp_path):
    s1 = LabelingSession(Review, working_dir=tmp_path / "a")
    s2 = LabelingSession(Review, working_dir=tmp_path / "b")
    url1 = s1.start(open_browser=False)
    url2 = s2.start(open_browser=False)
    try:
        assert url1 != url2
    finally:
        s1.stop()
        s2.stop()


def test_root_serves_html(started_session):
    """Root returns an HTML page — either the built SPA shell or the
    no-build-fallback placeholder."""
    _, url = started_session
    status, body = _request(url)
    assert status == 200
    assert body.lstrip().lower().startswith("<!doctype html")


def test_get_state_endpoint(started_session):
    _, url = started_session
    status, body = _request(url + "state")
    assert status == 200
    assert json.loads(body) == {}


def test_get_schema_endpoint(started_session):
    _, url = started_session
    status, body = _request(url + "schema")
    assert status == 200
    schema = json.loads(body)
    assert "properties" in schema
    assert "summary" in schema["properties"]


def test_post_state_writes_event(started_session):
    s, url = started_session
    status, body = _request(
        url + "state", method="POST", body={"path": "summary", "value": "hi"}
    )
    assert status == 200
    assert json.loads(body) == {"valid": True, "message": None}
    assert s.read() == {"summary": "hi"}


def test_post_state_with_invalid_value_still_persists(started_session):
    s, url = started_session
    status, body = _request(
        url + "state", method="POST", body={"path": "score", "value": 999}
    )
    assert status == 200
    payload = json.loads(body)
    assert payload["valid"] is False
    assert s.read() == {"score": 999}


def test_post_complete_with_blockers(started_session):
    _, url = started_session
    status, body = _request(url + "complete", method="POST", body={})
    assert status == 200
    payload = json.loads(body)
    assert payload["success"] is False
    assert payload["blockers"]


def test_post_complete_when_valid(started_session):
    s, url = started_session
    _request(url + "state", method="POST", body={"path": "summary", "value": "x"})
    _request(url + "state", method="POST", body={"path": "score", "value": 4})
    status, body = _request(url + "complete", method="POST", body={})
    assert status == 200
    assert json.loads(body) == {"success": True, "blockers": []}
    assert s.is_completed


def test_writes_refused_after_completion(started_session):
    s, url = started_session
    _request(url + "state", method="POST", body={"path": "summary", "value": "x"})
    _request(url + "state", method="POST", body={"path": "score", "value": 4})
    _request(url + "complete", method="POST", body={})
    status, _ = _request(
        url + "state", method="POST", body={"path": "summary", "value": "after"}
    )
    assert status == 409
    assert s.read() == {"summary": "x", "score": 4}


def test_tunnel_true_raises(tmp_path):
    s = LabelingSession(Review, working_dir=tmp_path)
    with pytest.raises(NotImplementedError):
        s.start(open_browser=False, tunnel=True)
