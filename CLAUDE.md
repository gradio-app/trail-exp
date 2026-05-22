# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Current state

> **Keep this section current.** After any change that shifts what's implemented, deferred, or wired together (new endpoint, new component, removed stub, gap closed), update the relevant bullets in this section in the same change. This is the snapshot Claude reads at the start of every session — stale text here actively misleads future work. Specs and the project `README.md` are *not* progress docs; do not touch them for status updates.

Implementation is in progress. **trajectory-viewer is the end-to-end pilot**: full round-trip from typed `Schema` → JSON Schema export → live HTTP server → SvelteKit UI → annotation → completion → on-disk artifact has been validated. The other five components are explicitly deferred until that path is fully exercised.

### Python (foundational floor — done)

- `src/trail/` — `schema/` (base, components, errors, from_jsonschema, hash, introspection, jsonschema, markers, validation), `session/` (artifact, completion, errors, events, hub, lifecycle, manifest, readme, server, state), `agent.py` (elicitation helper), and `mcp.py` (FastMCP wrapper). Runtime deps are `pydantic>=2.6`, `huggingface_hub>=0.24`, and `fastmcp>=2` per `pyproject.toml`; `pytest>=8` is the dev dep. The wheel build force-includes `ui/build/` into the package as `trail/ui_dist/` (`[tool.hatch.build.targets.wheel.force-include]`) so installed copies are self-contained — `_find_ui_dist` in `session/server.py` checks `TRAIL_UI_DIST`, then the packaged `ui_dist/`, then walks parents for an in-repo `ui/build/` (the editable-install / dev fallback). `npm run build` from `ui/` is therefore a prerequisite of `python -m build`.
- `tests/` — 133 passing tests covering session construction, persistence, resume, diff, completion, server, export hashing, schema introspection, validation, agent elicitation, Hub push/from_hub (mocked), JSON Schema → Python schema translation (including optional fields whose markers survive the Pydantic Optional wrapping), and the MCP wrapper's five tools end-to-end including wrapper-restart resume, the form-elicit accept / decline branches of `start_session`, the URL-elicit branch when the host advertises `capabilities.elicitation.url`, the MCP Apps `resources/read` branch for SEP-2133 hosts, and the inline EmbeddedResource branch for the Anthropic `clientInfo.name` whitelist.
- `LabelingSession` surface implemented: `read`, `diff(since=...)`, `complete()`, `artifact()`, `append_trace()`, `start()`/`stop()`, `push_to_hub()` and `LabelingSession.from_hub()`. The constructor also accepts an optional `session_id=` kwarg so the wrapper can use the id as the working-dir name. `start(tunnel=True)` still raises `NotImplementedError` pointing at [[local-server-runtime]].
- Agent handoff: `trail.make_elicitation_request(session, prompt=..., **host_kwargs)` returns an MCP `elicitation/create` payload (message + `requestedSchema` for a `reply` field) embedding the session URL. Errors with `SessionNotStarted` if called before `start()`.
- Hub: `session.push_to_hub(repo_id, path='', token=None, commit_message=None, **hub_kwargs)` snapshots the working dir under the session lock and uploads via `HfApi.upload_folder` (creating the Dataset repo if needed, defaulting commit message to `Update session <id>`). `LabelingSession.from_hub(repo_id, *, schema, path='', revision=None, token=None, working_dir=None)` downloads via `snapshot_download` and resumes through the existing artifact-load path; default working_dir is `~/.cache/trail/hub/<repo>[_<path>][_<revision>]`. `schema` is a keyword-only extension of the spec signature because JSON Schema export is one-way ([[schema-definition]] req 9).
- JSON Schema → Python: `trail.schema_from_json_schema(js, name=...)` builds a Pydantic-backed `Schema` subclass at runtime from a JSON Schema dict. Supports primitives, `enum` (→`Literal`), required-vs-optional via the `anyOf:[T,null]` shape Pydantic emits, nested objects, list-of-object, list-of-enum (multi-select), `$ref` against `$defs`, and curated `x-trail` markers (label, slider, markdown, trajectory-viewer, annotation-queue). Rejects `oneOf` / `allOf` / `not` / `if/then/else` / non-trivial `anyOf` / external refs / recursive refs with `UnsupportedJsonSchema`.
- MCP wrapper (`src/trail/mcp.py`): `TrailMCPServer(root=...)` owns a session registry under `~/.cache/trail/mcp/<session_id>/` and exposes the five MCP tools via `build_fastmcp_app(server)`. The wrapper's `start_session(schema, data, prompt)` tool selects a handoff branch by inspecting `ClientCapabilities` at call time, in order: (1) **MCP Apps UI** (`ctx.client_supports_extension("io.modelcontextprotocol/ui")` *or* `clientInfo.name` ∈ `_KNOWN_UI_CLIENT_NAMES = {"claude-ai"}`) → SEP-2133 hosts (Cursor, Copilot, …) preload a static MCP App shell at `ui://trail/view.html` (via `_meta.ui.resourceUri`), receive `{session_id, url}` in `structuredContent` through `ui/notifications/tool-result`, and mount the live session in a nested iframe; the tool also returns a text fallback with the URL. Whitelisted legacy hosts (`claude-ai`) that don't declare SEP-2133 still receive the inline `EmbeddedResource` block. Done in the trail UI fires a `tool` postMessage that nudges the host to invoke `complete_session`. The *Code* pane (`claude-code`) is **not** whitelisted — empirically (2026-05-20, 2.1.142) it dumps embedded HTML as raw text rather than rendering it, so it stays on the form-elicit path until it ships proper rendering + capability declaration. (2) **URL-mode elicit** (`capabilities.elicitation.url` is a `UrlElicitationCapability`) → calls `ctx.session.elicit_url(message, url, elicitation_id=session_id)` so the host renders the session URL inline (webview / "Open" button). (3) **Form-mode elicit** (elicitation capability present but no submode) → calls `ctx.elicit(message, response_type=_HumanReply)` for a classic `{reply: string}` prompt. (4) **Bare host** (any elicit attempt raises `McpError`/`ToolError`) → returns the spec'd `{session_id, url, elicitation}` payload so the caller can drive completion manually. For URL- and form-elicit, Accept auto-completes and returns the artifact; Decline/Cancel stops the server and returns `cancelled`/`dismissed`. Every `start_session` call logs `clientInfo`, `capabilities` (`exclude_none=False` + `exclude_none=True` views), and the chosen branch to `<root>/wrapper.log` so the operator can post-hoc verify why a particular branch fired. The four other tools — `read_state`, `diff_state`, `complete_session`, `append_trace` — are unchanged. Cold lookups for an unknown `session_id` resume from disk so a wrapper restart between calls is transparent (req 14). The `trail-mcp` console script (`pyproject.toml [project.scripts]`) runs the wrapper with `--root`, `--transport stdio|http`, `--host`, `--port`, `--log-level` flags.
- **MCP elicitation / UI flow** — `specs/mcp-server-wrapper.md` req 7 specifies a non-blocking `start_session` whose elicitation payload the *agent* is expected to forward to its host. In practice no in-the-wild MCP host lets the agent-side model proactively call `elicitation/create` from a tool result, so the wrapper drives the handoff itself based on the *real* `ClientCapabilities` shape declared during initialize. Empirical findings (captured from `wrapper.log` against `claude-code 2.1.142` on 2026-05-20): `capabilities = {experimental: None, sampling: None, elicitation: {form: None, url: None}, roots: {listChanged: None}, tasks: None}` with `populated = {elicitation: {}, roots: {}}` — Claude Code 2.1.x declares only the bare elicitation parent capability (no `form`/`url` submodes) and no `extensions` per SEP-2133, so the wrapper falls through to legacy form-elicit. The URL-elicit and SEP-2133 branches are wired and tested; they'll start firing the moment a host (Codex, Goose, future Claude builds) declares the relevant capability — no further code change required. The Svelte side of the iframe bridge lives in `ui/src/lib/mcp-ui.ts` (`isEmbedded`, `notifyCompleted`, `notifyPreferredSize`) and is wired into `+page.svelte`. **`start_session` always creates a fresh session id** (no reuse of in-progress sessions). **`start_session` sets ``resourceUri`` to `ui://trail/view.html`** so hosts like Cursor render an embed in the tool panel. The MCP App shell mounts the UI via a **shared loopback gateway** ``http://127.0.0.1:<port>/?session_id=<id>`` where port selection is internal: `UiGateway` in `session/gateway.py` scans **7299–7319** and binds the first free port (``TRAIL_UI_GATEWAY_PORT`` is an optional preferred-first hint, not something agents configure). MCP Apps CSP pre-declares the whole range so ``frame-src`` permits whichever port gets chosen. The UI reads `session_id` from the query string (`ui/src/lib/session-api.ts`). The preload shell polls app-only ``get_active_session`` when hosts omit ``ui/notifications/tool-result``. **Done** in the nested trail iframe posts a legacy MCP-UI ``{type:"tool"}`` message; the shell translates that to MCP Apps ``tools/call complete_session`` plus a ``ui/message`` user nudge so the agent continues after labeling.
- Local server (`src/trail/session/server.py`) serves `GET /schema`, `GET /state`, `GET /diff`, `GET /status`, `POST /state`, `POST /complete`. Top-level paths beginning with `_` are persisted verbatim and skipped by schema validation, which is how the UI carries its `_ui_annotations` blob without it being part of the declared schema (temporary; see "known gaps").

