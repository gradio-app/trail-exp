"""FastMCP wrapper for the session lifecycle.

Implements [[mcp-server-wrapper]]: an optional standalone server that
exposes ``start_session``, ``read_state``, ``diff_state``,
``complete_session``, and ``append_trace`` as MCP tools so any
MCP-capable agent can drive sessions without bespoke Python integration.

The wrapper owns a per-process registry keyed by ``session_id``. The
session_id is the directory name under the configurable root so a wrapper
restart can resume any session by reading its working directory through
the existing [[session-lifecycle]] resume path. The wrapper picks the
working directory; the agent never sees the path.

Hub publish/load is *not* exposed as tools per req 13 — agents that want
to publish call the Python API in their own code.

The FastMCP ``start_session`` tool fires an MCP elicitation against the
host after starting the session, so an MCP-capable host (e.g. Claude
Code) prompts the human directly. On Accept the tool auto-completes the
session and returns the artifact; on Decline/Cancel it stops the server
and reports the outcome. Hosts that don't support elicitation get the
classic non-blocking payload return.
"""

from __future__ import annotations

import json
import logging
import tomllib
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from fastmcp import Context, FastMCP
from fastmcp.apps.config import (
    AppConfig,
    ResourceCSP,
    UI_EXTENSION_ID,
)
from fastmcp.exceptions import ToolError
from fastmcp.tools.tool import ToolResult
from fastmcp.utilities.mime import UI_MIME_TYPE
from mcp.shared.exceptions import McpError
from mcp.types import EmbeddedResource, TextContent, TextResourceContents
from pydantic import AnyUrl, BaseModel, Field, ValidationError

from .agent import make_elicitation_request
from .schema import (
    UnsupportedJsonSchema,
    schema_from_json_schema,
)
from .session.errors import CorruptArtifact, SessionError
from .session.gateway import UiGateway, csp_loopback_origins
from .session.lifecycle import LabelingSession

logger = logging.getLogger(__name__)

# MCP Apps (SEP-2133) shell resource for ``start_session``. Hosts such as
# Cursor preload this static URI *before* calling the tool, then push the
# tool's ``structuredContent`` (``url``, ``session_id``) into the view via
# ``ui/notifications/tool-result``.
UI_SESSION_RESOURCE_URI = "ui://trail/view.html"

def _loopback_csp() -> ResourceCSP:
    """CSP for MCP App iframes — pre-declares the full internal port range."""
    origins = csp_loopback_origins()
    return ResourceCSP(
        connect_domains=origins,
        frame_domains=origins,
        resource_domains=origins,
    )


# ``resource_uri`` is required for hosts like Cursor to render any embed in
# the tool panel. The shell at ``UI_SESSION_RESOURCE_URI`` polls
# ``get_active_session`` when hosts omit ``ui/notifications/tool-result``.


class SessionNotFound(SessionError):
    """The wrapper has no record of the given ``session_id``."""


class BadSeed(SessionError):
    """The supplied seed data does not validate against the JSON Schema."""


_DEFAULT_ROOT = Path.home() / ".cache" / "trail" / "mcp"


@dataclass
class _Entry:
    session: LabelingSession
    schema_cls: type
    working_dir: Path
    url: str = ""


