from __future__ import annotations

import json
import urllib.request

import pytest

from trail.mcp import TrailMCPServer

REVIEW_SCHEMA = {
    "type": "object",
    "properties": {
        "summary": {"type": "string"},
        "score": {
            "type": "integer",
            "x-trail": {"slider": {"min": 0, "max": 10, "step": 1}},
        },
    },
    "required": ["summary", "score"],
}


@pytest.fixture
def server(tmp_path, monkeypatch):
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    monkeypatch.setenv("TRAIL_UI_GATEWAY_PORT", str(port))
    s = TrailMCPServer(root=tmp_path)
    try:
        yield s
    finally:
        s.shutdown()


def _get(url: str) -> tuple[int, dict]:
    with urllib.request.urlopen(url) as resp:
        return resp.status, json.loads(resp.read().decode())


def test_gateway_ping(monkeypatch):
    import socket

    from trail.session.gateway import GATEWAY_PING_PATH, UiGateway

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    monkeypatch.setenv("TRAIL_UI_GATEWAY_PORT", str(port))

    def _missing(_session_id: str):
        raise RuntimeError("not used")

    gw = UiGateway(_missing)
    base = gw.ensure_started()
    status, body = _get(f"{base.rstrip('/')}{GATEWAY_PING_PATH}")
    assert status == 200
    assert body["service"] == "trail-ui-gateway"
    gw.stop()


def test_gateway_reuses_listener_per_port_in_process(tmp_path, monkeypatch):
    import socket

    from trail.session.gateway import UiGateway, gateway_base_url

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    monkeypatch.setenv("TRAIL_UI_GATEWAY_PORT", str(port))

    server = TrailMCPServer(root=tmp_path)
    try:
        server.start_session(schema=REVIEW_SCHEMA)
        server.get_active_session()
        other = UiGateway(server._get_or_resume)
        assert other.ensure_started() == gateway_base_url(port)
    finally:
        server.shutdown()


def test_gateway_scans_when_preferred_port_busy(monkeypatch):
    import socket

    from trail.session.gateway import CSP_PORT_END, CSP_PORT_START, UiGateway

    blocked_port = None
    expected_port = None
    for port in range(CSP_PORT_START, CSP_PORT_END):
        try:
            probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            probe.bind(("127.0.0.1", port))
            probe.close()
            next_probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            next_probe.bind(("127.0.0.1", port + 1))
            next_probe.close()
        except OSError:
            continue
        blocked_port = port
        expected_port = port + 1
        break

    if blocked_port is None:
        pytest.skip("no two consecutive free ports in CSP range")

    monkeypatch.setenv("TRAIL_UI_GATEWAY_PORT", str(blocked_port))

    blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    blocker.bind(("127.0.0.1", blocked_port))
    blocker.listen(1)

    def _missing(_session_id: str):
        raise RuntimeError("not used")

    gw = UiGateway(_missing)
    try:
        base = gw.ensure_started()
        assert f":{expected_port}/" in base
    finally:
        gw.stop()
        blocker.close()


def test_gateway_routes_session_api_by_id(server):
    started = server.start_session(
        schema=REVIEW_SCHEMA,
        data={"summary": "hi", "score": 3},
    )
    sid = started["session_id"]
    active = server.get_active_session()
    base = active["ui_base"]

    status, body = _get(f"{base}session/{sid}/schema")
    assert status == 200
    assert "properties" in body

    status, body = _get(f"{base}session/{sid}/state")
    assert status == 200
    assert body["summary"] == "hi"

    status, body = _get(f"{base}session/{sid}/status")
    assert status == 200
    assert body["session_id"] == sid
    assert body["completed"] is False