### UI (trajectory-viewer pilot — done)

- `ui/` — SvelteKit + Svelte 5 + Vite + TypeScript, static-adapter build under `ui/build/`. Served by the Python session server when present (see `_find_ui_dist` in `server.py`).
- `ui/src/routes/+page.svelte` is the schema-driven shell: loads `/schema`, `/state`, `/status` on mount; dispatches `x-trail.component` to the right component; renders a single schema-independent **Done** control (per [[session-lifecycle]] req 7) with a blockers panel for failed validation; flips to a "Completed" badge once the session is frozen. The shell ports the `01-threaded-trace-dense` design from the Label-explore handoff bundle — a compact 32px top bar (brand · crumb · sync pill · prev/next/counter · Flag · Done) tuned to embed inside narrow MCP-host iframes (560–820px). Keyboard shortcuts `Q` toggle the queue drawer, `J`/`K` step prev/next, `Esc` closes overlays. A `Flag` button in the topbar toggles `overall.flag` (an opaque pass-through on the `_ui_annotations.overall` blob — surfaced in the queue strip as a plum dot for the active item).
- `ui/src/lib/`:
  - `transport.ts` — thin `POST /state` wrapper.
  - `coalesce.ts` — per-path debounce + in-flight serialization so concurrent edits to the same field land in order.
  - `sync.ts` — per-path status (`idle` / `syncing` / `invalid` / `error`) surfaced as the topbar sync pill.
  - `complete.ts` — `fetchStatus()` / `postComplete()` helpers.
