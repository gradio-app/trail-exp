"""Shared local HTTP gateway for MCP-embedded trail UI.

Port selection is internal: scan a fixed loopback range and bind the first
free port. MCP Apps CSP declares the whole range up front.
"""

from __future__ import annotations

import json
import logging
import mimetypes
import os
import re
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable, TYPE_CHECKING

from .errors import SessionAlreadyCompleted, SessionError
from .server import _find_ui_dist, _is_within, _read_schema_json

if TYPE_CHECKING:
    from .lifecycle import LabelingSession

logger = logging.getLogger(__name__)

UI_GATEWAY_HOST = "127.0.0.1"
CSP_PORT_START = 7299
CSP_PORT_END = 7319
GATEWAY_PING_PATH = "/__trail/ping"
GATEWAY_SERVICE = "trail-ui-gateway"

_port_lock = threading.Lock()
_owned_by_port: dict[int, "UiGatewayHandle"] = {}
_allocated_port: int | None = None


def csp_loopback_origins() -> list[str]:
    """Origins for MCP Apps CSP — covers every port we may bind internally."""
    ports = range(CSP_PORT_START, CSP_PORT_END + 1)
    return [
        *(f"http://127.0.0.1:{p}" for p in ports),
        *(f"http://localhost:{p}" for p in ports),
    ]


def ui_gateway_port() -> int | None:
    """Return the port bound by this process, if the gateway has started."""
    return _allocated_port


def gateway_base_url(port: int | None = None) -> str:
    p = _allocated_port if port is None else port
    if p is None:
        raise SessionError("trail UI gateway has not started yet")
    return f"http://{UI_GATEWAY_HOST}:{p}/"


def _ports_to_try() -> list[int]:
    preferred = os.environ.get("TRAIL_UI_GATEWAY_PORT")
    if preferred is not None and preferred != "":
        try:
            first = [int(preferred)]
        except ValueError:
            first = []
    else:
        first = []
    rest = [
        p
        for p in range(CSP_PORT_START, CSP_PORT_END + 1)
        if p not in first
    ]
    return first + rest


_SESSION_PATH_RE = re.compile(
    r"^/session/(?P<session_id>[0-9a-f]{32})(?P<suffix>/.*)?$"
)


class UiGatewayHandle:
    def __init__(
        self, httpd: ThreadingHTTPServer, thread: threading.Thread, base_url: str
    ) -> None:
        self.httpd = httpd
        self.thread = thread
        self.base_url = base_url
        self.port = httpd.server_address[1]

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)


class UiGateway:
    """One loopback server multiplexing many labeling sessions by id."""

    def __init__(
        self,
        resolve_session: Callable[[str], "LabelingSession"],
    ) -> None:
        self._resolve_session = resolve_session
        self._handle: UiGatewayHandle | None = None
        self._lock = threading.Lock()

    def ensure_started(self) -> str:
        global _allocated_port

        with _port_lock:
            if _allocated_port is not None:
                existing = _owned_by_port.get(_allocated_port)
                if existing is not None:
                    return existing.base_url

        with self._lock:
            if self._handle is not None:
                return self._handle.base_url

            handler_cls = _make_gateway_handler(self._resolve_session)
            last_error: OSError | None = None
            for port in _ports_to_try():
                try:
                    httpd = ThreadingHTTPServer(
                        (UI_GATEWAY_HOST, port), handler_cls
                    )
                except OSError as e:
                    last_error = e
                    continue
                base_url = f"http://{UI_GATEWAY_HOST}:{port}/"
                thread = threading.Thread(
                    target=httpd.serve_forever,
                    name=f"trail-ui-gateway-{port}",
                    daemon=True,
                )
                thread.start()
                self._handle = UiGatewayHandle(httpd, thread, base_url)
                with _port_lock:
                    _allocated_port = port
                    _owned_by_port[port] = self._handle
                logger.info("trail UI gateway listening on %s", base_url)
                return base_url

            raise SessionError(
                "trail UI gateway could not bind a loopback port"
            ) from last_error

    def ui_url_for(self, session_id: str) -> str:
        base = self.ensure_started()
        query = urllib.parse.urlencode({"session_id": session_id})
        return f"{base}?{query}"

    def stop(self) -> None:
        global _allocated_port

        with self._lock:
            handle = self._handle
            self._handle = None
        if handle is None:
            return
        with _port_lock:
            _owned_by_port.pop(handle.port, None)
            if _allocated_port == handle.port:
                _allocated_port = None
        handle.stop()


