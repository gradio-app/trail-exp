# Diff Reviewer

## Summary
A component for reviewing the difference between two values — text (including code as styled text) or structured JSON. The component computes the diff itself from a (before, after) pair and renders it side-by-side or unified, with the human able to toggle between the two layouts. Comments anchor to contiguous spans of the diff: typically a range of lines, but sub-line spans (a phrase within a line) are also supported. Comments use a schema-declared sub-schema. One diff per component instance; many diffs in a session use [[annotation-queue]].

## User-facing behavior

The human sees two values rendered as a diff. By default the layout matches what the schema declared (or side-by-side if unspecified); a control in the diff lets the human toggle to the other layout. For text content the diff is line-based and may include syntax highlighting if the schema marked the content as code. For JSON content the diff is structural — added, removed, and changed fields are highlighted at the level of fields and array elements, not at the level of serialized text lines.

The human can attach a comment to any region of the diff. They select a range of lines (or a phrase within a line) and the comment control becomes available. The selection is preserved with the comment so the same span can be re-highlighted on later visits. Multiple comments may anchor to overlapping or nested spans.

## Behavioral requirements

1. **A diff reviewer accepts a (before, after) pair.** The schema declares the two values; the reviewer computes the diff between them. The reviewer does not accept a pre-computed diff representation in v1.

2. **Content type is text or structured JSON.** v1 supports two diff modes, declared per instance via a schema marker: text diff (line-based, with optional syntax highlighting via a code language hint) and JSON diff (structural, per-field). Code is a styled subtype of text — same diff algorithm, different rendering hint.

3. **Both side-by-side and unified layouts are supported.** Side-by-side shows before and after in two columns with hunks aligned; unified shows the diff in one column with insert/delete/context markers.

4. **The user can toggle layout.** A control in the diff switches between side-by-side and unified. The schema may declare a default; the user's choice during the session overrides the default and persists for the duration of the session (and is recorded in state for reload-time restoration).

5. **JSON diff is structural, not text-of-JSON.** A change inside a deeply nested object renders as a change at that field's path, not as a serialized line difference. Adding or removing array elements is a position-aware change, not a wholesale reordering.

6. **Comments anchor to contiguous spans.** Each comment records the side it anchors to (`before`, `after`, or `both`), the span anchor, and the comment payload. The anchor's on-disk shape follows [[component-library-core]]'s *Anchor encoding*: in text mode, code-point offsets into the chosen side's source string; in JSON mode, a JSON Pointer (optionally with sub-string offsets if it lands on a string). `both` is reserved for line ranges on lines unchanged between sides and does not accept sub-line offsets.

7. **Both line-range and sub-line span anchors are supported in text mode.** A comment may cover one or more whole lines (the usual code-review case) or a contiguous region within a single line (a phrase). Both are the same encoding — code-point offset ranges — and the renderer infers "this range covers N whole lines" from the offsets.

8. **Comment payload is a schema-declared sub-schema.** The session schema declares the comment shape — free text, a category enum + text, structured fields, whatever the workflow needs. Same flexibility as [[pairwise-comparator]] rationale and [[trajectory-viewer]] annotations. The SDK ships templates including a "code review" template (a category enum + free text) for the easy path.

9. **Multiple comments per region are allowed.** Two comments may anchor to overlapping or nested spans. Display keeps each comment discoverable.

10. **An empty diff renders as 'no changes.'** If before and after are equal, the reviewer renders a clear empty-diff state; comments are still attachable to the (single, identical) content. The schema may declare whether an empty diff is an error condition or a valid state to evaluate.

11. **State shape mirrors observable structure.** State produced by the reviewer contains the before and after values verbatim, the user's chosen layout, and a list of comments each with side, span anchor, and payload.

12. **Comment-as-suggested-change is not a separate concept here.** Edit-as-annotation overlays (the trajectory-viewer concept) are not part of v1 diff-reviewer. Comments here are evaluative, not corrective. (Suggested edits in a code-review style are an open question; see below.)

## Edge cases & error behavior

- Identical before and after produce an empty-diff render with no hunks; comments may still attach to the unchanged content.
- A before or after value that is null/missing renders the present side as fully added or fully removed.
- A JSON value that is malformed (e.g., supplied as a string that doesn't parse) falls back to text diff with a "JSON not parseable" indicator.
- Very large diffs (tens of thousands of lines) remain navigable; virtualization is permitted but not specified. Scroll position is preserved when toggling layout.
- A span anchor that becomes invalid (e.g., the underlying content shifted in a way that broke the encoding) renders as an unanchored comment with a clear "anchor lost" indicator.
- A comment anchored to "both sides" (a line that exists unchanged in both) renders consistently in both layouts.
- Switching the layout mid-session preserves all comments and their anchors.

## Acceptance criteria

- [ ] A text diff with mixed insertions, deletions, and modifications renders correctly in both side-by-side and unified layouts.
- [ ] A JSON diff with a changed nested field highlights the change at the field's path, not as a wholesale text replacement.
- [ ] Toggling the layout mid-session does not lose comments or anchors.
- [ ] Selecting a line range and attaching a comment produces a comment anchored to that range; reloading the artifact restores the same highlighted range.
- [ ] Selecting a phrase within a single line and attaching a comment produces a sub-line-spanned comment; reloading restores the same highlight.
- [ ] Multiple comments on overlapping regions are all preserved and discoverable.
- [ ] An empty diff renders the empty-diff state and does not error.
- [ ] An unfilled required comment (if the schema declares any required) blocks completion and is named in the validation summary.
- [ ] State returned by `session.read()` contains before, after, layout choice, and all comments with their anchors and payloads.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md), [session-lifecycle](./session-lifecycle.md), [component-library-core](./component-library-core.md)
- Frequently composed with: [annotation-queue](./annotation-queue.md) (for many diffs in one session)
- Related: [trajectory-viewer](./trajectory-viewer.md) and [pairwise-comparator](./pairwise-comparator.md) also use span-anchored notes; the concept is being promoted into [[component-library-core]] after this spec.

## Open questions

- What's the diff algorithm's behavior on whitespace-only changes — show or hide? Likely user-toggleable; not specified in v1.
- Should the reviewer support suggested-edit-as-comment (the trajectory-viewer 'edit annotation' overlay concept)? Useful for code review but adds a separate state channel; not in v1 unless real users want it immediately.
- What's the canonical syntax-highlighting library / language list for code-mode text? Implementation choice.
- For JSON diff, how are array reorderings handled — as add+remove pairs, as moves, or with a configurable strategy? v1 likely treats them as add+remove; revisit if needed.
- Is there a notion of marking a hunk "approved" or "needs work" beyond just commenting? Not in v1.
- Maximum diff size before a "diff too large to render fully" cutoff is shown? Not specified.

## Out of scope

- Three-way diffs (only before/after in v1).
- Computing diffs in the browser from streamed input.
- Editing either side (the reviewer is read-only on content).
- Suggested-change overlays as a first-class concept.
- Cross-file diffs / diffs of multiple file pairs in one component (use [[annotation-queue]]).
- Image diffs, binary diffs, video diffs (deferred along with file upload per [[component-library-core]]).
- Real-time co-review by multiple humans (covered by [[core]] requirement 3).
