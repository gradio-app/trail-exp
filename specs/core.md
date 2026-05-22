# Core

## Summary
Cross-cutting commitments shared by every feature in this SDK. The session is the central abstraction. The typed schema is the source of truth for everything observable about a session — the UI rendered, the state captured, the artifact produced, the validation enforced. Sessions are single-human, local-first, ephemeral by default, and durable across crashes within their working directory. The Hugging Face Hub is the only external system of record; there are no platform features (no users, roles, projects, queues, or workspaces) beyond what the Hub itself provides.

## User-facing behavior
A user — human or agent — defines a session by providing a typed schema and optional seed data. They obtain a session object. They start it; a local URL becomes available. A human visits the URL, performs the work the schema describes, and signals completion. The session yields an artifact: a self-contained, reproducible record of what was done. The artifact lives locally by default and can optionally be pushed to the Hub, where it remains the canonical reference.

This loop is the entire surface. Every feature in this SDK either supports a step of it (defining the schema, rendering it, capturing state, persisting the artifact, signaling completion) or makes it accessible from a particular caller (a Python script, an agent, a notebook, an MCP-capable tool).

## Behavioral requirements

1. **Session as the unit of work.** Every interaction is scoped to a single session. There is no project, workspace, or higher container. Two sessions are independent by definition.

2. **Schema is the source of truth.** The schema fully determines what the UI renders, what state may be captured, what the artifact contains, and what counts as valid input. Components, validation, and serialization are all derived from the schema; nothing observable is configured outside it.

3. **Single human per session.** A session is intended for one human at a time. Behavior when two browsers connect to the same session URL concurrently is undefined in v1. The SDK does not coordinate concurrent edits and does not promise convergence.

4. **Agent writes only at construction.** When an agent drives a session, it provides the schema and any seed data at session creation. After the session is started, the agent is a read-only observer: it may read full state, request diffs, and await completion, but it does not write to session state. All in-session writes originate from the human via the UI.

5. **Local-first by default.** A session opens a server bound to `127.0.0.1` on a randomly chosen port. No outbound network call is required to run a session, save its artifact locally, or complete it. Telemetry is off by default. Remote access (Hub publish, share-link tunneling, Spaces deployment) is always opt-in.

6. **Crash-safe within the working directory.** Every state transition in a session is durably persisted to a local working directory before being acknowledged to the caller. If the server process dies, relaunching the session against the same working directory resumes from the last persisted state without data loss. The exact on-disk layout is owned by [[artifact-format]].

7. **Stable session identity.** Each session is assigned an identifier at creation that is unique, opaque, and stable across persistence, relaunch, Hub publish, and Hub pull. An artifact loaded from the Hub has the same identifier it had locally.

8. **Format parity between local and Hub.** A session artifact has the same on-disk shape whether it lives in a local working directory or in a Hub repository. Pushing to the Hub uploads the working directory; pulling from the Hub produces an equivalent working directory. There is no Hub-specific format.

9. **Ephemeral by default, persistence opt-in.** A session that is never published leaves no record beyond its local working directory, which the user owns and may delete. Publication to the Hub is an explicit user (or agent) action; the SDK never publishes implicitly.

10. **Hub is the only external system of record.** Where a session needs to persist, share, version, or be discoverable beyond the local machine, the Hub is the destination. The SDK does not maintain a parallel registry, server-side database, account system, or project model.

11. **No platform features in v1.** Users, roles, permissions, queues, dashboards, project ownership, team workflows, multi-tenant deployment, and SSO are explicit non-goals. Where Hub permissions exist, the SDK respects them; it does not extend or replace them.

12. **Caller-agnostic.** The session behaves identically whether driven from a Python script, a notebook cell, a terminal coding agent via elicitation, an MCP-capable host via the optional MCP wrapper, or any other caller. Caller-specific affordances (e.g. inline link rendering in a chat panel) are recipes, not core requirements.

## Edge cases & error behavior

- A session whose working directory is deleted while running cannot be resumed and behaves as a fresh session if relaunched.
- A session relaunched against a working directory written by an incompatible SDK version reports a version mismatch rather than silently migrating.
- Two clients connecting to the same session URL concurrently is undefined and not detected; users are expected not to do this in v1.
- Attempting to publish to the Hub without credentials or network access fails with a clear error and leaves the local working directory untouched.

## Acceptance criteria

- [ ] A session can be created, started, completed, and turned into a local artifact without any network access.
- [ ] Killing the server process mid-session and relaunching it against the same working directory resumes with no loss of acknowledged state.
- [ ] A session pushed to the Hub and pulled back has the same identifier and the same on-disk shape as the local original.
- [ ] No code path in the SDK requires user authentication, role checks, or project membership outside of Hub-native permission checks.
- [ ] An agent driving a session has no API surface for writing to session state after the session is started.

## Open questions

- What constitutes "incompatible SDK version" for resume — major version, schema version, or a separate compatibility marker?
- Should the working directory have a default location (e.g. `~/.cache/<sdk>/sessions/<id>`) or always be caller-specified?
- What's the smallest set of `Annotated` markers that count as "core vocabulary" versus extension territory? (Owned by [[schema-definition]] but affects how broadly the source-of-truth claim applies.)

## Out of scope

- Multi-human collaboration on a single session.
- Server-side state outside the user's machine or their Hub repos.
- Authentication, authorization, or identity beyond what the Hub provides.
- Real-time agent ↔ human co-editing.
- Implicit publishing or background telemetry.
- Cross-session state (project rollups, dashboards, aggregate views).
