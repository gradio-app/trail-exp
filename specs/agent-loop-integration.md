# Agent Loop Integration

## Summary
The agent-facing helpers that make the canonical handoff loop ergonomic without locking the SDK to any particular agent framework. An agent in any terminal coding tool, chat-panel host, or scripted environment uses the same primitives: construct a session with a schema and seed data, start it to obtain a URL, hand the URL off to the human via an MCP elicitation request, observe state via `read()` / `diff()`, optionally append trace events as it observes, and continue once completion is signaled. The SDK ships the elicitation request builder and the trace-append API as named affordances; everything else is the standard lifecycle surface. Per the README's design principle, agent integration is *recipes in docs, not framework lock-in* — the SDK does not provide a higher-level "run the agent loop" wrapper that would impose a particular agent framework's shape.

## User-facing behavior

The user here is the agent (or the agent's developer). An agent that needs human input does the following, in any framework:

```python
session = LabelingSession(schema=MySchema, data=seed)
url = session.start()
elicit = make_elicitation_request(session, prompt="Please grade these examples and reply 'done' when finished.")
agent.send_elicitation(elicit)             # framework-specific
session.append_trace({"event": "handed off", "url": url})
reply = agent.await_elicitation_reply()    # framework-specific
state = session.read()
# continue with state
```

The agent doesn't have to learn an agent framework specific to this SDK. The pieces the SDK supplies — `make_elicitation_request`, `session.start()`, `session.read()` / `session.diff()`, `session.append_trace()`, `session.complete()` — fit alongside whatever transport the agent already uses for MCP elicitation.

In a chat-panel host (Claude, ChatGPT) the elicitation surfaces as inline link rendering and a structured reply field. In a terminal coding agent (Claude Code, Codex, Aider) the elicitation surfaces as a prompt the human responds to. Both work because the SDK only constructs the request and lets the host's elicitation machinery handle delivery and reply.

## Behavioral requirements

1. **The agent constructs and starts the session itself.** Per [[core]] requirement 4, the agent supplies the schema and seed data at construction; after starting, the agent does not write to session state. The lifecycle calls (`construct`, `start`) are the same calls any caller uses.

2. **Link emission is just `start()`.** The URL the agent hands off is the same URL the local server returns from `start()` (per [[local-server-runtime]]). The SDK does not introduce a separate "agent URL" concept.

3. **State reading uses `read()` and `diff(since=cursor)`.** The agent observes session state via the standard lifecycle surface; the cursor is opaque (per [[session-lifecycle]] requirement 5). For polling agents, `diff` is the efficient path; for one-shot reads (e.g., after the elicitation reply arrives), `read()` is sufficient. The SDK does not push state to the agent in v1; the agent pulls.

4. **`make_elicitation_request(session, prompt=..., **kwargs)` produces an elicitation request payload.** The helper returns a structured value the agent can pass to its MCP host's elicitation transport. The payload includes the session URL, a prompt (the question the human is asked, defaulting to a sensible "complete the task at the link" message), and any kwargs the host expects (e.g., expected reply shape). v1 produces the payload only; sending it is the agent's responsibility.

5. **Elicitation reply handling is the agent's.** The SDK does not parse the elicitation reply or change session state in response to it. The agent receives "done" (or whatever its host returns), inspects it, and chooses to call `read()` / `diff()` on the session. The session's own `complete()` resolves independently when the human presses the UI's Done control; the two signals can arrive in either order.

6. **`session.complete()` is the source-of-truth completion signal.** An agent that wants to wait for actual session completion (rather than rely on the elicitation reply) can `await session.complete()`. This resolves only when the human signals completion through the UI per [[session-lifecycle]] requirement 6. The elicitation reply is a host-level convenience; the session's completion is the canonical event.

7. **`session.append_trace(event)` writes to `agent_trace.jsonl`.** The agent passes structured events; the SDK appends each event verbatim as a line to `agent_trace.jsonl` in the artifact (per [[artifact-format]] requirement 3). The SDK does not interpret event content; the agent decides what counts as a trace event. This call is permitted at any time after construction (including after completion) and does not modify session state.

8. **Trace is not session state.** Calling `append_trace` does not appear in `events.jsonl`, does not affect `state.json`, and does not flow through `read()` or `diff()`. Trace is a parallel channel for the agent's own provenance.

9. **The SDK ships no higher-level agent-loop wrapper.** v1 does not expose `start_agent_handoff(...)`, `run_with_elicitation(...)`, or any equivalent that wraps the canonical flow into one call. The canonical flow is a documented recipe; the building blocks (lifecycle + elicitation builder + trace) are the SDK's contribution. Resisting the wrapper preserves framework-agnosticism.

10. **Agents construct schemas as Python classes.** v1 requires schemas to be Python classes the agent has access to (defined directly or constructed at runtime via the SDK's typed-class form). Constructing a session from a JSON Schema dict directly is consistent with [[schema-definition]] requirement 9 (export only, no import) — agents that emit JSON Schema drive sessions through the [[mcp-server-wrapper]] which handles the translation.

11. **`start_session`-named MCP tool conventions are owned by the wrapper.** The tool names, argument shapes, and response shapes used by an MCP-driven agent (`start_session`, `read_state`, `complete_session`) are owned by [[mcp-server-wrapper]]. This spec defines the agent loop in terms of the Python lifecycle; the wrapper exposes equivalent operations as MCP tools.

12. **The agent's view of the session is identical to any other observer's.** What the agent sees via `read()` is what the standalone caller, the inspector reading `state.json` in a working directory, and the next-process loader from `from_hub` all see. There is no agent-specific projection of state.

## External interface

The new agent-facing surface this spec adds to the lifecycle:

- **`make_elicitation_request(session, prompt=None, **host_kwargs) → elicitation_request`** — produces the structured elicitation payload. The exact payload shape conforms to MCP elicitation conventions; the spec commits to producing a payload that any MCP-compliant host can deliver.
- **`session.append_trace(event) → None`** — appends a structured event to `agent_trace.jsonl`.

Plus the entire existing lifecycle surface (per [[session-lifecycle]]) is part of the agent's vocabulary.

## Edge cases & error behavior

- An agent that calls `read()` before the human has done anything sees the seed data — there is no "session not ready" state. (Per [[session-lifecycle]] Edge cases.)
- An agent that receives the elicitation reply but the session is not yet completed (the human said "done" without pressing Done in the UI) gets whatever state the human had filled in at the moment of `read()`. The state may be incomplete. The agent decides whether that's acceptable; the SDK does not warn.
- An agent that calls `complete()` and then receives an elicitation reply: both signals fire; idempotent — `complete()` resolves at most once.
- An agent calling `append_trace` after the session is completed appends successfully; trace is open for write throughout the session's lifetime, including post-completion until session/process teardown.
- An agent supplying a malformed trace event (e.g., not JSON-serializable) errors at the `append_trace` call; the trace file is not partially written.
- An agent driving a session in another process (e.g., the SDK is in process A; the agent process is process B) uses the lifecycle's resume capability per [[session-lifecycle]] requirement 2 to attach to a working directory; the elicitation helper still works from the resumed session.
- The elicitation request payload is opaque to the SDK; if the agent's host rejects it, that's a host-level error the SDK does not pre-validate.
- Calling `make_elicitation_request` on a session that has not been started errors — the payload needs the URL, which only exists post-start.

## Acceptance criteria

- [ ] An agent in any framework can: construct a session, call `start()`, call `make_elicitation_request(session)`, send the result through its host's elicitation transport, await a reply, call `read()`, and continue — all using the SDK's public surface only.
- [ ] `make_elicitation_request` produces a payload with the URL, a prompt, and any host-required fields, and is sendable by a standard MCP host.
- [ ] `session.append_trace({"k": "v"})` appends a single line to `agent_trace.jsonl`; subsequent calls append additional lines.
- [ ] No call from the agent (other than construction) writes to `events.jsonl` or modifies `state.json`.
- [ ] `await session.complete()` resolves precisely when the human presses Done in the UI (and never on the elicitation reply alone).
- [ ] No SDK code path provides a `start_agent_handoff` or equivalent one-call agent-loop wrapper.
- [ ] An agent driving a session through the SDK's lifecycle and an agent driving an equivalent session through the [[mcp-server-wrapper]] can be swapped with no change to the human's experience.
- [ ] An agent calling `append_trace` after completion succeeds; the trace event appears in `agent_trace.jsonl`.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md), [session-lifecycle](./session-lifecycle.md), [local-server-runtime](./local-server-runtime.md), [artifact-format](./artifact-format.md)
- Related: [mcp-server-wrapper](./mcp-server-wrapper.md) exposes the agent loop as MCP tools for hosts that prefer that surface; [hub-integration](./hub-integration.md) is the publish step the agent may take after `complete()`.

## Open questions

- Exact MCP elicitation payload shape — what's the canonical structure? Likely follows the MCP spec's elicitation message format; the SDK helper conforms to whatever the spec says at v1 release.
- Should the helper support multi-turn elicitation (host asks, human responds with structured reply, host asks follow-up)? v1 single-turn; multi-turn deferred.
- For agents in chat-panel hosts, the SDK currently produces an elicitation request; should it also produce an "MCP App" emission for hosts that support inline rendering? The README §4 ("MCP Apps as a deployment target") frames this as an enhancement, not a default. Out of scope unless specifically requested.
- Is there a "stream observation" affordance — the SDK pushes state changes to the agent via WebSocket — or do agents always pull? v1 is pull-only via `read()`/`diff()`; revisit for high-frequency agent observation.
- Should the SDK ship example trace event vocabularies so agents have a consistent format? Currently no — trace is the agent's choice — but a recipe could suggest one.
- When the agent calls `from_hub` and resumes a session, can it still send a fresh elicitation? Yes, conceptually; needs the resumed session to be started first per Edge cases.

## Out of scope

- A higher-level `run_agent_handoff` wrapper.
- Pushing state to the agent in v1 (no WebSocket / SSE / callback for the agent).
- Multi-turn elicitation.
- MCP Apps emission as a default (covered by the README as enhancement-not-default).
- Schema-from-JSON-Schema construction in the Python API (use [[mcp-server-wrapper]] for runtime schema input).
- Auto-completion-of-elicitation when session reaches completion (the elicitation reply remains the host's concern).
- Agent-side authentication or permission checks (the SDK invents no auth; the agent's framework handles its own credentials).
- Inline session rendering in the agent's chat panel (out of scope for this spec; possible enhancement via MCP Apps).
