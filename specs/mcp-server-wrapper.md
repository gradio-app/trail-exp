# MCP Server Wrapper

## Summary
An optional standalone server that exposes the SDK's session loop as MCP tools, so any MCP-capable agent can drive sessions without bespoke Python integration. The wrapper accepts JSON Schema dicts as input (since MCP agents emit JSON, not Python classes) and constructs sessions from them; it exposes `start_session`, `read_state`, `diff_state`, `complete_session`, and `append_trace` as tools; and it can host multiple concurrent sessions, each addressed by the `session_id` returned from `start_session`. Built on FastMCP. Ships as a console script. The SDK itself works without the wrapper — it's the MCP-flavored deployment of the agent loop, not a precondition for it.

## User-facing behavior

A user (typically a developer setting up an MCP-capable agent) installs the SDK and runs the wrapper from the command line: `<wrapper-cli>` (exact name TBD). The wrapper starts an MCP server. The user wires the server into their MCP host (Claude Code, Codex, Aider, claude.ai, ChatGPT, any MCP-compliant tool) following that host's standard "add MCP server" flow.

The agent in the host sees five new tools. To hand off work to a human, the agent calls `start_session` with a JSON Schema describing what the human should do and seed data; gets back a URL and a session_id; sends an MCP elicitation request asking the human to visit the URL and reply when done; on the elicitation reply, calls `read_state` (or `complete_session`) to get the artifact; continues. Optionally the agent calls `diff_state` to poll for state changes mid-session, and `append_trace` to record its own provenance events into the artifact.

The same session works the same as it would for any other caller — there is no MCP-specific behavior in the session itself. The wrapper is a thin translation layer between MCP tool calls and the SDK's Python lifecycle.

## Behavioral requirements

1. **The wrapper is an optional standalone server.** v1 ships it as a console script (entry point name TBD). Running the script starts an MCP server using FastMCP's defaults (transport choice — stdio or http — per FastMCP / MCP host conventions). The SDK does not require the wrapper for any other functionality.

2. **The wrapper hosts multiple concurrent sessions.** A single wrapper instance can have many sessions in flight at once. Each is addressed by the opaque `session_id` returned from `start_session`. `session_id` is the same stable identifier the rest of the SDK uses (per [[core]] requirement 7).

3. **`start_session` accepts JSON Schema as input.** The tool's arguments include `schema` (a JSON Schema dict) and `data` (a seed value conforming to that schema). The wrapper constructs a Python schema class from the JSON Schema internally and constructs a session from it. JSON Schema constructs that do not map to v1 components are errors.

4. **The wrapper is the only path that converts JSON Schema to a session.** [[schema-definition]] requirement 9 keeps "JSON Schema export is one-way" for the public Python API. The wrapper is the documented exception: agents emitting JSON Schema drive sessions through this path.

5. **The wrapper picks the working directory.** `start_session` does not require the agent to choose a working directory. The wrapper allocates one (e.g., in a wrapper-managed cache location), tied to the session_id. The agent never sees the path. Hub publish from the wrapper still works because the artifact directory is on disk.

6. **Tool surface in v1.** Five tools, exposed by FastMCP convention:
   - `start_session(schema: dict, data: dict, prompt: Optional[str] = None) → {url: str, session_id: str, elicitation: dict}`
   - `read_state(session_id: str) → {state: dict, completion_status: str, schema_hash: str}`
   - `diff_state(session_id: str, since: Optional[str] = None) → {changes: list, next_cursor: str}`
   - `complete_session(session_id: str) → {state: dict, artifact_path: str, completion_status: str}` — succeeds if the session is completed and returns the final artifact summary; errors with a clear "not yet completed" status if not.
   - `append_trace(session_id: str, event: dict) → {ok: true}` — appends a structured event to `agent_trace.jsonl` per [[artifact-format]] requirement 3.

7. **`start_session` produces an elicitation request alongside the URL.** The response includes a structured `elicitation` payload (per [[agent-loop-integration]] `make_elicitation_request`) the agent can send to its host. The agent is not required to use this — it can construct its own elicitation — but it's there for the canonical flow.

8. **The diff cursor round-trips as an opaque string.** `diff_state` returns a `next_cursor` string the agent passes back into the next `diff_state` call. The encoding is internal (per [[session-lifecycle]] requirement 5); through MCP it travels as a JSON string. `since=None` returns the initial state and a fresh cursor.

9. **`complete_session` is non-blocking.** It checks the session's completion status and returns the artifact if completed; otherwise errors with a recognizable "not yet" status (or returns a structured `completion_status: "in_progress"` value, depending on host conventions). The agent retries (typically after the elicitation reply) rather than long-polling.

10. **The wrapper exposes the same caller contract as the Python API.** The agent driving the session through MCP tools sees the same human UX, the same session lifecycle, the same artifact, and the same identity round-tripping as the agent driving the session through Python. Per [[agent-loop-integration]] requirement 12.

11. **Agent-read-only-after-start applies.** No tool in v1 writes to session state. `start_session` provides schema and seed data once; subsequent tools read or trace, never write. This holds [[core]] requirement 4 across the MCP surface.