- `ui/src/lib/components/trajectory-viewer/` — dense single-column variant. `TrajectoryViewer.svelte` owns a sticky `.tmeta` header (title + outcome pellets + quality mini-pips), a scrollable `.trace-d`, an inline `.pinlist` of span pin-chips, a 24px `.shelf` hot-key hint strip, and a bottom-sliding `LabelRail` "sheet" that only opens when a span is active. Span selection via mouseup uses code-point offsets per [[component-library-core]]'s anchor encoding; `Step.svelte` uses 9px markers, `SYS/USR/AST/TL` role abbreviations and a 13px serif bubble; `ToolCall.svelte` keeps the editable arg table behind a 10.5px-mono compact summary; edits land on step content and tool-call args; `QueueItemHost` re-mounts the viewer per queue item so annotations are kept per-item.
- `ui/src/lib/components/annotation-queue/` — `AnnotationQueue.svelte` is a 36px-wide collapsed strip of numbered dots (status colored, `2L/4O/1F` footer counter) that expands into a 240px overlay drawer with a scrim dimming the focus area. `drawerOpen` is a bindable prop driven by the parent (so the page-level `Q` shortcut can flip it). Only the trajectory-viewer item shape is wired; other item sub-schemas fall back to a JSON dump.

### Demos

- `demo/basic.py`, `demo/queue.py`, `demo/trajectory.py` — runnable scripts. The trajectory demo is the canonical end-to-end smoke: it builds the session, prints the MCP elicitation payload an agent would send to its host, calls `append_trace` for the handoff, blocks on completion, and (only if `TRAIL_HUB_REPO=<user>/<repo>` is set) pushes the completed artifact to the Hub. A customer-service refund agent run with 11 steps is the seed.
- `trail/` at the repo root (distinct from the `src/trail/` package — easy to confuse) is the output location for working-directory artifacts produced by demo runs. Each subdir contains the artifact-format file set (`schema.json`, `state.json`, `events.jsonl`, `manifest.toml`, `README.md`).