class TrailMCPServer:
    """Stateful wrapper that owns the registry of live + on-disk sessions.

    A single ``TrailMCPServer`` backs the five MCP tools. ``start_session``
    constructs and starts a session; subsequent tools resolve their
    ``session_id`` through ``_get_or_resume`` so a wrapper restart between
    a start and any later call still works (req 14).
    """

    def __init__(self, root: Path | str | None = None) -> None:
        self.root = Path(root) if root is not None else _DEFAULT_ROOT
        self.root.mkdir(parents=True, exist_ok=True)
        self._entries: dict[str, _Entry] = {}
        self._active_ui_session_id: str | None = None
        self._active_ui_url: str | None = None
        self._ui_gateway: UiGateway | None = None

    def start_session(
        self,
        schema: dict[str, Any],
        data: dict[str, Any] | None = None,
        prompt: str | None = None,
    ) -> dict[str, Any]:
        if not isinstance(schema, dict):
            raise UnsupportedJsonSchema(
                "schema must be a JSON Schema dict"
            )
        cls = schema_from_json_schema(schema, name="Session")
        if data is not None:
            try:
                cls.model_validate(data)
            except ValidationError as e:
                raise BadSeed(
                    f"seed data does not validate against the supplied "
                    f"JSON Schema: {e}"
                ) from e

        session_id = uuid.uuid4().hex
        working_dir = self.root / session_id
        session = LabelingSession(
            schema=cls,
            data=data,
            working_dir=working_dir,
            session_id=session_id,
        )
        url = session.start(open_browser=False)
        elicitation = make_elicitation_request(session, prompt=prompt)

        self._entries[session_id] = _Entry(
            session=session,
            schema_cls=cls,
            working_dir=working_dir,
            url=url,
        )
        self._active_ui_session_id = session_id
        self._active_ui_url = url
        return {
            "session_id": session_id,
            "url": url,
            "elicitation": elicitation,
        }

    def _ensure_ui_gateway(self) -> UiGateway:
        if self._ui_gateway is None:
            self._ui_gateway = UiGateway(self._get_or_resume)
        return self._ui_gateway

    def _ui_gateway_base_url(self) -> str:
        try:
            return self._ensure_ui_gateway().ensure_started()
        except SessionError as e:
            raise ToolError(str(e)) from e

    def get_active_session(self) -> dict[str, str]:
        """Return the most recent ``start_session`` for the MCP App shell."""
        if self._active_ui_session_id is None:
            raise ToolError(
                "no active labeling session — call start_session first"
            )
        session_id = self._active_ui_session_id
        ui_base = self._ui_gateway_base_url()
        gw = self._ensure_ui_gateway()
        return {
            "session_id": session_id,
            "ui_base": ui_base,
            "url": gw.ui_url_for(session_id),
        }

    def read_state(self, session_id: str) -> dict[str, Any]:
        session = self._get_or_resume(session_id)
        return {
            "state": session.read(),
            "completion_status": (
                "completed" if session.is_completed else "in_progress"
            ),
            "schema_hash": session._schema_hash,
        }

    def diff_state(
        self, session_id: str, since: str | None = None
    ) -> dict[str, Any]:
        session = self._get_or_resume(session_id)
        try:
            changes, cursor = session.diff(since=since)
        except ValueError as e:
            raise ValueError(f"invalid cursor: {e}") from e
        return {"changes": changes, "next_cursor": cursor}

    def complete_session(self, session_id: str) -> dict[str, Any]:
        session = self._get_or_resume(session_id)
        if not session.is_completed:
            return {"completion_status": "in_progress"}
        return {
            "completion_status": "completed",
            "state": session.read(),
            "artifact_path": str(session.working_dir),
        }

    def append_trace(
        self, session_id: str, event: dict[str, Any]
    ) -> dict[str, Any]:
        session = self._get_or_resume(session_id)
        session.append_trace(event)
        return {"ok": True}

    def shutdown(self) -> None:
        if self._ui_gateway is not None:
            self._ui_gateway.stop()
            self._ui_gateway = None
        for entry in self._entries.values():
            try:
                entry.session.stop()
            except Exception:
                logger.exception(
                    "error stopping session %s during shutdown",
                    entry.session.session_id,
                )
        self._entries.clear()

    def _get_or_resume(self, session_id: str) -> LabelingSession:
        entry = self._entries.get(session_id)
        if entry is not None:
            return entry.session

        working_dir = self._find_working_dir(session_id)
        if working_dir is None:
            raise SessionNotFound(
                f"session {session_id!r} not found in {self.root}"
            )

        schema_path = working_dir / "schema.json"
        if not schema_path.is_file():
            raise CorruptArtifact(
                f"session {session_id!r}: missing schema.json at "
                f"{schema_path}"
            )
        schema_js = json.loads(schema_path.read_text(encoding="utf-8"))
        cls = schema_from_json_schema(schema_js, name="Session")

        # Reconstruct the seed from event 0; the existing resume path will
        # verify that everything still hashes / matches.
        from .session.artifact import Artifact

        load = Artifact(working_dir).load()
        seed = load.events[0].get("value") or {}
        session = LabelingSession(
            schema=cls,
            data=seed,
            working_dir=working_dir,
            session_id=session_id,
        )
        self._entries[session_id] = _Entry(
            session=session,
            schema_cls=cls,
            working_dir=working_dir,
            url="",
        )
        return session

    def _find_working_dir(self, session_id: str) -> Path | None:
        candidate = self.root / session_id
        if (candidate / "manifest.toml").is_file():
            return candidate
        # Fallback: a previous wrapper used a different dir naming scheme
        # (or the agent set the session_id manually); fall back to scanning
        # manifests. This is fine for the v1 small-N regime.
        for child in self.root.iterdir():
            manifest = child / "manifest.toml"
            if not manifest.is_file():
                continue
            try:
                with open(manifest, "rb") as f:
                    data = tomllib.load(f)
            except (OSError, tomllib.TOMLDecodeError):
                continue
            if data.get("session_id") == session_id:
                return child
        return None


