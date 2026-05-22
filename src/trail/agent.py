"""Agent-loop helpers.

Per [[agent-loop-integration]] the SDK contributes two named affordances to
the canonical agent loop: ``make_elicitation_request`` for the human handoff
and ``session.append_trace`` for the parallel provenance channel. The latter
lives on the session; the former is a stand-alone helper that produces a
host-deliverable payload from a started session.
"""

from __future__ import annotations

from typing import Any

from .session.errors import SessionError
from .session.lifecycle import LabelingSession


class SessionNotStarted(SessionError):
    """A helper that needs a session URL was called before ``start()``."""


DEFAULT_ELICITATION_PROMPT = (
    "Please complete the labeling task at the URL below and reply 'done' "
    "after you've pressed Done in the browser."
)


def make_elicitation_request(
    session: LabelingSession,
    prompt: str | None = None,
    **host_kwargs: Any,
) -> dict[str, Any]:
    """Build an MCP elicitation request the agent can hand to its host.

    The payload follows the MCP ``elicitation/create`` shape: a ``message``
    string the host shows the human and a ``requestedSchema`` describing the
    reply. The session URL is embedded in the message so that any
    MCP-compliant host can deliver it without a custom field. ``host_kwargs``
    are merged into ``params`` so callers can supply or override
    host-specific fields (including ``message`` and ``requestedSchema``).

    The session must be started — the URL only exists after ``start()`` has
    allocated a port (per [[agent-loop-integration]] Edge cases).
    """
    url = _session_url(session)

    message = host_kwargs.pop("message", None)
    if message is None:
        prompt_text = (
            prompt if prompt is not None else DEFAULT_ELICITATION_PROMPT
        )
        message = f"{prompt_text}\n\n{url}"

    requested_schema = host_kwargs.pop("requestedSchema", None)
    if requested_schema is None:
        requested_schema = {
            "type": "object",
            "properties": {
                "reply": {
                    "type": "string",
                    "description": (
                        "Reply 'done' once you've completed the labeling "
                        "task at the URL above."
                    ),
                }
            },
            "required": ["reply"],
        }

    params: dict[str, Any] = {
        "message": message,
        "requestedSchema": requested_schema,
    }
    params.update(host_kwargs)
    return {"method": "elicitation/create", "params": params}


def _session_url(session: LabelingSession) -> str:
    handle = getattr(session, "_server", None)
    if handle is None:
        raise SessionNotStarted(
            "session must be started (call session.start()) before "
            "make_elicitation_request"
        )
    return handle.url
