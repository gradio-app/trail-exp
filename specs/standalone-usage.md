# Standalone Usage

## Summary
The non-agent UX commitment: a person with a Python file and no infrastructure should be able to define a schema, run their script, label something in their browser, and end up with an artifact on disk. No agent, no orchestration, no service to deploy. The standalone path is one of two first-class callers (the other being agents); per the README's design principles, docs lead with this case. This spec captures the experience commitment that ties together [[schema-definition]], [[session-lifecycle]], [[local-server-runtime]], [[artifact-format]], and [[hub-integration]] for a person sitting at a terminal or in a notebook with no agent in the loop.

## User-facing behavior

A user writes a Python file with a schema definition and a session construction, ending in `session.run()`:

```python
class GradedExample(BaseSchema):
    prompt: str
    response: str
    quality: Annotated[int, Score(1, 5)]
    notes: Annotated[str, Markdown]

session = LabelingSession(GradedExample, data=load_my_examples())
artifact = session.run()
```

They run the script. The browser opens to a local URL showing the rendered form. They label, fill in the score, write notes, click Done. The browser shows the completion confirmation. The script's `run()` returns the artifact and exits. The working directory contains the artifact files. The user does whatever they want with them next — read them, push them to the Hub via a follow-up call or another script, or leave them alone.

If the user presses Ctrl-C before completing — perhaps they got interrupted, perhaps they realized they wanted to fix the schema — the script exits cleanly. Their work is intact in the working directory because every edit was persisted as it happened. A one-line summary points to the working directory and tells them how to resume.

The same pattern works in a Jupyter cell: `session.run()` displays a clickable URL in the cell output, the user clicks it, labels in the opened tab, returns to the notebook to find the cell completed and the artifact returned.

## Behavioral requirements

1. **`session.run()` is the standalone one-liner.** It is a public method on the session that: starts the server (per [[local-server-runtime]]), opens the browser by default, blocks until the human signals completion via the UI's Done control (per [[session-lifecycle]] requirement 7), tears the server down cleanly, and returns the final artifact (per [[artifact-format]]).

2. **`run()` is library-call form, not framework form.** A user invokes it; it returns. It does not register signal handlers that change the global process state in surprising ways beyond what's required for graceful shutdown. It does not require a particular event loop, framework, or invocation context. It works inside `if __name__ == "__main__":` and inside notebooks identically.

3. **`run()` blocks the calling thread.** For a synchronous script, `run()` is a blocking call. For async callers, an async equivalent exists (e.g., `await session.arun()`); both share the same observable behavior. The spec commits to "blocks until completion or interruption"; the precise sync/async surface is a Python ergonomics question.

4. **Ctrl-C is a graceful shutdown.** A SIGINT during `run()` interrupts the wait, tears down the server cleanly, prints a one-line summary (working directory path, completion status, and a resume hint or push hint as appropriate), and returns. The artifact on disk reflects every acknowledged edit up to the interrupt; nothing is lost.

5. **Resume is a re-run.** A user who Ctrl-C'd an in-progress session can rerun their script — the same construction call against the same working directory resumes per [[session-lifecycle]] requirement 2. They pick up where they left off. No special `--resume` flag in v1.

6. **Browser opens by default.** `run()` uses [[local-server-runtime]]'s default `open_browser=True`. A flag (`run(open_browser=False)`) suppresses this for users who want to copy the URL manually.

7. **No implicit publish.** `run()` does not push to the Hub. Returning an artifact and printing a summary is the end of `run()`. If the user wants to publish, they call `artifact.push_to_hub(...)` (or `session.push_to_hub(...)`) themselves — explicit per [[core]] requirement 9.

8. **Notebook display uses the IPython display protocol.** When `run()` is called in a Jupyter / IPython context (detected by the standard mechanism), the URL is rendered as a clickable link in the cell output. No iframe is embedded in the cell; the user opens the URL in a tab. Once the human signals completion, the cell completes and `run()` returns the artifact.

9. **The summary message is informative and short.** On exit (whether graceful completion or Ctrl-C), a one-line message tells the user the working directory path, the completion status, and one next-step hint (resume command for in-progress, push command for completed). The message is human-readable; it is not parsed by callers.

10. **`run()` does not invent any session semantics.** Everything `run()` does is composable from the public lifecycle: it could be written in user code as `url = session.start(); await session.complete(); return session.artifact()`. The helper is for ergonomics; the lifecycle remains the contract.

11. **Standalone usage requires no Hub credentials.** Constructing, running, and obtaining an artifact involves no Hub interaction. The user never logs in, never sees an account prompt, never makes a network call. Hub interaction is opt-in via subsequent `push_to_hub`.

