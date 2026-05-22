from __future__ import annotations

import json
import time

import pytest

from fastmcp.exceptions import ToolError

from trail.mcp import BadSeed, SessionNotFound, TrailMCPServer
from trail.schema import UnsupportedJsonSchema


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


def test_start_session_returns_url_and_elicitation(server):
    result = server.start_session(schema=REVIEW_SCHEMA)
    assert result["url"].startswith("http://127.0.0.1:")
    assert len(result["session_id"]) == 32  # uuid hex
    assert result["elicitation"]["method"] == "elicitation/create"
    assert result["url"] in result["elicitation"]["params"]["message"]


def test_start_session_writes_working_dir_under_root(server, tmp_path):
    result = server.start_session(schema=REVIEW_SCHEMA)
    wd = tmp_path / result["session_id"]
    assert (wd / "schema.json").is_file()
    assert (wd / "manifest.toml").is_file()
    assert (wd / "events.jsonl").is_file()


def test_start_session_rejects_bad_seed(server):
    with pytest.raises(BadSeed):
        server.start_session(
            schema=REVIEW_SCHEMA, data={"summary": "ok", "score": "not-a-number"}
        )


def test_start_session_rejects_unsupported_schema(server):
    bad = {
        "type": "object",
        "properties": {"x": {"oneOf": [{"type": "string"}, {"type": "integer"}]}},
        "required": ["x"],
    }
    with pytest.raises(UnsupportedJsonSchema):
        server.start_session(schema=bad)


def test_read_state_returns_seed(server):
    result = server.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "hi", "score": 4}
    )
    state = server.read_state(result["session_id"])
    assert state["state"] == {"summary": "hi", "score": 4}
    assert state["completion_status"] == "in_progress"
    assert isinstance(state["schema_hash"], str)


def test_read_state_unknown_session_errors(server):
    with pytest.raises(SessionNotFound):
        server.read_state("not-a-real-id")


def test_diff_state_round_trips_cursor(server):
    started = server.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "hi", "score": 4}
    )
    sid = started["session_id"]

    first = server.diff_state(sid, since=None)
    assert first["changes"]
    cursor = first["next_cursor"]
    second = server.diff_state(sid, since=cursor)
    assert second["changes"] == []
    assert second["next_cursor"] == cursor

    # Edit something via the underlying session's HTTP/state path so the
    # cursor advances.
    server._entries[sid].session._submit_change("summary", "edited")
    third = server.diff_state(sid, since=cursor)
    assert third["changes"]
    assert third["next_cursor"] != cursor


def test_complete_session_in_progress(server):
    started = server.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "hi", "score": 4}
    )
    result = server.complete_session(started["session_id"])
    assert result == {"completion_status": "in_progress"}


def test_complete_session_completed(server):
    started = server.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "hi", "score": 4}
    )
    sid = started["session_id"]
    server._entries[sid].session._submit_complete()
    result = server.complete_session(sid)
    assert result["completion_status"] == "completed"
    assert result["state"] == {"summary": "hi", "score": 4}
    assert result["artifact_path"].endswith(sid)


def test_append_trace_writes_jsonl(server, tmp_path):
    started = server.start_session(schema=REVIEW_SCHEMA)
    sid = started["session_id"]
    assert server.append_trace(sid, {"event": "step", "n": 1}) == {"ok": True}
    server.append_trace(sid, {"event": "step", "n": 2})

    trace_path = tmp_path / sid / "agent_trace.jsonl"
    lines = [json.loads(l) for l in trace_path.read_text().splitlines() if l]
    assert [e["n"] for e in lines] == [1, 2]


def test_start_session_always_creates_new_id(server):
    a = server.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "a", "score": 1}
    )
    b = server.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "b", "score": 2}
    )
    assert b["session_id"] != a["session_id"]
    assert server.read_state(a["session_id"])["state"]["summary"] == "a"
    assert server.read_state(b["session_id"])["state"]["summary"] == "b"


