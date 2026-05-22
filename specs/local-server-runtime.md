# Local Server Runtime

## Summary
The runtime that hosts a session's UI. By default the server binds to `127.0.0.1` on a random port, opens the user's default browser, and serves the rendered schema with no outbound network connection. An opt-in flag exposes the same session through a Gradio-style share-link tunnel for ad-hoc external review. Spaces deployment for shared/persistent sessions is a recipe (Dockerfile + HF Spaces config), not a built-in command. Multiple sessions can run concurrently in one Python process, each on its own port.

## User-facing behavior

A user calls `session.start()` (or the README's combined `serve()`). A URL appears — `http://127.0.0.1:<port>/...` — and the user's default browser opens to it. The session is reachable from the user's own machine and nowhere else. No telemetry leaves the machine; no analytics ping; no callback URL.

If the user passes `tunnel=True`, the SDK additionally establishes a tunneled URL through whichever share-link infrastructure the SDK reuses (Gradio's, by default). Both URLs work; the local one for the user, the tunneled one for whoever they share it with. Closing the session (or the process) tears down both.

A user wanting a long-lived shared deployment follows the Spaces recipe: copy a Dockerfile and Spaces config, adapt them to their session script, push to a Space. The SDK does not ship a `deploy_to_space()` command in v1.

In a notebook or a script that constructs several sessions, each `start()` call binds its own port, opens its own browser tab, and is independently observable.

## Behavioral requirements

1. **The server binds to `127.0.0.1` only.** v1 has no `host` argument and no opt-in to bind on other interfaces. The local server is reachable only from the local machine. Remote access is exclusively via the explicit tunneling path.

2. **The port is OS-allocated.** v1 has no fixed port. Each `start()` requests an ephemeral port from the OS; the URL returned reports whichever port was assigned. No port-conflict handling is needed because the OS allocates a free one.

3. **`start()` opens the browser by default.** Calling `start()` opens the user's default browser to the session URL. A keyword argument (`open_browser=False`) suppresses this. The auto-open is best-effort: if no default browser is available (e.g., headless environment), `start()` returns the URL successfully and skips the open without erroring.

4. **The local URL has no path-prefix scheme.** Each session has its own port. The URL is `http://127.0.0.1:<port>/` with no session-specific path prefix. Multiple sessions in one process do not share a port or a path-prefixed router.

5. **Multiple sessions can run concurrently in one process.** Constructing and starting any number of sessions in the same process is supported. Each gets its own port; the implementation may share underlying HTTP infrastructure but the per-session URLs are independent. Stopping one session does not affect the others.

6. **`tunnel=True` activates a tunneled share URL.** When passed to `start()`, the SDK additionally establishes a tunneled URL via the reused share-link infrastructure and returns both URLs (local and tunneled). The tunneled URL exposes the same session content via the same code path; there is no separate "tunneled mode" in the session itself.

7. **Tunneled URLs have no SDK-level access control.** The tunneled URL is a public ad-hoc-review surface. Anyone with the URL can view the session. The SDK does not add auth on top. (Same caveat the README implies; same model as Gradio share links.)

8. **No outbound network on default start.** A `start()` without `tunnel=True` and without subsequent `push_to_hub` makes no outbound connections. No analytics. No version checks. No telemetry.

9. **Server lifecycle ends with the session or the process.** Stopping a session (an explicit teardown, or process exit) releases its port and tears down its tunnel if any. The server does not outlive the process. Crash recovery is via the working directory, not via a daemon.

10. **The serving layer is implementation-internal.** Whether the SDK builds on Gradio's serving stack, FastAPI directly, or anything else is a v1 implementation question (per README §9 open questions). The spec commits to the observable contract: a URL serving a working UI for the schema, durable per [[session-lifecycle]] requirement 10, with the security and binding properties above.

11. **Spaces deployment is a recipe.** The SDK ships a documented recipe (Dockerfile, HF Spaces config, example session script) for users who want to deploy a session as a long-lived Spaces app. There is no `session.deploy_to_space()` method in v1. Users follow the recipe, push to Spaces themselves.

12. **A served session enforces the lifecycle's read-only-after-completion.** When a session is completed (per [[session-lifecycle]] requirement 9), the URL continues to serve the final state in a read-only mode. Edits attempted from the UI after completion are ignored; the UI surfaces this clearly.

## External interface

The runtime exposes itself only through the lifecycle (per [[session-lifecycle]]). The user-visible options on `start()`:

- **`session.start(open_browser=True, tunnel=False)` → `url` or `(url, tunnel_url)`** — starts the server and returns the local URL. With `tunnel=True`, returns both URLs as a tuple.

These flags are the v1 surface. No additional binding/host/port arguments are exposed.

## Edge cases & error behavior

- A `start()` in a headless environment (no default browser) returns the URL and skips the auto-open without erroring. The caller can read the URL and present it to the user another way.
- A `start()` while no ephemeral ports are available (effectively impossible on modern OSes) errors with the underlying OS error.
- A `start(tunnel=True)` while the tunnel infrastructure is unreachable errors with a clear message; the local URL is still served.
- Calling `start()` on a session that is already started returns the existing URL(s) without re-binding (per [[session-lifecycle]] Edge cases).
- Visiting the URL of a stopped session shows the OS / browser's default "connection refused" — the SDK does not run a stub responder.
- Concurrent sessions in one process binding ports near each other do not interfere; each is independent.
- A session whose underlying working directory has been deleted while served continues to serve the in-memory state but cannot persist further edits; the UI surfaces a clear error and the next attempted write fails. (Recovery requires a fresh session against a fresh working directory.)
- A tunneled URL kept open after the session is completed continues to serve the read-only view until teardown.
- Browser caching: rendered UI assets may be cached by the browser, but session state is always fetched fresh; the SDK does not rely on stale cached state.
- A session served on an OS that disallows the auto-open browser path (sandboxed environment, container) fails the open silently and returns the URL.

## Acceptance criteria

- [ ] `start()` returns a `http://127.0.0.1:<port>/` URL and binds the server to that interface only.
- [ ] `start(open_browser=False)` returns the URL without opening a browser.
- [ ] `start(tunnel=True)` returns both a local URL and a tunneled URL; the tunneled URL serves the same session.
- [ ] Two sessions started in the same Python process get distinct ports and serve independently; closing one does not affect the other.
- [ ] No outbound network traffic is observable from a `start()` call without `tunnel=True` and without subsequent `push_to_hub`.
- [ ] `start()` in a headless container returns a URL and does not error on the failed browser open.
- [ ] After `complete()` resolves, the served URL renders the final state read-only; attempting to edit produces no state change.
- [ ] No code path exposes a `host=` or `bind=` argument in v1.
- [ ] No code path automatically deploys to Spaces; users follow the documented recipe.

## Dependencies

- Depends on: [core](./core.md), [session-lifecycle](./session-lifecycle.md), [component-library-core](./component-library-core.md)
- Depended on by: [standalone-usage](./standalone-usage.md), [agent-loop-integration](./agent-loop-integration.md)

## Open questions

- What's the underlying serving stack — Gradio's FastAPI layer, FastAPI directly, or something else? (README §9.)
- What's the state-sync mechanism between server and browser — WebSocket, SSE, polling? (README §9.) Affects how `read()`/`diff()` are wired but not the spec's contract.
- Is the rendered UI a React app, server-rendered HTML, or hybrid? (README §9.)
- Tunneling provider in v1: Gradio's existing share-link service, or a parallel one?
- Should the SDK ship a CLI front-end (`hf-data run my_session.py`) that wraps the runtime? Cross-listed with [[standalone-usage]] and [[hub-integration]].
- Is there ever a v1 case for binding to non-127.0.0.1 (e.g., a developer running in a container, where the container's localhost isn't reachable from the host browser)? Currently no escape hatch; revisit if container users hit this.
- Per-process resource limits if many sessions run concurrently — implementation concern.

## Out of scope

- Binding to non-127.0.0.1 interfaces.
- Built-in `deploy_to_space()` method.
- Telemetry, analytics, or update checks.
- A persistent daemon / background server outliving the process.
- SDK-level auth on tunneled URLs.
- Multiplexing multiple sessions on a single port.
- HTTPS termination on the local server (the local URL is plain HTTP; tunneling provider supplies its own TLS).
- Reverse-proxy / subdomain configurations.
- A long-poll fallback for state sync if WebSocket is unavailable (implementation question).
- WebSocket-based agent push (the agent observes via `read()`/`diff()`, not via push from the server).