12. **Authentication is the host's, not the wrapper's.** The wrapper does not add an auth surface. MCP transport security (stdio, http with the host's auth) is the boundary. The wrapper does not check who is calling. Hub credentials, when needed (the wrapper does not expose `push_to_hub` in v1 — see Open questions), are picked up from standard credential lookup.

13. **The wrapper does not expose Hub publish in v1.** `push_to_hub` and `from_hub` are not exposed as tools in v1. Agents that want to publish call the Python API in their own code, or the wrapper grows these tools post-v1 if real users need them. Keeps the v1 surface tight.

14. **Sessions persist across wrapper restarts.** The wrapper-managed working directories survive the wrapper process exiting; restarting the wrapper, then calling any tool with an existing `session_id`, resumes the session per [[session-lifecycle]] requirement 2. The wrapper's in-memory registry is repopulated on demand by looking up the session_id in its working-directory store.

15. **The wrapper's CLI entry point is small.** It accepts standard MCP server arguments (port for http transport, log level, maybe a working-directory root override). It does not invent its own configuration system. Per [[standalone-usage]]'s philosophy, the wrapper is a thin server, not a framework.

## External interface

Five MCP tools (named and shaped above) and one console script entry point. The tool argument and response shapes are the public contract of the wrapper. The CLI flags are part of the operational contract; specifics are implementation-tuneable but the shape (a small set of standard server flags) is committed.

## Edge cases & error behavior

- A `start_session` with a JSON Schema that includes constructs the wrapper cannot translate (e.g., `oneOf`, `allOf`, `$ref`, recursive references) errors with a clear message naming the unsupported construct. The session is not created.
- A `start_session` with seed `data` that does not validate against the supplied JSON Schema errors before constructing a session.
- A `read_state` against an unknown `session_id` errors with a clear "session not found" message.
- A `read_state` against a session_id whose working directory has been removed externally errors with a clear "session unavailable" message.
- A `diff_state` with a malformed or wrong-session cursor errors clearly (per [[session-lifecycle]] Edge cases).
- A `complete_session` against an in-progress session returns the in-progress status; the agent retries.
- An `append_trace` after the session is completed succeeds (per [[agent-loop-integration]] Edge cases).
- A wrapper restart between a `start_session` and a subsequent `read_state` works: the session is resumed from its working directory; the agent's session_id remains valid.
- A wrapper running with no sessions in flight uses negligible resources.
- A wrapper where two agents in different MCP hosts call `start_session` concurrently produces two distinct sessions with distinct ids, ports, and working directories. Per [[local-server-runtime]] requirement 5.
- A `start_session` with a JSON Schema that's missing required fields (no `type`, etc.) errors as a malformed schema.
- A wrapper started with a working-directory root that is not writable errors at startup.
- An MCP host calling tools out of order (e.g., `read_state` before `start_session`) errors with "session not found"; the wrapper does not maintain state about implied sequencing.

## Acceptance criteria

- [ ] Running the wrapper's console script starts an MCP server discoverable by a standard MCP host.
- [ ] An MCP-compliant agent calling `start_session(schema=..., data=...)` with a v1-supported JSON Schema receives a `{url, session_id, elicitation}` response and sees a working session at the URL.
- [ ] `read_state(session_id)` returns the current state of the session, conforming to the supplied schema.
- [ ] `diff_state(session_id, since=cursor)` returns changes since the cursor and a new cursor; passing `since=None` returns the initial state.
- [ ] `complete_session(session_id)` returns the final artifact summary when the human has completed the session via the UI; errors with "not yet completed" otherwise.
- [ ] `append_trace(session_id, event={...})` appends a line to `agent_trace.jsonl` and returns ok.
- [ ] One wrapper instance can host two concurrent sessions; each is addressable by its `session_id`.
- [ ] A wrapper restart between `start_session` and `read_state` does not break the session_id; the second call still works.
- [ ] No tool in v1 modifies session state — only `start_session` writes (the seed at construction).
- [ ] An unsupported JSON Schema construct in `start_session` produces a clear error and does not create a session.
- [ ] No tool in v1 publishes to the Hub.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md), [session-lifecycle](./session-lifecycle.md), [artifact-format](./artifact-format.md), [agent-loop-integration](./agent-loop-integration.md), [local-server-runtime](./local-server-runtime.md)

## Open questions

- The wrapper's console script entry point name. (Open question for the project, tied to the project's overall name per README §9.)
- The exact MCP elicitation payload shape (cross-listed with [[agent-loop-integration]]).
- JSON Schema → Python schema conversion: which JSON Schema constructs are supported in v1 beyond the basics? `oneOf`, `allOf`, `$ref`, `additionalProperties`, conditional schemas — likely unsupported initially. Needs enumeration.
- Whether to expose `push_to_hub_session` and `from_hub_session` as tools. Currently no in v1; revisit if real users need it.
- Whether to expose `close_session` to allow the agent to release a completed session's resources before the wrapper restarts. Currently relies on wrapper restart for cleanup; might add explicit close.
- Authentication model for non-stdio transports (http, websocket). Wrapper currently delegates to FastMCP defaults; may need clarification for production deployments.
- Working-directory root: configurable via CLI flag, fixed location, or per-OS standard cache directory? Defaults TBD.
- Discovery of pre-registered Python schemas as an alternative to JSON-Schema-on-call (the rejected option from the question above) — could come back if a "library of well-known sessions" pattern emerges.
- Whether to expose schema validation as its own tool (`validate_schema(schema)`) for agents that want to sanity-check before calling `start_session`. Useful but expands surface.

## Out of scope

- A non-FastMCP wrapper implementation in v1.
- Hub publish/load tools in v1.
- Multi-tenant / multi-user authentication beyond what the MCP host provides.
- Session-state-mutation tools (no `set_field`, `add_item`, etc. — agent stays read-only after start).
- A long-poll `wait_for_completion` tool (use elicitation for the wait).
- Agent-side rendering tools (the human renders in the browser; the agent observes via state).
- Bidirectional schema migration (load an older artifact through MCP and migrate it).
- Server-side agent orchestration (the agent is the caller, not the callee — per the README's "out of scope" list).
- A built-in MCP App emission for chat-panel hosts (per [[agent-loop-integration]] Out of scope).