class _HumanReply(BaseModel):
    """Response schema for the human handoff elicitation.

    The reply is free-text but optional — pressing Accept with an empty
    field is the canonical "done" signal. Pressing Decline cancels the
    session.
    """

    reply: str = Field(
        default="done",
        description="Optional note; just press Accept when finished.",
    )


_UI_WRAPPER_TEMPLATE = """<!doctype html>
<html><head><meta charset="utf-8"><title>trail</title><style>
  html,body{{margin:0;padding:0;width:100%;height:100vh;min-height:640px;overflow:hidden;background:#fafaf7;}}
  body{{position:relative;}}
  iframe{{position:absolute;inset:0;border:0;width:100%;height:100%;display:block;}}
</style></head>
<body>
<iframe id="trail" src="{url}" allow="clipboard-write" referrerpolicy="no-referrer"></iframe>
<script>
  // Forward postMessage actions from the trail app up to the MCP host
  // (the trail UI lives one frame deeper than the host's iframe).
  var inner = document.getElementById('trail');
  window.addEventListener('message', function (e) {{
    if (inner && e.source === inner.contentWindow) {{
      window.parent.postMessage(e.data, '*');
    }}
  }});
</script>
</body></html>
"""

# Static MCP App shell. Preloadable before ``start_session`` runs; receives
# the live session URL from the host via ``ui/notifications/tool-result``.
_MCP_APP_SHELL_HTML = """<!doctype html>
<html><head><meta charset="utf-8"><title>trail</title><style>
  html,body{margin:0;padding:0;width:100%;height:100vh;min-height:640px;overflow:hidden;background:#fafaf7;font:14px/1.4 system-ui,sans-serif;}
  body{position:relative;display:flex;flex-direction:column;}
  #status{flex:1;display:flex;align-items:center;justify-content:center;min-height:640px;color:#555;}
  #trail{position:absolute;inset:0;border:0;width:100%;height:100%;display:none;}
</style></head>
<body>
<div id="status">Starting trail session…</div>
<iframe id="trail" allow="clipboard-write" referrerpolicy="no-referrer"></iframe>
<script>
(function () {
  var PROTOCOL = "2025-11-21";
  var PREFERRED_HEIGHT = 720;
  var parentWin = window.parent;
  var frame = document.getElementById("trail");
  var status = document.getElementById("status");
  var nextId = 1;
  var pending = Object.create(null);
  var hostReady = false;
  var queuedUrl = null;

  function post(msg) {
    parentWin.postMessage(msg, "*");
  }

  function request(method, params) {
    var id = nextId++;
    post({ jsonrpc: "2.0", id: id, method: method, params: params || {} });
    return new Promise(function (resolve, reject) {
      pending[id] = { resolve: resolve, reject: reject };
    });
  }

  function notify(method, params) {
    post({ jsonrpc: "2.0", method: method, params: params || {} });
  }

  function reportSize() {
    var h = Math.max(
      PREFERRED_HEIGHT,
      document.documentElement.scrollHeight || 0,
      document.body.scrollHeight || 0
    );
    notify("ui/notifications/size-changed", { height: h });
  }

  var LOOPBACK_URL_RE = /https?:\\/\\/127\\.0\\.0\\.1:\\d+\\/?/;

  function sessionUrl(params) {
    if (!params) return null;
    var sc = params.structuredContent || params.structured_content;
    if (sc && typeof sc === "object" && typeof sc.session_id === "string") {
      var base = sc.ui_base || sc.uiBase;
      if (typeof base === "string") {
        return base + "?session_id=" + encodeURIComponent(sc.session_id);
      }
    }
    if (sc && typeof sc === "object" && typeof sc.url === "string") {
      return sc.url;
    }
    var content = params.content;
    if (!Array.isArray(content)) return null;
    for (var i = 0; i < content.length; i++) {
      var block = content[i];
      if (!block || block.type !== "text" || typeof block.text !== "string") {
        continue;
      }
      var marker = block.text.match(/trail-session-url:\\s*(https?:\\/\\/[^\\s]+)/i);
      if (marker) return marker[1];
      var found = block.text.match(LOOPBACK_URL_RE);
      if (found) return found[0];
    }
    return null;
  }

  function mount(url) {
    if (!url) return;
    status.style.display = "none";
    frame.style.display = "block";
    frame.addEventListener("load", reportSize, { once: true });
    frame.src = url;
    reportSize();
  }

  function showWaitingForUrl() {
    if (frame.src) return;
    status.style.display = "flex";
    status.textContent =
      "Waiting for session URL from the MCP host. If this persists, open the session URL from the tool message in your browser.";
    reportSize();
  }

  function urlFromToolsCallResult(result) {
    if (!result) return null;
    var sc = result.structuredContent || result.structured_content;
    if (sc && typeof sc.session_id === "string") {
      var base = sc.ui_base || sc.uiBase;
      if (typeof base === "string") {
        return base + "?session_id=" + encodeURIComponent(sc.session_id);
      }
    }
    if (sc && typeof sc.url === "string") return sc.url;
    var content = result.content;
    if (!Array.isArray(content)) return null;
    for (var i = 0; i < content.length; i++) {
      var block = content[i];
      if (!block || block.type !== "text" || typeof block.text !== "string") {
        continue;
      }
      try {
        var parsed = JSON.parse(block.text);
        if (parsed && typeof parsed.url === "string") return parsed.url;
      } catch (e) {
        var m = block.text.match(LOOPBACK_URL_RE);
        if (m) return m[0];
      }
    }
    return null;
  }

  function pollActiveSession() {
    return request("tools/call", {
      name: "get_active_session",
      arguments: {},
    }).then(urlFromToolsCallResult);
  }

  var pollTimer = null;
  function startPolling() {
    if (pollTimer) return;
    pollTimer = setInterval(function () {
      if (frame.src) {
        clearInterval(pollTimer);
        pollTimer = null;
        return;
      }
      pollActiveSession()
        .then(function (url) {
          if (url) mount(url);
        })
        .catch(function () {});
    }, 400);
  }

  function handleToolPayload(params) {
    var url = sessionUrl(params);
    if (!url) return;
    if (hostReady) mount(url);
    else queuedUrl = url;
  }

  function forwardInnerMessage(data) {
    // Trail UI (nested iframe) uses the legacy MCP-UI {type:"tool"} bridge.
    // MCP Apps hosts (Cursor) expect JSON-RPC tools/call from the app shell.
    if (data && data.type === "tool" && data.payload) {
      var name = data.payload.toolName;
      var args = data.payload.params || {};
      request("tools/call", { name: name, arguments: args })
        .then(function (result) {
          if (name !== "complete_session") return;
          var sc =
            result &&
            (result.structuredContent || result.structured_content);
          if (!sc || sc.completion_status !== "completed") return;
          return request("ui/message", {
            role: "user",
            content: [
              {
                type: "text",
                text:
                  "Done — I finished labeling session " +
                  (args.session_id || sc.session_id || "") +
                  ". Please read the completed artifact and continue.",
              },
            ],
          });
        })
        .catch(function () {});
      return;
    }
    parentWin.postMessage(data, "*");
  }

  window.addEventListener("message", function (event) {
    if (event.source !== parentWin) {
      if (frame && event.source === frame.contentWindow) {
        forwardInnerMessage(event.data);
      }
      return;
    }
    var msg = event.data;
    if (!msg || msg.jsonrpc !== "2.0") return;

    if (msg.id != null && pending[msg.id]) {
      if (msg.error) pending[msg.id].reject(msg.error);
      else pending[msg.id].resolve(msg.result);
      delete pending[msg.id];
      return;
    }

    if (msg.method === "ui/notifications/tool-result") {
      handleToolPayload(msg.params);
      return;
    }
    if (msg.method === "ui/notifications/tool-input") {
      handleToolPayload(msg.params);
    }
  });

  request("ui/initialize", {
    protocolVersion: PROTOCOL,
    appInfo: { name: "trail", version: "1.0.0" },
    appCapabilities: {},
  })
    .then(function () {
      return notify("ui/notifications/initialized", {});
    })
    .then(function () {
      hostReady = true;
      reportSize();
      if (queuedUrl) mount(queuedUrl);
      else startPolling();
    })
    .catch(function (err) {
      status.textContent = "Failed to connect to MCP host: " + (err && err.message ? err.message : err);
    });

  setTimeout(showWaitingForUrl, 6000);
})();
</script>
</body></html>
"""