def test_start_session_after_complete_creates_new(server):
    a = server.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "a", "score": 1}
    )
    server._get_or_resume(a["session_id"])._submit_complete()
    b = server.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "b", "score": 2}
    )
    assert b["session_id"] != a["session_id"]


def test_start_session_allows_different_schema_while_in_progress(server):
    started = server.start_session(schema=REVIEW_SCHEMA)
    other_schema = {
        "type": "object",
        "properties": {"note": {"type": "string"}},
        "required": ["note"],
    }
    other = server.start_session(schema=other_schema, data={"note": "x"})
    assert other["session_id"] != started["session_id"]


def test_wrapper_restart_clears_active_session(tmp_path, monkeypatch):
    import socket

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    sock.close()
    monkeypatch.setenv("TRAIL_UI_GATEWAY_PORT", str(port))

    first = TrailMCPServer(root=tmp_path)
    started = first.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "persisted", "score": 3}
    )
    sid = started["session_id"]
    first.shutdown()

    second = TrailMCPServer(root=tmp_path)
    try:
        with pytest.raises(ToolError):
            second.get_active_session()
        again = second.start_session(schema=REVIEW_SCHEMA)
        assert again["session_id"] != sid
    finally:
        second.shutdown()


def test_wrapper_restart_resumes_session(tmp_path):
    first = TrailMCPServer(root=tmp_path)
    started = first.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "persisted", "score": 3}
    )
    sid = started["session_id"]
    first._entries[sid].session._submit_change("summary", "edited")
    first.shutdown()

    second = TrailMCPServer(root=tmp_path)
    try:
        state = second.read_state(sid)
    finally:
        second.shutdown()
    assert state["state"] == {"summary": "edited", "score": 3}


def test_no_tool_modifies_state_after_start(server):
    """Per spec req 11: no v1 tool other than start_session writes to state."""
    started = server.start_session(
        schema=REVIEW_SCHEMA, data={"summary": "hi", "score": 4}
    )
    sid = started["session_id"]
    before = server.read_state(sid)["state"]
    server.read_state(sid)
    server.diff_state(sid, since=None)
    server.complete_session(sid)
    server.append_trace(sid, {"e": "x"})
    after = server.read_state(sid)["state"]
    assert before == after


def test_build_fastmcp_app_registers_tools(server):
    import asyncio

    from trail.mcp import build_fastmcp_app

    app = build_fastmcp_app(server)
    tools = asyncio.run(app.list_tools())
    names = {t.name for t in tools}
    assert names == {
        "start_session",
        "get_active_session",
        "read_state",
        "diff_state",
        "complete_session",
        "append_trace",
    }


def _tool_payload(result):
    """Extract a tool's structured result from a FastMCP client call."""
    if getattr(result, "structured_content", None) is not None:
        return result.structured_content
    content = result.content[0]
    return getattr(content, "data", content)


def test_start_session_fires_elicit_and_auto_completes(server):
    import asyncio

    from fastmcp import Client

    from trail.mcp import build_fastmcp_app

    app = build_fastmcp_app(server)

    async def handler(message, response_type, params, context):
        # Imitate the human pressing Done in the browser before replying
        # to the elicit. The session must already be completed when the
        # tool's auto-complete branch runs.
        assert "127.0.0.1" in message
        [sid] = list(server._entries)
        server._entries[sid].session._submit_complete()
        return {"reply": "done"}

    async def run():
        async with Client(app, elicitation_handler=handler) as client:
            return await client.call_tool(
                "start_session",
                arguments={
                    "schema": REVIEW_SCHEMA,
                    "data": {"summary": "hi", "score": 4},
                },
            )

    raw = asyncio.run(run())
    result = _tool_payload(raw)
    assert result["outcome"] == "completed"
    assert result["completion_status"] == "completed"
    assert result["state"] == {"summary": "hi", "score": 4}
    assert result["artifact_path"].endswith(result["session_id"])


