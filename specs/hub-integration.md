# Hub Integration

## Summary
Sessions publish to and load from the Hugging Face Hub. An artifact lives at the root of (or at a chosen subfolder within) a Dataset repo. Every push is a commit on the repo's `main` branch; the Hub's commit history is the version history. Loading from the Hub uses standard Hub credentials and respects Hub permissions as-is — the SDK invents no auth surface of its own. Pushes can happen on any in-progress or completed session, as often as the caller chooses; the SDK never publishes implicitly.

## User-facing behavior

A user with a session in hand calls `session.push_to_hub(repo_id)`. The artifact directory is uploaded to the Dataset repo at the given ID; a commit appears on the repo. The Hub renders the artifact's auto-generated `README.md` as the repo's front page. If the user pushes again later, a new commit appears with whatever has changed.

A user (the same person, a teammate, an agent following a Hub link) calls `LabelingSession.from_hub(repo_id)` to retrieve an artifact. The artifact is downloaded into a working directory; the result is a session bound to that directory, ready to be served, read, or pushed again. If the artifact is at a subfolder, the user passes the path. If the artifact is private, the user supplies a Hub token (or has one already configured); access is gated by the Hub, not by the SDK.

## Behavioral requirements

1. **Artifacts live in Dataset repos.** v1 publishes artifacts to repos of the Hub Dataset type. Other repo types (Model, Space) are not supported in v1.

2. **One artifact per repo by default; subfolders allowed.** `push_to_hub(repo_id)` writes the artifact at the repo root. `push_to_hub(repo_id, path=...)` writes it at the given subfolder within the repo. `from_hub` mirrors this: the default loads from the root; an explicit `path` loads from a subfolder.

3. **`push_to_hub` is explicit and idempotent-shaped.** The SDK never publishes implicitly. Calling `push_to_hub` uploads the current artifact directory, producing a commit that reflects the directory's state at the moment of the call. Pushing twice with no intervening changes produces no-op (no commit) or a commit with no diff, per the underlying Hub client's behavior; the SDK does not need to dedupe explicitly.

4. **`push_to_hub` works on any session state.** In-progress, completed, just-constructed — any session may be pushed. (Established in [[session-lifecycle]] requirement 13.) An in-progress push uploads the in-progress state; subsequent pushes after further edits update the repo.

5. **Each push is a commit on `main`.** The SDK does not create branches or tags. The repo's commit history is the version history of the artifact. `revision` arguments on read are honored (see below) but the SDK does not generate non-default revisions on its own.

6. **`from_hub` accepts `repo_id`, `path`, `revision`, and `token`.** The signature is `LabelingSession.from_hub(repo_id, path='', revision=None, token=None, working_dir=None)`. `repo_id` is the Dataset repo identifier. `path` defaults to the repo root. `revision` defaults to the latest commit on `main`; supplying a commit, branch, or tag loads that revision. `token` is passed through to the Hub client; absent, standard credential lookup applies. `working_dir` is the local directory the artifact is downloaded into; absent, a default location is used (per [[session-lifecycle]] open question).

7. **The artifact is downloaded as a working directory.** A successful `from_hub` produces a local directory containing the artifact's files (per [[artifact-format]]) and returns a session constructed against that directory. The session is ready to be served (per [[session-lifecycle]]) or pushed back.

8. **Permissions are the Hub's.** The SDK does not implement its own access control. A `push_to_hub` against a repo the caller cannot write to fails with the Hub's error. A `from_hub` against a private repo without credentials fails with the Hub's error. Read-after-write of a public artifact pushed by anyone works for any caller.

