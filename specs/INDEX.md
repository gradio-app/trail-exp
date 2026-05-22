# Project — Feature Specs

An agent-native SDK for building data UIs from typed Python schemas. A user (human or agent) declares a typed schema, the SDK generates a labeling/grading/auditing UI for it, the human fills it in via a local browser tab, and the result is a reproducible artifact that lives locally by default and on the Hugging Face Hub on demand. The same surface is driven from a Python script, a notebook, an MCP-capable agent, or a terminal coding tool. The SDK ships a small curated component library and the agent-loop primitives that make handoff ergonomic; everything else (auth, queues, multi-tenancy, project management) is intentionally out of scope.

## Specs

### Foundations
- [core](./core.md) — cross-cutting commitments: session as central abstraction, schema-as-source-of-truth, single-human, local-first, crash-safe, Hub-as-only-system-of-record, no platform features.
- [schema-definition](./schema-definition.md) — typed Python schemas, curated `Annotated` markers, real-time non-blocking validation, nested-tree composition, JSON Schema export (one-way), hash-based versioning.
- [session-lifecycle](./session-lifecycle.md) — `LabelingSession` construction, start/read/diff/complete/artifact/run/append_trace + Hub methods. Resume by reconstructing against existing working directory.

### Component layer
- [component-library-core](./component-library-core.md) — the contract every component implements; leaf inputs and composites are the same model; span-anchored notes as a shared opt-in concept.
- [rubric-grid](./rubric-grid.md) — items × criteria, mixed score types per criterion, optional per-cell rationale, items growable.
- [trajectory-viewer](./trajectory-viewer.md) — agent step list with canonical-shape recognition + pass-through; per-trajectory / per-step / per-span annotations; edits as separate "edit annotation" overlays.
- [pairwise-comparator](./pairwise-comparator.md) — single A vs B + preference (A/B, A/B/tie, A/B/tie/both-bad) + schema-declared rationale + span-anchored notes on A or B.
- [schema-prober](./schema-prober.md) — review-only list of (JSON Schema, call payload, response) records; schema-declared evaluation with shipped templates including the Recipe-3 default.
- [diff-reviewer](./diff-reviewer.md) — single (before, after) diff (text/code or structural JSON), side-by-side ↔ unified toggle, line-range and sub-line span comments.
- [annotation-queue](./annotation-queue.md) — paginates a list of items each rendered with the same sub-schema; item-by-item navigation with prev/next + jump-to; filter all/undone/done; growable per schema.

### Persistence & publishing
- [artifact-format](./artifact-format.md) — `schema.json`, `state.json`, `events.jsonl` (seed at index 0), optional `agent_trace.jsonl`, `manifest.toml`, auto-generated `README.md`. Working directory IS the artifact; events are source of truth, state is denormalized snapshot.
- [hub-integration](./hub-integration.md) — Dataset repos, one artifact per repo by default with subfolder option, push-as-commit on main, `from_hub` with revision/path/token, Hub permissions respected as-is.

### Deployment & callers
- [local-server-runtime](./local-server-runtime.md) — always 127.0.0.1, OS-allocated port, browser auto-open, `tunnel=True` for Gradio-style share links, Spaces deployment as a recipe.
- [standalone-usage](./standalone-usage.md) — `session.run()` one-call helper, graceful Ctrl-C with summary, no implicit publish, IPython display in notebooks.
- [agent-loop-integration](./agent-loop-integration.md) — `make_elicitation_request` builder, `session.append_trace`, no higher-level wrapper (recipes-not-frameworks), agent stays read-only after construction.
- [mcp-server-wrapper](./mcp-server-wrapper.md) — optional standalone FastMCP server; five tools (`start_session`, `read_state`, `diff_state`, `complete_session`, `append_trace`); accepts JSON Schema input; one wrapper hosts many sessions addressed by `session_id`.

## Dependencies