def test_start_session_mcp_apps_for_sep_2133_host(server, monkeypatch):
    """SEP-2133-capable hosts get an inline session iframe, not a preload URI.

    Binding ``resourceUri`` on the tool makes hosts (Cursor) render a static
    shell that never receives the per-session URL. The live URL is in tool
  ``content`` instead."""
    import asyncio

    from fastmcp import Client
    from fastmcp.apps.config import UI_EXTENSION_ID
    from fastmcp.server.context import Context

    from trail.mcp import UI_SESSION_RESOURCE_URI, build_fastmcp_app

    monkeypatch.setattr(
        Context,
        "client_supports_extension",
        lambda self, extension_id: extension_id == UI_EXTENSION_ID,
    )

    app = build_fastmcp_app(server)

    async def run():
        async with Client(app) as client:
            tools = await client.list_tools()
            start_tool = next(t for t in tools if t.name == "start_session")
            assert start_tool.meta is not None
            assert start_tool.meta["ui"]["resourceUri"] == UI_SESSION_RESOURCE_URI

            # Preload shell polls ``get_active_session`` when tool-result
            # notifications are missing (Cursor).
            preload = await client.read_resource(UI_SESSION_RESOURCE_URI)
            shell = preload[0].text
            assert "ui/initialize" in shell

            raw = await client.call_tool(
                "start_session",
                arguments={
                    "schema": REVIEW_SCHEMA,
                    "data": {"summary": "hi", "score": 4},
                },
            )
            return raw, shell

    raw, shell = asyncio.run(run())

    assert raw.content
    assert raw.content[0].type == "text"
    assert "trail panel" in raw.content[0].text
    assert all(block.type != "resource" for block in raw.content)
    assert "get_active_session" in shell
    assert "tools/call" in shell

    structured = raw.structured_content
    assert structured["outcome"] == "ui_rendered"
    assert structured["completion_status"] == "in_progress"
    assert structured["url"].startswith("http://127.0.0.1:")


def test_get_active_session_returns_gateway_url(server):
    started = server.start_session(schema=REVIEW_SCHEMA)
    active = server.get_active_session()
    assert active["session_id"] == started["session_id"]
    assert active["ui_base"].startswith("http://127.0.0.1:")
    assert f"session_id={started['session_id']}" in active["url"]
    assert active["url"].startswith(active["ui_base"])


def test_get_active_session_errors_before_start(server, tmp_path):
    empty = TrailMCPServer(root=tmp_path / "empty")
    with pytest.raises(ToolError):
        empty.get_active_session()


def test_loopback_csp_includes_gateway_port_range():
    from trail.mcp import _loopback_csp
    from trail.session.gateway import CSP_PORT_END, CSP_PORT_START

    csp = _loopback_csp()
    assert csp.frame_domains is not None
    for port in range(CSP_PORT_START, CSP_PORT_END + 1):
        assert f"http://127.0.0.1:{port}" in csp.frame_domains
        assert f"http://localhost:{port}" in csp.frame_domains


def test_mcp_app_shell_bridges_done_to_tools_call():
    """Done in the nested trail iframe must become MCP Apps tools/call."""
    from trail.mcp import _MCP_APP_SHELL_HTML

    assert 'data.type === "tool"' in _MCP_APP_SHELL_HTML
    assert 'request("tools/call"' in _MCP_APP_SHELL_HTML
    assert 'request("ui/message"' in _MCP_APP_SHELL_HTML
    assert "complete_session" in _MCP_APP_SHELL_HTML


def test_mcp_app_shell_parses_url_from_text_when_structured_missing():
    """Hosts may forward tool-result ``content`` but drop ``structuredContent``."""
    from trail.mcp import _MCP_APP_SHELL_HTML

    assert "trail-session-url:" in _MCP_APP_SHELL_HTML
    assert "structured_content" in _MCP_APP_SHELL_HTML
    assert "LOOPBACK_URL_RE" in _MCP_APP_SHELL_HTML


