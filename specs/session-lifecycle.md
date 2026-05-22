# Session Lifecycle

## Summary
The session is the central runtime abstraction. A caller constructs one from a schema and optional seed data, starts it to obtain a local URL, observes its state from outside while the human edits in the browser, and waits on a completion signal. Once complete, the session is frozen but remains readable. Sessions are crash-safe within a working directory: constructing against an existing working directory resumes whatever was left there. The lifecycle is the same regardless of caller — Python script, notebook, agent, MCP host — and is the surface every other feature attaches to.

## User-facing behavior

A caller in Python writes a schema, optionally writes some seed data, and constructs a session. They start it; the call returns a local URL. A human visits the URL and sees the rendered form. They edit; the session captures their state and persists each change. When the human is done, they press a single, schema-independent "Done" control rendered by the session shell. If everything is valid, the session transitions to completed and the URL becomes a read-only view of the final state. Any caller awaiting the session's completion signal is now released and can fetch the artifact.

A caller observing the session from outside can read its full current state at any time, or ask for changes since a previous observation. The change-since query uses an opaque cursor: each call returns the changes plus a new cursor; pass that cursor back into the next call to get only what is new.

If the caller's process or the server crashes mid-session, restarting the same construction call against the same working directory picks up exactly where it left off — every acknowledged edit was already persisted.

## Behavioral requirements

1. **A session is constructed with a schema and optional seed data.** Construction does not start the server, does not allocate a port, and does not produce a URL. It validates the schema, prepares the working directory, and assigns the stable session identifier described in [[core]] requirement 7 (or recovers it from an existing working directory).

2. **Construction against an existing working directory silently resumes.** If the working directory contains a previously persisted session, construction loads its state and continues from there. The supplied schema and seed data are checked against the persisted ones; a mismatch (different schema hash, different seed data) is a construction error. Resume produces the same session identifier the original session had.

3. **A session is started by a separate, explicit call.** Starting allocates a local port, binds the server, renders the schema, and returns a URL. Until started, no UI is reachable. (See [[local-server-runtime]] for binding and port behavior.)

4. **`read()` returns the current state.** It returns the full structured value the schema describes, conforming to that schema's shape, reflecting every acknowledged edit at the moment of the call. It is callable at any time after construction, including before start (returning the seed data) and after completion (returning the final state).

5. **`diff(since=...)` returns changes since a cursor.** The caller passes an opaque cursor previously returned by a `diff` call (or `None` for the initial call). The result includes the set of changes that have happened since that cursor, plus a new cursor for the next call. The encoding of the cursor is internal to the SDK and not part of the public contract; callers must treat it as opaque.

6. **`complete()` is awaitable and resolves when the human signals done.** The call returns an awaitable / future that resolves once the human presses the Done control and the resulting state passes validation. It resolves at most once. If the session is already completed when `complete()` is called, the awaitable is already resolved.

7. **The shell renders a single 'Done' completion control.** Independent of which components are in use, the session shell renders a fixed completion affordance. Activating it runs schema validation; if any required field is missing or invalid, the user sees the list of offenders and the session does not transition. If validation passes, the session transitions to completed.

8. **Completion is one-way in v1.** A completed session cannot be reopened for further edits. State is frozen at the moment of completion. (See "Out of scope.")

9. **A completed session remains readable.** `read()` and `artifact()` continue to function after completion. The served URL, if still running, displays the final state in a read-only mode. There is no separate "view" call distinct from "edit" — the same URL transitions visually from editable to read-only.

10. **Every state transition is durably persisted before being acknowledged.** A write from the UI is not acknowledged until it has been committed to the working directory. A subsequent `read()` or `diff()` will reflect it. Crash before acknowledgement = the write was never made and the human will see it as not having happened. Crash after acknowledgement = the write survives.

11. **The agent never writes to session state via the lifecycle surface.** There is no `write()`, `set()`, `update()`, or analogous method exposed to callers. The only way state enters a session is at construction (seed data) or via the human in the UI. (See [[core]] requirement 4.)

12. **`artifact()` returns the serialized artifact.** It can be called at any time after construction and reflects current state. Its precise shape is owned by [[artifact-format]].

13. **Hub publication is a separate call.** `push_to_hub()` and `LabelingSession.from_hub()` are part of the lifecycle surface but their behavior is owned by [[hub-integration]]. Calling `push_to_hub()` on an in-progress session is permitted and uploads the current artifact; the session continues running afterward.

14. **The lifecycle surface is identical across callers.** A Python script, a notebook cell, an agent (via [[agent-loop-integration]]), and an MCP host (via [[mcp-server-wrapper]]) all use the same construction, start, read, diff, complete, and artifact calls. Caller-specific affordances are layered on top, not different code paths through the lifecycle.

## External interface

The lifecycle exposes the following observable operations to callers. The exact Python signatures are an implementation concern; the operations and their behavior are the contract:

- **construct(schema, data=..., working_dir=...) → session** — produces a session bound to a working directory. Resumes if the directory exists.
- **session.start() → url** — starts the local server and returns the URL.
- **session.read() → state** — returns a snapshot of current state.
- **session.diff(since=cursor) → (changes, next_cursor)** — returns changes since the cursor and a new cursor.
- **session.complete() → awaitable** — resolves once the human signals done with valid state.
- **session.artifact() → artifact** — returns the serialized artifact (shape per [[artifact-format]]).
- **session.run() → artifact** — convenience helper that wraps start + block-until-completion (or Ctrl-C) + clean shutdown, returning the final artifact. Owned by [[standalone-usage]]; primarily for non-agent callers but available to any caller.
- **session.append_trace(event) → None** — appends a structured event to the session's `agent_trace.jsonl` (per [[artifact-format]] requirement 3). Owned by [[agent-loop-integration]]. Trace events are not session state; this method is consistent with [[core]] requirement 4 (the agent does not write to session state — trace is a separate channel).
- **session.push_to_hub(repo_id, ...) → ...** — owned by [[hub-integration]].
- **classmethod from_hub(repo_id, ...) → session** — owned by [[hub-integration]].

## Edge cases & error behavior

- Calling `start()` on an already-started session returns the existing URL without allocating a new port.
- Calling `start()` on a completed session is permitted and returns a URL serving the final state read-only.
- Calling `read()` before `start()` returns the current state (seed data, or persisted state if resumed). Calling `diff(since=None)` before `start()` returns the same state as the initial change set.
- If two different cursors are interleaved by the same caller, each behaves independently — the SDK does not require monotonic cursor use per session.
- A cursor from a different session, or a malformed cursor, is rejected with a clear error.
- Resuming a working directory whose persisted schema hash does not match the supplied schema is a construction error; the session is not started and the working directory is not modified.
- Resuming a working directory whose persisted seed data differs from the supplied seed data is a construction error.
- The human pressing Done while there are invalid fields surfaces the validation summary and leaves the session in its pre-completion state; no completion event is emitted.
- A second concurrent caller awaiting `complete()` on the same session resolves at the same time as the first when completion happens.
- If the underlying process is killed without a clean shutdown, the server stops; `complete()` futures held by other processes do not resolve. A subsequent restart against the same working directory re-establishes the session and the human can complete it; new `complete()` calls from the restarted process will resolve normally.
- Calling any write-shaped method (none exist publicly) is impossible by surface; the spec does not need to define behavior here other than to state that such a method is not part of the contract.

## Acceptance criteria

- [ ] Constructing a session does not start a server and does not produce a URL.
- [ ] Starting a session returns a usable local URL; the URL serves the schema-rendered UI.
- [ ] `read()` returns a snapshot whose shape matches the schema.
- [ ] `diff(since=None)` returns the initial state and a cursor; passing that cursor back into a subsequent call returns only changes since.
- [ ] Constructing a fresh session against a working directory whose contents were written by an earlier in-progress session resumes that session with the same identifier.
- [ ] Resuming with a different schema or different seed data raises a construction error and leaves the working directory unchanged.
- [ ] The human pressing the shell's Done control while any required field is missing surfaces a validation summary and does not transition the session.
- [ ] On successful completion, every awaiter of `complete()` resolves.
- [ ] After completion, `read()` and `artifact()` continue to return the final state; the served URL renders read-only.
- [ ] Killing the server mid-edit and reconstructing against the same working directory yields a session whose `read()` returns every edit that had been acknowledged before the crash and none that had not.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md)
- Depended on by: [component-library-core](./component-library-core.md), [artifact-format](./artifact-format.md), [hub-integration](./hub-integration.md), [local-server-runtime](./local-server-runtime.md), [standalone-usage](./standalone-usage.md), [agent-loop-integration](./agent-loop-integration.md), [mcp-server-wrapper](./mcp-server-wrapper.md)

## Open questions

- Is "construct" and "start" really two calls in the public API, or is `serve()` a single combined call as the README suggests? The behavioral split is what matters here; the API surface is open.
- Where does the working directory default to when not specified — current directory, a session-id-derived subdirectory, a user-cache location?
- What's the precise shape of a `diff()` change set — list of patches at field paths, list of events, full re-emission of changed sub-trees?
- Is there a `close()` / context-manager protocol for explicit teardown, or does the SDK rely on process exit?
- Is `complete()` strictly awaitable, or also accessible as a blocking call for synchronous callers?

## Out of scope

- Reopening a completed session for further edits.
- Multiple concurrent humans editing one session (covered by [[core]] requirement 3).
- Session forking / cloning into a new identifier.
- Server-side coordination across sessions.
- Migration of a working directory whose schema hash has changed.
- Pause-resume distinct from crash-recover (a session is always resumable as long as its working directory is intact; there is no separate "paused" state).