def _client_params(ctx: Context) -> Any:
    rc = getattr(ctx, "request_context", None)
    session = getattr(rc, "session", None) if rc is not None else None
    return getattr(session, "_client_params", None)


def _elicit_caps(ctx: Context) -> Any:
    cp = _client_params(ctx)
    caps = getattr(cp, "capabilities", None) if cp is not None else None
    return getattr(caps, "elicitation", None) if caps is not None else None


# Hosts that are known (per Anthropic's docs / public announcements) to
# render MCP App resources preloaded at startup via the SEP-2133 / MCP
# Apps mechanism, but whose MCP client doesn't yet declare
# ``capabilities.extensions["io.modelcontextprotocol/ui"]`` during
# initialize. Names are matched against
# ``ClientCapabilities.clientInfo.name`` exactly. The set is intentionally
# tiny — drop entries as the upstream clients ship proper capability
# declaration.
#
# The new ``start_session`` flow registers a static MCP App shell at
# ``ui://trail/view.html`` and tags the tool with
# ``AppConfig(resource_uri=...)`` so SEP-2133 hosts preload the shell
# and push the live session URL via ``ui/notifications/tool-result``.
# For whitelisted clients we additionally return the legacy
# ``EmbeddedResource`` block as a belt-and-suspenders fallback.
_KNOWN_UI_CLIENT_NAMES: frozenset[str] = frozenset(
    {
        "claude-ai",     # consumer Claude Desktop (Chat pane)
        "claude-code",   # Claude Code / Code pane
    }
)