def test_start_session_returns_ui_resource_for_whitelisted_client(server, monkeypatch):
    """Claude Code (and consumer Claude Desktop) render MCP-UI iframes
    per Anthropic's docs, but their MCP clients don't yet declare the
    SEP-2133 ``io.modelcontextprotocol/ui`` extension during initialize.
    The wrapper recognizes them by ``clientInfo.name`` and returns the
    iframe resource anyway."""
    import asyncio

    from fastmcp import Client
    from fastmcp.server.context import Context

    import trail.mcp as mcp_mod
    from trail.mcp import build_fastmcp_app

    # Whitelist-only path: no SEP-2133, so the inline EmbeddedResource
    # handoff remains.
    monkeypatch.setattr(
        mcp_mod, "_client_is_known_ui_capable", lambda ctx: True
    )
    monkeypatch.setattr(
        Context,
        "client_supports_extension",
        lambda self, extension_id: False,
    )

    app = build_fastmcp_app(server)

    async def run():
        async with Client(app) as client:
            return await client.call_tool(
                "start_session",
                arguments={
                    "schema": REVIEW_SCHEMA,
                    "data": {"summary": "hi", "score": 4},
                },
            )

    raw = asyncio.run(run())

    block = raw.content[0]
    assert block.type == "resource"
    assert str(block.resource.uri).startswith("ui://trail/")
    assert block.resource.mimeType == "text/html;profile=mcp-app"
    assert raw.structured_content["outcome"] == "ui_rendered"


def test_start_session_prefers_url_elicit_when_advertised(server, monkeypatch):
    """When the host advertises ``capabilities.elicitation.url`` (a
    ``UrlElicitationCapability``), ``start_session`` should call
    ``session.elicit_url`` with the live session URL rather than the
    classic form-mode elicit. On Accept we auto-complete just like the
    form-mode path."""
    import asyncio

    from fastmcp import Client
    from mcp.types import ElicitResult, UrlElicitationCapability

    from trail.mcp import build_fastmcp_app
    import trail.mcp as mcp_mod

    # Pretend the connected host advertises url-mode elicit. The
    # in-process ``Client`` exposes no client_params we can mutate, so
    # we shim the wrapper's capability accessor directly.
    monkeypatch.setattr(
        mcp_mod,
        "_elicit_caps",
        lambda ctx: type(
            "C", (), {"url": UrlElicitationCapability(), "form": None}
        )(),
    )

    captured: dict[str, object] = {}

    async def fake_elicit_url(
        self, *, message, url, elicitation_id, related_request_id=None
    ):
        captured["message"] = message
        captured["url"] = url
        captured["elicitation_id"] = elicitation_id
        # Mirror the form-elicit accept test: the human presses Done in
        # the trail UI (so the session is completed) and then the host
        # closes the elicit with Accept.
        server._entries[elicitation_id].session._submit_complete()
        return ElicitResult(action="accept", content={})

    from mcp.server.session import ServerSession

    monkeypatch.setattr(ServerSession, "elicit_url", fake_elicit_url)

    app = build_fastmcp_app(server)

    async def run():
        async with Client(app) as client:
            return await client.call_tool(
                "start_session",
                arguments={
                    "schema": REVIEW_SCHEMA,
                    "data": {"summary": "hi", "score": 4},
                },
            )

    raw = asyncio.run(run())

    # elicit_url was called with the live session URL and session_id.
    assert captured["url"].startswith("http://127.0.0.1:")
    assert captured["elicitation_id"] == raw.structured_content["session_id"]

    # Accept → wrapper auto-completes and returns the artifact path.
    assert raw.structured_content["outcome"] == "completed"
    assert raw.structured_content["completion_status"] == "completed"


def test_start_session_decline_marks_cancelled(server):
    import asyncio

    from fastmcp import Client
    from fastmcp.client.elicitation import ElicitResult

    from trail.mcp import build_fastmcp_app

    app = build_fastmcp_app(server)

    async def handler(message, response_type, params, context):
        return ElicitResult(action="decline")

    async def run():
        async with Client(app, elicitation_handler=handler) as client:
            return await client.call_tool(
                "start_session",
                arguments={"schema": REVIEW_SCHEMA},
            )

    raw = asyncio.run(run())
    result = _tool_payload(raw)
    assert result["outcome"] == "cancelled"
    assert result["completion_status"] == "in_progress"
    [sid] = list(server._entries)
    assert result["session_id"] == sid