9. **Identity round-trips.** A session pushed and loaded back has the same `session_id` it had locally (per [[core]] requirement 7). The schema, state, events, and manifest are byte-equivalent (modulo Hub's standard normalization).

10. **The Hub renders the artifact's README.** The auto-generated (or author-supplied) `README.md` is the repo's front page on the Hub UI. No additional Hub-side rendering integration is required.

11. **Re-pushing is permitted from any process.** The artifact can be pushed from one process and then pushed again from a different process that has loaded the artifact; concurrency control is whatever the Hub provides (typically last-write-wins per file at the commit level). The SDK does not coordinate concurrent push.

12. **No SDK-managed Hub registry.** The SDK does not maintain its own index of which artifacts exist on the Hub. Discovery happens via the Hub's own search and listing surfaces.

## External interface

The two public operations exposed on the lifecycle surface (per [[session-lifecycle]] requirement 13):

- **`session.push_to_hub(repo_id, path='', token=None, commit_message=None, **hub_kwargs)`** — uploads the artifact directory to the Dataset repo at `repo_id`, optionally at `path`, with the supplied token (or default credentials), with an optional commit message (default: "Update session <session_id>"). Additional kwargs are passed through to the underlying Hub client. Creates the repo if it does not exist and the caller has permission.

- **`LabelingSession.from_hub(repo_id, path='', revision=None, token=None, working_dir=None)`** — downloads the artifact at `repo_id`/`path` at the given `revision` and constructs a session. Uses `working_dir` if supplied; otherwise a default local location.

These signatures are the v1 contract. Argument names are part of the public surface.

## Edge cases & error behavior

- A `push_to_hub` to a non-existent repo creates the repo if the caller has permission to do so on their account or the target organization; otherwise errors. This matches `huggingface_hub`'s default behavior.
- A `push_to_hub` to a repo of the wrong type (e.g., a Model repo) errors with a clear message; the SDK does not auto-convert.
- A `push_to_hub` while the working directory is mid-write (an event being persisted) waits for the in-flight write to settle before staging the upload; the artifact uploaded reflects a consistent state.
- A `from_hub` against a repo whose root contains files that do not match the artifact format (e.g., a Dataset repo with arbitrary files) errors with a clear "no artifact at this path" message.
- A `from_hub` where the local `working_dir` already exists and contains a different artifact errors; it does not overwrite.
- A `from_hub` of a `revision` that does not exist errors with a clear message.
- A `push_to_hub` of a session whose artifact's `format_version` does not match what the SDK supports refuses to push; this case can arise if the session was loaded from an artifact written by a newer SDK version.
- A `push_to_hub` where the network is unavailable fails with a clear error and leaves the local artifact intact (per [[core]] Edge cases).
- A `from_hub` of a public repo without supplying a token works using anonymous Hub access where the Hub permits it.
- `agent_trace.jsonl` (optional per [[artifact-format]]) is included if present, omitted if absent — the SDK does not synthesize one.
- Hub-side rate limits and quota errors propagate as the Hub client raises them; the SDK does not retry beyond the Hub client's defaults.

## Acceptance criteria

- [ ] `session.push_to_hub('user/repo')` uploads the artifact directory to the named Dataset repo at the root, producing a commit.
- [ ] `session.push_to_hub('user/repo', path='2026-05-13-session/')` uploads to the given subfolder.
- [ ] Calling `push_to_hub` on the same session multiple times produces multiple commits, each reflecting the artifact at the time of the call.
- [ ] `LabelingSession.from_hub('user/repo')` downloads the artifact and returns a session whose `session_id` matches what was pushed.
- [ ] `from_hub` with a `revision` argument loads that exact revision.
- [ ] `from_hub` of a private repo without credentials errors with the Hub's authentication error.
- [ ] A push followed by a from_hub round-trip produces an artifact directory whose files are byte-equivalent to the original (modulo Hub normalization).
- [ ] An in-progress session pushed mid-edit and then pulled back resumes correctly via the [[session-lifecycle]] resume path.
- [ ] The Hub renders the artifact's `README.md` as the repo's front page.
- [ ] No SDK code path triggers `push_to_hub` automatically without an explicit caller invocation.

## Dependencies

- Depends on: [core](./core.md), [artifact-format](./artifact-format.md), [session-lifecycle](./session-lifecycle.md)
- Depended on by: [standalone-usage](./standalone-usage.md), [agent-loop-integration](./agent-loop-integration.md)

## Open questions

- Should artifacts also be loadable as `datasets.Dataset` directly (so a user can do `datasets.load_dataset(repo_id)` and get the items as a dataset)? README §9 flags this. v1 currently says no; revisit if there's strong demand.
- What's the default `working_dir` for `from_hub` when not supplied? Cross-listed with [[session-lifecycle]] open question.
- Should the SDK ship a `list_my_sessions(user_or_org)` discovery helper that queries the Hub for repos containing artifacts? Useful but expands surface.
- Should `push_to_hub` accept a `branch` kwarg for users who want to push to a non-main branch? Currently main-only; v1 keeps it small.
- How is a one-artifact-per-repo convention discoverable to a Hub UI user — a topic tag, a file marker, a README badge? Useful for the ecosystem but out of scope for the SDK itself.
- Should the SDK ship a CLI front-end (`hf-data push`, `hf-data pull`) for non-Python users? Cross-listed with [[standalone-usage]] open questions.
- For very large artifacts (large seed data, many events), are there Hub size limits to worry about? Not in v1 unless real users hit them.

## Out of scope

- A custom Hub repo type for sessions / artifacts.
- Loading artifacts as `datasets.Dataset` directly in v1.
- Auto-push, scheduled push, or push-on-completion-by-default.
- SDK-managed branches, tags, or releases.
- SDK-side access control beyond what the Hub provides.
- Cross-repo aggregations, multi-artifact rollups, or artifact discovery indexes.
- Mirroring artifacts to non-Hub stores (S3, GCS, etc.). Compose externally if needed.
- Real-time multi-process write coordination beyond the Hub's commit-level ordering.
- Importing artifacts from other annotation tools (Label Studio, Argilla) — the README mentions adapters as a v1 question; if shipped, they're separate recipes, not a hub-integration concern.