12. **The "single-file Python script" baseline holds.** A user can write a single `.py` file with a schema, data loading, session construction, and `session.run()`, and execute it with `python my_session.py` against a fresh Python install with the SDK as the only third-party dependency. No additional config files, environment variables, or auth setup is required to reach a labeling browser tab.

## External interface

Three pieces visible to a standalone user, in addition to everything else in the lifecycle:

- **`session.run(open_browser=True) → artifact`** — blocking; returns artifact on completion or interrupt.
- **`session.arun(open_browser=True) → awaitable[artifact]`** — async equivalent.
- **The summary message printed on exit** — human-readable, contains working directory, status, and one next-step hint.

The summary message is part of the public contract for standalone usage in the sense that users will see it; the exact wording is implementation-tunable but the content shape (working dir + status + hint) is committed.

## Edge cases & error behavior

- A `run()` in an environment with no available browser executes successfully: the server starts, the URL is printed, no browser opens (per [[local-server-runtime]] requirement 3), and `run()` continues to block.
- A `run()` in a notebook where IPython display isn't available falls back to printing the URL as plain text.
- A `run()` interrupted by SIGINT during a write-in-flight waits for the in-flight write to finish before exiting (so the artifact is consistent), then prints the summary.
- A `run()` whose construction has already resumed an in-progress session prints a summary at start indicating the session was resumed (so the user knows their previous work is loaded), then proceeds.
- A `run()` called on a session that is already completed (e.g., resumed from a completed working directory) returns the artifact immediately without re-serving.
- A second SIGINT during the graceful-shutdown phase escalates to immediate termination (the standard "press Ctrl-C twice to force quit" convention); the artifact is still consistent because writes are already persisted.
- `run()` raises an exception only for genuine errors (e.g., port allocation failure, unrecoverable construction error). Normal completion or Ctrl-C does not raise.
- A schema construction error in the user's script (e.g., an unknown type) raises before `run()` is reached; the script fails fast with a clear error.
- A `run()` in a script that was launched without a writable working directory errors at construction (per [[artifact-format]] Edge cases), before any UI is served.

## Acceptance criteria

- [ ] A single Python file with a schema, data, and `session.run()` produces a labeling UI in the browser when executed with `python <file>`.
- [ ] Pressing Done in the UI causes `run()` to return the artifact and the script to exit.
- [ ] Pressing Ctrl-C in the terminal during `run()` causes the script to exit cleanly with a summary; the working directory contains every acknowledged edit.
- [ ] Re-running the same script against the same working directory resumes the in-progress session and continues editing.
- [ ] Calling `session.run()` in a Jupyter cell renders the URL as a clickable link in the cell output.
- [ ] No SDK code path triggers a Hub network call from `run()`.
- [ ] No SDK code path requires environment variables, config files, or credentials for the standalone flow.
- [ ] The summary message printed on exit contains the working directory path, the completion status, and at least one next-step hint.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md), [session-lifecycle](./session-lifecycle.md), [local-server-runtime](./local-server-runtime.md), [artifact-format](./artifact-format.md)
- Related: [hub-integration](./hub-integration.md) (the explicit follow-up step a standalone user takes if they want to publish)

## Open questions

- Exact form of the async surface (`arun()` vs `run(blocking=False)` vs both). Python ergonomics decision.
- Should `run()` accept a `push_to_hub=True` shortcut to publish on completion? Currently no, to keep the implicit-publish prohibition crisp; revisit if real users keep writing the boilerplate.
- Whether to ship a CLI entry point (`hf-data run my_session.py`) in v1 — currently deferred to post-v1 per the question above; implications for discoverability and onboarding.
- The exact wording of the summary message — committed to content, not phrasing.
- Notebook detection mechanism: the standard "is_notebook" heuristic, or an explicit flag? Defaults to detection.
- Behavior under VS Code interactive Python contexts (which are notebook-like but not Jupyter): treat as notebook or as terminal? Likely notebook-ish; revisit.
- Whether `run()` should optionally return additional metadata (URL used, duration, event count) alongside the artifact. Currently artifact only.

## Out of scope

- A CLI entry point (`hf-data ...`) in v1.
- Inline iframes embedding the session UI in notebook output cells.
- A "label many sessions back-to-back" loop helper (compose with normal Python iteration).
- Auto-publish on completion.
- Background-mode `run()` that returns immediately and continues serving until completion (use `start()` + `complete()` directly for this case).
- A daemon mode that serves multiple sessions from one long-running process (out of scope per [[local-server-runtime]]).
- Auth-prompt UX on first publish (Hub credentials are the user's to manage).
- Exporting to non-Hub destinations from within `run()` (compose externally).