def _client_name(ctx: Context) -> str | None:
    cp = _client_params(ctx)
    info = getattr(cp, "clientInfo", None) if cp is not None else None
    name = getattr(info, "name", None) if info is not None else None
    return name if isinstance(name, str) else None


def _client_is_known_ui_capable(ctx: Context) -> bool:
    return _client_name(ctx) in _KNOWN_UI_CLIENT_NAMES


def _log_client_capabilities(ctx: Context) -> None:
    """Emit the host's clientInfo and advertised capabilities once per
    ``start_session`` call, so the operator can verify (in the wrapper's
    own log under ``<root>/wrapper.log``) which handoff branch was taken
    and why.

    Dumps two views of the capabilities object: the full ``exclude_none``
    view (so ``None`` fields show up explicitly) and the
    ``exclude_none=True`` view (so the operator can see which fields the
    client actually populated vs. which defaulted to None during
    Pydantic parsing of an empty object).
    """
    cp = _client_params(ctx)
    if cp is None:
        logger.info("start_session: no client_params available")
        return
    info = getattr(cp, "clientInfo", None)
    caps = getattr(cp, "capabilities", None)
    logger.info(
        "start_session: clientInfo=%s capabilities=%s populated=%s",
        info.model_dump() if info is not None else None,
        caps.model_dump(exclude_none=False) if caps is not None else None,
        caps.model_dump(exclude_none=True) if caps is not None else None,
    )


