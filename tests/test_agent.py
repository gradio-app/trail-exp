from __future__ import annotations

import pytest

from trail import (
    DEFAULT_ELICITATION_PROMPT,
    LabelingSession,
    Schema,
    SessionNotStarted,
    make_elicitation_request,
)


class Tiny(Schema):
    text: str


def test_make_elicitation_request_default_payload(tmp_path):
    s = LabelingSession(Tiny, working_dir=tmp_path)
    url = s.start(open_browser=False)
    try:
        payload = make_elicitation_request(s)
    finally:
        s.stop()

    assert payload["method"] == "elicitation/create"
    params = payload["params"]
    assert DEFAULT_ELICITATION_PROMPT in params["message"]
    assert url in params["message"]
    schema = params["requestedSchema"]
    assert schema["type"] == "object"
    assert "reply" in schema["properties"]
    assert schema["required"] == ["reply"]


def test_make_elicitation_request_custom_prompt(tmp_path):
    s = LabelingSession(Tiny, working_dir=tmp_path)
    url = s.start(open_browser=False)
    try:
        payload = make_elicitation_request(s, prompt="Please grade these.")
    finally:
        s.stop()
    assert "Please grade these." in payload["params"]["message"]
    assert url in payload["params"]["message"]


def test_make_elicitation_request_host_kwargs_passthrough(tmp_path):
    s = LabelingSession(Tiny, working_dir=tmp_path)
    s.start(open_browser=False)
    try:
        payload = make_elicitation_request(
            s,
            prompt="Hi",
            timeout_ms=30_000,
            requestedSchema={"type": "object", "properties": {}, "required": []},
        )
    finally:
        s.stop()
    params = payload["params"]
    assert params["timeout_ms"] == 30_000
    assert params["requestedSchema"]["properties"] == {}


def test_make_elicitation_request_message_override(tmp_path):
    s = LabelingSession(Tiny, working_dir=tmp_path)
    url = s.start(open_browser=False)
    try:
        payload = make_elicitation_request(s, message="See the link.")
    finally:
        s.stop()
    # Caller-supplied message replaces the default entirely; the URL is
    # whatever they chose to embed in it (here, nothing — that's the
    # caller's responsibility once they override).
    assert payload["params"]["message"] == "See the link."
    assert url not in payload["params"]["message"]


def test_make_elicitation_request_before_start_errors(tmp_path):
    s = LabelingSession(Tiny, working_dir=tmp_path)
    with pytest.raises(SessionNotStarted):
        make_elicitation_request(s)


def test_make_elicitation_request_after_stop_errors(tmp_path):
    s = LabelingSession(Tiny, working_dir=tmp_path)
    s.start(open_browser=False)
    s.stop()
    with pytest.raises(SessionNotStarted):
        make_elicitation_request(s)