def _make_gateway_handler(
    resolve_session: Callable[[str], "LabelingSession"],
) -> type[BaseHTTPRequestHandler]:
    ui_dist = _find_ui_dist()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path == GATEWAY_PING_PATH:
                self._send_json({"service": GATEWAY_SERVICE})
                return
            match = _SESSION_PATH_RE.match(path)
            if match is not None:
                session_id = match.group("session_id")
                suffix = match.group("suffix") or ""
                try:
                    session = resolve_session(session_id)
                except Exception as e:
                    self._send_json({"error": str(e)}, status=404)
                    return
                self._dispatch_session_get(session, suffix, parsed.query)
                return
            if ui_dist is not None:
                self._serve_static(ui_dist, path)
                return
            if path == "/":
                self._send_html(_missing_ui_html())
                return
            self._send_json({"error": "not found"}, status=404)

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            match = _SESSION_PATH_RE.match(parsed.path)
            if match is None:
                self._send_json({"error": "not found"}, status=404)
                return
            session_id = match.group("session_id")
            suffix = match.group("suffix") or ""
            try:
                session = resolve_session(session_id)
            except Exception as e:
                self._send_json({"error": str(e)}, status=404)
                return
            body = self._read_body()
            if body is None:
                return
            self._dispatch_session_post(session, suffix, body)

        def _dispatch_session_get(
            self, session: "LabelingSession", suffix: str, query: str
        ) -> None:
            if suffix == "/schema":
                self._send_json(_read_schema_json(session))
                return
            if suffix == "/state":
                self._send_json(session.read())
                return
            if suffix == "/status":
                self._send_json(
                    {
                        "session_id": session.session_id,
                        "completed": session.is_completed,
                    }
                )
                return
            if suffix == "/diff":
                params = urllib.parse.parse_qs(query)
                since_values = params.get("since", [])
                since = since_values[0] if since_values else None
                try:
                    changes, cursor = session.diff(since=since)
                except ValueError as e:
                    self._send_json({"error": str(e)}, status=400)
                    return
                self._send_json({"changes": changes, "cursor": cursor})
                return
            self._send_json({"error": "not found"}, status=404)

        def _dispatch_session_post(
            self, session: "LabelingSession", suffix: str, body: dict[str, Any]
        ) -> None:
            if suffix == "/state":
                self._handle_post_state(session, body)
                return
            if suffix == "/complete":
                success, blockers = session._submit_complete()
                self._send_json({"success": success, "blockers": blockers})
                return
            self._send_json({"error": "not found"}, status=404)

        def _handle_post_state(
            self, session: "LabelingSession", body: dict[str, Any]
        ) -> None:
            field_path = body.get("path")
            if not isinstance(field_path, str) or not field_path:
                self._send_json(
                    {"error": "missing or invalid 'path'"}, status=400
                )
                return
            if "value" not in body:
                self._send_json({"error": "missing 'value'"}, status=400)
                return
            value = body["value"]
            try:
                valid, message = session._submit_change(field_path, value)
            except SessionAlreadyCompleted as e:
                self._send_json({"error": str(e)}, status=409)
                return
            except KeyError as e:
                self._send_json({"error": str(e)}, status=400)
                return
            self._send_json({"valid": valid, "message": message})

        def _serve_static(self, root: Path, request_path: str) -> None:
            rel = request_path.lstrip("/")
            if rel == "":
                candidate = root / "index.html"
            else:
                candidate = (root / rel).resolve()
                if not _is_within(root, candidate):
                    self._send_json({"error": "forbidden"}, status=403)
                    return
                if not candidate.is_file():
                    candidate = root / "index.html"
            if not candidate.is_file():
                self._send_json({"error": "not found"}, status=404)
                return
            content_type, _ = mimetypes.guess_type(candidate.name)
            if content_type is None:
                content_type = "application/octet-stream"
            body = candidate.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_body(self) -> dict[str, Any] | None:
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(
                    {"error": "invalid Content-Length"}, status=400
                )
                return None
            raw = self.rfile.read(length) if length > 0 else b""
            if not raw:
                self._send_json({"error": "empty body"}, status=400)
                return None
            try:
                data = json.loads(raw.decode("utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError) as e:
                self._send_json({"error": f"malformed JSON: {e}"}, status=400)
                return None
            if not isinstance(data, dict):
                self._send_json(
                    {"error": "body must be a JSON object"}, status=400
                )
                return None
            return data

        def _send_json(self, payload: Any, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _send_html(self, html: str) -> None:
            body = html.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    return Handler


def _missing_ui_html() -> str:
    return """<!doctype html>
<html><head><meta charset="utf-8"><title>trail</title></head>
<body><p>trail UI build not found. Run <code>npm run build</code> in <code>ui/</code>.</p></body>
</html>
"""
