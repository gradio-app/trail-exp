# AGENTS.md

This file provides guidance to Codex (Codex.ai/code) when working with code in this repository.

## Current state

Implementation is in progress. The codebase has:

- `src/trail/` — Python package. `schema/` (base, components, errors, hash, introspection, jsonschema, markers, validation) and `session/` (artifact, completion, errors, events, lifecycle, manifest, readme, server, state). Only runtime dep is `pydantic>=2.6` per `pyproject.toml`; `pytest>=8` is the dev dep.
- `tests/` — pytest suite covering session construction, persistence, resume, diff, completion, server, export hashing, schema introspection, validation.
- `ui/` — SvelteKit + Svelte 5 + Vite + TypeScript app. Components started under `ui/src/lib/components/`: `annotation-queue`, `trajectory-viewer`.
- `demo/` — runnable demo scripts (`basic.py`, `queue.py`, `trajectory.py`).
- `trail/` at the repo root (distinct from the `src/trail/` package — easy to confuse) is the output location for working-directory artifacts produced by demo runs. Each subdir contains the artifact-format file set (`schema.json`, `state.json`, `events.jsonl`, `manifest.toml`, `README.md`).

Commands:

- `pytest` — run the test suite.
- `trail` — package CLI entry point (`trail.__main__:main`).
- `npm run dev` / `build` / `check` / `lint` / `format` from `ui/` — the Svelte app's Vite scripts.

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