def _build_ui_resource(session_id: str, url: str) -> EmbeddedResource:
    """Wrap the local session URL in an MCP-UI iframe resource.

    Legacy handoff for hosts that render inline ``EmbeddedResource`` tool
    results (Anthropic Chat) but do not implement SEP-2133 ``resources/read``.
    """
    return EmbeddedResource(
        type="resource",
        resource=TextResourceContents(
            uri=AnyUrl(f"ui://trail/{session_id}"),
            mimeType=UI_MIME_TYPE,
            text=_UI_WRAPPER_TEMPLATE.format(url=url),
        ),
    )


def build_fastmcp_app(server: TrailMCPServer) -> FastMCP:
    """Build a FastMCP app whose tools delegate to ``server``."""
    app = FastMCP(name="trail")
    csp = _loopback_csp()
    start_session_app = AppConfig(
        resource_uri=UI_SESSION_RESOURCE_URI,
        csp=csp,
    )
    get_active_session_app = AppConfig(visibility=["app"], csp=csp)
    complete_session_app = AppConfig(
        visibility=["app", "model"], csp=csp
    )

    @app.resource(
        UI_SESSION_RESOURCE_URI,
        mime_type=UI_MIME_TYPE,
        app=AppConfig(csp=csp),
    )
    def trail_session_shell() -> str:
        """Preloadable MCP App shell for ``start_session``."""
        return _MCP_APP_SHELL_HTML

    @app.tool(app=start_session_app)
    async def start_session(
        ctx: Context,
        schema: dict,
        data: dict | None = None,
        prompt: str | None = None,
    ) -> dict:
        """Start a labeling session and hand off to the human via elicitation.

        Constructs a session from the JSON Schema, brings up the local
        server, then asks the host to elicit the human (per the MCP
        elicitation protocol). On Accept, auto-completes the session and
        returns the final state + artifact path. On Decline/Cancel, stops
        the server and returns a ``cancelled`` outcome.

        If the host does not support elicitation, falls back to the
        non-blocking return: ``{session_id, url, elicitation}`` — the
        caller is then expected to drive completion manually via
        ``complete_session``.
        """
        _log_client_capabilities(ctx)
        started = server.start_session(schema=schema, data=data, prompt=prompt)
        session_id = started["session_id"]
        url = started["url"]
        elicit_message = started["elicitation"]["params"]["message"]

        sep_2133 = ctx.client_supports_extension(UI_EXTENSION_ID)
        whitelisted = _client_is_known_ui_capable(ctx)

        # (1) MCP-UI iframe: return the session inline as an embedded
        # resource and let the trail UI bridge Done back via
        # ``postMessage``. Fires when either:
        #   (a) the host explicitly declared the SEP-2133
        #       ``io.modelcontextprotocol/ui`` extension at initialize, OR
        #   (b) the host's ``clientInfo.name`` is in
        #       ``_KNOWN_UI_CLIENT_NAMES`` — Anthropic's own clients
        #       (Claude Code, consumer Claude Desktop) are documented as
        #       MCP-apps capable but don't yet declare the capability
        #       in their initialize payload. The whitelist is a stopgap
        #       until they ship SEP-2133 declaration.
        if sep_2133 or whitelisted:
            logger.info(
                "start_session: handoff=ui (sep_2133=%s whitelisted=%s)",
                sep_2133,
                whitelisted,
            )
            gw = server._ensure_ui_gateway()
            ui_base = server._ui_gateway_base_url()
            ui_url = gw.ui_url_for(session_id)
            structured = {
                "session_id": session_id,
                "ui_base": ui_base,
                "url": ui_url,
                "outcome": "ui_rendered",
                "completion_status": "in_progress",
            }
            ui_text = (
                "Annotate in the trail panel above and press Done when "
                "finished."
            )
            # SEP-2133 hosts (Cursor) preload ``resourceUri`` and mount the
            # session from ``structuredContent`` / ``get_active_session`` polling.
            # Inline ``EmbeddedResource`` HTML in ``content`` is redundant and
            # shows up as a wall of text in the chat transcript.
            if sep_2133:
                return ToolResult(
                    content=[TextContent(type="text", text=ui_text)],
                    structured_content=structured,
                )
            # Legacy whitelisted hosts (e.g. claude-ai) render the inline iframe
            # resource block; they do not preload ``resourceUri``.
            return ToolResult(
                content=[_build_ui_resource(session_id, ui_url)],
                structured_content=structured,
            )

        # (2) URL-mode elicitation: host advertised
        # ``capabilities.elicitation.url`` (a ``UrlElicitationCapability``
        # — Claude Code's 2.1.x line declares this). The host renders
        # the session URL inline (typically as a webview / "Open" button)
        # rather than a JSON form. Done in the trail UI closes the
        # elicit with Accept; cancellation closes it with Decline/Cancel.
        elicit = _elicit_caps(ctx)
        if elicit is not None and getattr(elicit, "url", None) is not None:
            logger.info("start_session: handoff=elicit-url")
            outcome = await _drive_url_elicit(
                ctx, server, session_id, url, elicit_message
            )
            if outcome is not None:
                return outcome
            # Falling through means the URL elicit raised an error the
            # host didn't recognize; degrade to form elicit.

        # (3) Form-mode elicitation: classic ``{reply: string}`` prompt.
        logger.info("start_session: handoff=elicit-form")
        try:
            response = await ctx.elicit(
                message=elicit_message,
                response_type=_HumanReply,
            )
        except (
            ToolError,
            McpError,
            NotImplementedError,
            AttributeError,
            RuntimeError,
        ):
            # (4) Bare host: degrade to payload return.
            logger.info("start_session: handoff=payload (elicit unsupported)")
            return started

        return _finalize_elicit(server, session_id, url, response)


    async def _drive_url_elicit(
        ctx: Context,
        server: TrailMCPServer,
        session_id: str,
        url: str,
        elicit_message: str,
    ) -> dict | None:
        """Run a URL-mode elicit. Returns the wrapper's result dict on
        success, or ``None`` if the host failed the request in a way
        that should trigger the form-elicit fallback."""
        rc = getattr(ctx, "request_context", None)
        session = getattr(rc, "session", None) if rc is not None else None
        related_request_id = getattr(ctx, "request_id", None)
        try:
            result = await session.elicit_url(
                message=elicit_message,
                url=url,
                elicitation_id=session_id,
                related_request_id=related_request_id,
            )
        except (
            ToolError,
            McpError,
            NotImplementedError,
            AttributeError,
            RuntimeError,
        ) as e:
            logger.info("start_session: url-elicit failed (%s); falling back to form", e)
            return None
        return _finalize_elicit(server, session_id, url, result)


    def _finalize_elicit(
        server: TrailMCPServer,
        session_id: str,
        url: str,
        response: Any,
    ) -> dict:
        """Common Accept / Decline / Cancel handling for either elicit mode."""
        action = getattr(response, "action", None)
        if action == "accept":
            completion = server.complete_session(session_id)
            return {
                "session_id": session_id,
                "url": url,
                "outcome": "completed" if completion.get(
                    "completion_status"
                ) == "completed" else "in_progress",
                **completion,
            }

        # Decline or cancel: stop the HTTP server but leave the working
        # directory on disk so the agent can still inspect or resume.
        entry = server._entries.get(session_id)
        if entry is not None:
            try:
                entry.session.stop()
            except Exception:
                logger.exception(
                    "error stopping session %s after elicit %s",
                    session_id,
                    action,
                )
        return {
            "session_id": session_id,
            "url": url,
            "outcome": "cancelled" if action == "decline" else "dismissed",
            "completion_status": "in_progress",
        }

    @app.tool(app=get_active_session_app)
    def get_active_session() -> dict[str, str]:
        """Return the URL of the most recent ``start_session`` for the MCP App shell."""
        return server.get_active_session()

    @app.tool
    def read_state(session_id: str) -> dict:
        """Return the session's current state, completion status, and
        schema hash."""
        return server.read_state(session_id)

    @app.tool
    def diff_state(session_id: str, since: str | None = None) -> dict:
        """Return changes since ``since`` and a fresh opaque cursor.
        ``since=None`` returns the seed + every change so far."""
        return server.diff_state(session_id, since=since)

    @app.tool(app=complete_session_app)
    def complete_session(session_id: str) -> dict:
        """Return ``{completion_status: 'completed', state, artifact_path}``
        when the human has pressed Done, otherwise
        ``{completion_status: 'in_progress'}``."""
        return server.complete_session(session_id)

    @app.tool
    def append_trace(session_id: str, event: dict) -> dict:
        """Append a structured event to the session's agent_trace.jsonl."""
        return server.append_trace(session_id, event)

    return app


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for the wrapper.

    Flags are deliberately few (per [[mcp-server-wrapper]] req 15): a
    working-directory root override, transport choice, and log level.
    """
    import argparse

    parser = argparse.ArgumentParser(
        prog="trail-mcp",
        description="Expose trail sessions as MCP tools.",
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=None,
        help=(
            "Directory where the wrapper stores per-session working "
            "directories. Default: ~/.cache/trail/mcp"
        ),
    )
    parser.add_argument(
        "--transport",
        choices=("stdio", "http"),
        default="stdio",
        help="MCP transport to expose. Default: stdio.",
    )
    parser.add_argument(
        "--host",
        default="127.0.0.1",
        help="HTTP transport bind host (ignored for stdio).",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=8765,
        help="HTTP transport bind port (ignored for stdio).",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=("DEBUG", "INFO", "WARNING", "ERROR"),
    )
    args = parser.parse_args(argv)

    # Stderr is captured by some hosts (consumer Claude Desktop) but not
    # all (Claude Code's MCP launcher does not surface per-server stderr
    # to a discoverable file). Always also write to a known path under
    # the working-dir root so the operator can post-hoc inspect what the
    # host reported during initialization.
    root = args.root if args.root is not None else _DEFAULT_ROOT
    root.mkdir(parents=True, exist_ok=True)
    log_path = root / "wrapper.log"
    file_handler = logging.FileHandler(log_path)
    file_handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logging.basicConfig(level=args.log_level, handlers=[file_handler])

    server = TrailMCPServer(root=root)
    app = build_fastmcp_app(server)

    try:
        if args.transport == "stdio":
            app.run(transport="stdio")
        else:
            app.run(transport="http", host=args.host, port=args.port)
    finally:
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
