from __future__ import annotations

import json
import mimetypes
import os
import threading
import urllib.parse
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, TYPE_CHECKING

from .errors import SessionAlreadyCompleted

if TYPE_CHECKING:
    from .lifecycle import LabelingSession


API_GET_PATHS = frozenset({"/schema", "/state", "/diff", "/status"})
API_POST_PATHS = frozenset({"/state", "/complete"})


class ServerHandle:
    def __init__(
        self, httpd: ThreadingHTTPServer, thread: threading.Thread, url: str
    ) -> None:
        self.httpd = httpd
        self.thread = thread
        self.url = url

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=2)


def start_session_server(
    session: "LabelingSession", open_browser: bool = True
) -> ServerHandle:
    handler_cls = _make_handler(session)
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), handler_cls)
    port = httpd.server_address[1]
    url = f"http://127.0.0.1:{port}/"

    thread = threading.Thread(
        target=httpd.serve_forever, name=f"trail-session-{port}", daemon=True
    )
    thread.start()

    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass

    return ServerHandle(httpd, thread, url)


def _make_handler(session: "LabelingSession") -> type[BaseHTTPRequestHandler]:
    ui_dist = _find_ui_dist()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            if path == "/schema":
                self._send_json(_read_schema_json(session))
                return
            if path == "/state":
                self._send_json(session.read())
                return
            if path == "/status":
                self._send_json(
                    {
                        "session_id": session.session_id,
                        "completed": session.is_completed,
                    }
                )
                return
            if path == "/diff":
                params = urllib.parse.parse_qs(parsed.query)
                since_values = params.get("since", [])
                since = since_values[0] if since_values else None
                try:
                    changes, cursor = session.diff(since=since)
                except ValueError as e:
                    self._send_json({"error": str(e)}, status=400)
                    return
                self._send_json({"changes": changes, "cursor": cursor})
                return
            if ui_dist is not None:
                self._serve_static(ui_dist, path)
                return
            if path == "/":
                self._send_html(_placeholder_html(session))
                return
            self._send_json({"error": "not found"}, status=404)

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
                    # SPA fallback: any unknown path that isn't an asset
                    # request goes to index.html so the client router can
                    # take over.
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

        def do_POST(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path
            body = self._read_body()
            if body is None:
                return
            if path == "/state":
                self._handle_post_state(body)
            elif path == "/complete":
                success, blockers = session._submit_complete()
                self._send_json({"success": success, "blockers": blockers})
            else:
                self._send_json({"error": "not found"}, status=404)

        def _handle_post_state(self, body: dict[str, Any]) -> None:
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


def _find_ui_dist() -> Path | None:
    env = os.environ.get("TRAIL_UI_DIST")
    if env:
        candidate = Path(env)
        return candidate if candidate.is_dir() else None
    packaged = Path(__file__).resolve().parent.parent / "ui_dist"
    if packaged.is_dir():
        return packaged
    here = Path(__file__).resolve()
    for parent in here.parents:
        candidate = parent / "ui" / "build"
        if candidate.is_dir():
            return candidate
    return None


def _is_within(root: Path, candidate: Path) -> bool:
    try:
        candidate.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _read_schema_json(session: "LabelingSession") -> dict[str, Any]:
    text = session.artifact().schema_path.read_text(encoding="utf-8")
    return json.loads(text)


def _placeholder_html(session: "LabelingSession") -> str:
    sid = session.session_id
    status = "completed" if session.is_completed else "in progress"
    return f"""<!doctype html>
<html>
<head><meta charset="utf-8"><title>trail session {sid}</title></head>
<body>
<h1>trail session</h1>
<p><code>session_id={sid}</code> &mdash; <em>{status}</em></p>
<p>The browser UI is not implemented in v1 yet. Use the JSON API:</p>
<ul>
<li><code>GET /schema</code></li>
<li><code>GET /state</code></li>
<li><code>GET /status</code></li>
<li><code>GET /diff?since=&lt;cursor&gt;</code></li>
<li><code>POST /state</code> with body <code>{{"path": "...", "value": ...}}</code></li>
<li><code>POST /complete</code></li>
</ul>
</body>
</html>
"""