### Deferred

These v1 components are deliberately not implemented yet — the project decision is to validate the end-to-end flow with trajectory-viewer first, then build the others against the patterns that actually got reused. The schema-driven shell renders unknown components with an explicit "not implemented" pill so the deferral is visible in the UI.

- `rubric-grid`, `pairwise-comparator`, `schema-prober`, `diff-reviewer` — no implementation yet.
- `annotation-queue` — exists, but only the trajectory-viewer item rendering is wired; non-trajectory item sub-schemas fall back to a JSON dump.
- Per-step annotation scope on trajectory-viewer ([[trajectory-viewer]] req 4 names three scopes; per-trajectory and per-span are wired, per-step is not).
- Schema-declared annotation shape — annotations currently persist as the underscore-prefixed `_ui_annotations` blob outside the declared schema. The spec says the schema author declares one annotation sub-schema and all annotations conform to it; this conversion is queued for after a second component lands.
- `start(tunnel=True)` ([[local-server-runtime]]) still raises `NotImplementedError`; tunneling is the last runtime piece left to wire.

Commands:

- `pytest` — run the test suite.
- `trail` — package CLI entry point (`trail.__main__:main`).
- `trail-mcp` — start the MCP wrapper (`trail.mcp:main`). Defaults to stdio transport against `~/.cache/trail/mcp`.
- `npm run dev` / `build` / `check` / `lint` / `format` from `ui/` — the Svelte app's Vite scripts. The Python server picks up `ui/build/` automatically, so `npm run build` once before `python demo/trajectory.py` for the full integrated experience.

Specs in `specs/` remain the source of truth for the design contract; the implementation tracks against them.

## What the project is

An agent-native SDK (Python) for building data UIs from typed schemas. A user (human or agent) declares a typed Python class; the SDK renders it as a local-first labeling/grading/auditing UI, captures state through a `127.0.0.1` HTTP server, and produces a Hugging Face Hub-compatible artifact.

The eight-word tagline is load-bearing: *an agent-native SDK for building data UIs from typed schemas*. Resist framings that contradict it (it is not a platform, not a hosted product, not a labelling-team workflow tool).

## How the specs are organized