```mermaid
graph TD
  core[core]
  schema[schema-definition]
  lifecycle[session-lifecycle]
  artifact[artifact-format]
  components[component-library-core]
  rubric[rubric-grid]
  traj[trajectory-viewer]
  pair[pairwise-comparator]
  prober[schema-prober]
  diff[diff-reviewer]
  queue[annotation-queue]
  runtime[local-server-runtime]
  hub[hub-integration]
  standalone[standalone-usage]
  agent[agent-loop-integration]
  mcp[mcp-server-wrapper]

  schema --> core
  lifecycle --> core
  lifecycle --> schema
  artifact --> core
  artifact --> schema
  artifact --> lifecycle
  components --> core
  components --> schema
  components --> lifecycle
  rubric --> components
  traj --> components
  pair --> components
  prober --> components
  diff --> components
  queue --> components
  runtime --> core
  runtime --> lifecycle
  runtime --> components
  hub --> core
  hub --> artifact
  hub --> lifecycle
  standalone --> core
  standalone --> schema
  standalone --> lifecycle
  standalone --> runtime
  standalone --> artifact
  agent --> core
  agent --> schema
  agent --> lifecycle
  agent --> runtime
  agent --> artifact
  mcp --> core
  mcp --> schema
  mcp --> lifecycle
  mcp --> artifact
  mcp --> agent
  mcp --> runtime
```

A reading order that respects dependencies: core → schema-definition → session-lifecycle → component-library-core → (the six concrete components) → artifact-format → hub-integration → local-server-runtime → standalone-usage → agent-loop-integration → mcp-server-wrapper.

## Open cross-cutting questions

These cut across multiple specs and remain unresolved. Each is also recorded under the spec(s) where it most directly applies; this list keeps them visible together.

- **Project name and console-script entry-point names.** Affects [[hub-integration]], [[standalone-usage]], [[mcp-server-wrapper]]. README §9 names this as TBD.
- **Pydantic vs `@dataclass` vs custom decorator.** [[schema-definition]] open question; an implementation choice but it shapes every example in the docs and the agent-side ergonomics.
- **Default working-directory location** when not supplied at session construction. Cross-listed in [[session-lifecycle]], [[artifact-format]], [[hub-integration]], [[standalone-usage]], [[mcp-server-wrapper]]. Likely a per-OS cache location with a per-session subdirectory, but committed nowhere.
- **Span-anchor encoding** for span-anchored notes. Consolidated under [[component-library-core]] after the cascade; needs one consistent encoding per content kind (plain text, code, markdown-rendered text, structured display) before v1.
- **Complete event vocabulary** for `events.jsonl`. Listed in [[artifact-format]] open questions; needs enumeration before v1.
- **JSON Schema → Python schema coverage** in [[mcp-server-wrapper]]. Which JSON Schema constructs (`oneOf`, `allOf`, `$ref`, conditionals) are supported in v1? Currently "the basics"; needs explicit list.
- **Curated marker vocabulary** in [[schema-definition]]. Likely a small set (component selector, label, help text, ordering hint, numeric min/max, string pattern, enum override, score-style hints), but the exact list is not yet enumerated.
- **`File upload` component status.** [[component-library-core]] open question; depends on durability + Hub size limits. v1 or v2.
- **Future iteration: agent/human authorship demarcation** in artifact provenance. [[artifact-format]] notes this as a future iteration; v1 records all writes uniformly.
- **CLI front-end.** [[standalone-usage]] defers to post-v1. The MCP wrapper has its own CLI; whether a separate user-facing CLI ships in v1 (`hf-data new/run/publish` per README §9) is open.
- **Schema migration story.** Out of scope for v1 ([[schema-definition]] Out of scope), but needed before any major version transition.
- **Multi-human collaboration.** [[core]] requirement 3 commits to single-human in v1 (undefined if violated). The "deferred or never?" question from README §9 is unresolved.
- **State-sync mechanism** between server and browser (WebSocket vs SSE vs polling). [[local-server-runtime]] open question; affects `read()`/`diff()` performance characteristics but not their contract.
- **Notebook integration depth.** [[standalone-usage]] commits to clickable URL only in v1; inline iframe is open for future versions.

## Out-of-scope at the project level

The README's §6 "Out-of-Scope" list applies project-wide and is reflected in individual spec Out-of-scope sections. Highlights:

- User management, roles, permissions, SSO.
- Hosted runtime as a paid service.
- Persistent queues, dashboards, team workflows.
- Multi-tenant deployment.
- Pixel-level annotation, video timeline annotation.
- An end-to-end training pipeline; a judge model; an LLM API client; an eval harness.
- Agent orchestration logic (the agent is the caller, not the callee).

These are intentional non-goals and are not deferred-to-future-versions; they are categorical exclusions to keep the SDK small.