- `README.md` — philosophy, scope, out-of-scope, open questions, success criteria. Source of project-level commitments.
- `specs/INDEX.md` — entry point. Lists every feature spec, the dependency graph (mermaid), the cross-cutting open questions, and the canonical reading order.
- `specs/core.md` — cross-cutting commitments (session as central abstraction, schema-as-source-of-truth, single-human, local-first, crash-safe, Hub-as-only-system-of-record). Every other spec depends on this.
- `specs/schema-definition.md`, `specs/session-lifecycle.md`, `specs/artifact-format.md` — foundational layers.
- `specs/component-library-core.md` + six component specs (`rubric-grid`, `trajectory-viewer`, `pairwise-comparator`, `schema-prober`, `diff-reviewer`, `annotation-queue`) — the closed v1 component set.
- `specs/local-server-runtime.md`, `specs/hub-integration.md`, `specs/standalone-usage.md`, `specs/agent-loop-integration.md`, `specs/mcp-server-wrapper.md` — runtime and caller-facing layers.

Specs link to each other with `[[spec-name]]` syntax. Each spec has the same sections: Summary, User-facing behavior, Behavioral requirements, Edge cases & error behavior, Acceptance criteria, Open questions, Out of scope.

Reading order that respects deps: core → schema-definition → session-lifecycle → component-library-core → (six components) → artifact-format → hub-integration → local-server-runtime → standalone-usage → agent-loop-integration → mcp-server-wrapper.

## Architectural commitments to preserve

These are pulled from the specs and are not up for re-litigation in implementation:

- **Session is the unit of work.** No projects, workspaces, users, queues, dashboards. Hub is the only external system of record.
- **Schema is the source of truth.** UI, state, validation, and artifact are all derived from the typed schema. Nothing observable is configured outside it.
- **Single human per session.** Concurrent edits are undefined in v1.
- **Agent writes only at construction.** After `start()`, the agent is read-only — no `write`/`set`/`update` surface exists.
- **Local-first, no telemetry.** `127.0.0.1` only, OS-allocated port, no outbound network on default `start()`. Tunneling and Hub publish are explicit opt-ins.
- **Crash-safe via working directory.** Every state transition is durably persisted before being acknowledged. Construction against an existing working directory silently resumes.
- **Working directory IS the artifact.** No separate export step. `schema.json` + `state.json` + `events.jsonl` + `manifest.toml` + `README.md` (+ optional `agent_trace.jsonl`). `events.jsonl` is the source of truth; `state.json` is a denormalized snapshot.
- **v1 component set is closed.** No third-party extension surface in v1; adding a component requires a change to the SDK.
- **MCP is one caller among many.** The lifecycle surface is identical across Python script, notebook, terminal agent (via elicitation), and MCP host. Caller-specific affordances are recipes, not framework features.

## Design principles (from README §1)

- **Tools, not platforms.** Every requested team/queue/auth feature is a composable adjacency, not a core feature.
- **Generality at the workflow layer, specificity at the primitive layer.**
- **Small core, curated extensions.** The component library is the moat *because* it's small. Resist scope creep — re-read the spec quarterly.
- **Optimize for casual contribution.** A new component should be a single-file PR.
- **Lead docs with the standalone case.** Agent integration is the second example, not the first.

## User preferences

- **Minimal dependencies.** Bias hard against adding a library; sit on existing infrastructure (Gradio's serving stack, Pydantic, HF Hub client, FastMCP) where the spec already commits to it. Justify any new top-level dependency.
- **Under-extraction over over-extraction.** Three similar lines beat a premature abstraction. Don't refactor speculatively. Don't introduce helpers, configuration layers, or extension hooks unless the spec demands them or the third use case has arrived.
- **Performance is a first-class concern.** Especially in the hot paths the spec calls out: `read()`/`diff()` state observation, durable persistence per state transition, real-time validation on every edit, span-anchor stability across reads.
- **Testing as a first principle.** Tests come with the code, not after. Acceptance criteria in each spec are the contract — most translate directly to test cases.

## Commit style

- **All lowercase.** No capitals in commit titles.
- **Few words.** Aim for a short subject line.
- **Subject only.** No body, no trailing details, no co-author trailers.
- **Not conventional commits.** No `feat:`, `fix:`, `chore:` prefixes.

Examples of the shape: `add schema hash`, `wire up events log`, `fix port leak on shutdown`.
