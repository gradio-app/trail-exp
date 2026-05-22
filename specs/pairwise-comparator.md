# Pairwise Comparator

## Summary
A component for grading a single (A, B) comparison: which one the human prefers and why. The schema author chooses a preference vocabulary from a small fixed set (A/B, A/B/tie, A/B/tie/both-bad) and declares a rationale sub-schema in whatever shape the workflow needs (free text, structured failure-mode multi-select, both). The human may also highlight regions within A or B and attach span-anchored notes — useful for "B fails here specifically." Multiple pairs in one session are handled by wrapping this component in an [[annotation-queue]]; the comparator itself handles exactly one pair.

## User-facing behavior

The human sees A and B presented side by side (or stacked on narrow viewports). Above or beside them, a preference control offers the choices the schema declared (e.g., three buttons for A/B/tie). Below, the rationale sub-schema renders as its declared form — a text field, a multi-select of failure modes, a category dropdown plus notes, whatever the author specified.

The human picks a preference. They fill in (or skip, if optional) the rationale. They may also select a region within A or B and attach a span-anchored note explaining what they noticed. Spans render as highlighted regions; clicking a highlight surfaces its note. The same span may carry multiple notes from successive selections.

When the human is done with this comparison, they either move on to the next item (if the comparator is inside an [[annotation-queue]]) or activate the session-level Done control (if the comparator is the only component in the session).

## Behavioral requirements

1. **One pair per instance.** A pairwise comparator handles exactly one (A, B). Sessions with many pairs use this component inside an [[annotation-queue]]; the queue paginates, the comparator compares.

2. **A and B are rendered using their sub-schemas.** The schema declares the type of A and the type of B; whichever components those types resolve to (text, markdown, code, structured object, etc.) render A and B. v1 expects A and B to be the same type, but the spec does not require it — different types render with their respective default components.

3. **The preference vocabulary is one of a fixed set, declared via the schema.** v1 supports: `A | B`, `A | B | tie`, `A | B | tie | both-bad`. The schema author chooses one via a marker on the preference field. The control rendered (two buttons, three buttons, four buttons) follows the declared vocabulary.

4. **The preference field has a single chosen value.** The human chooses exactly one option from the declared vocabulary. v1 does not support partial preferences (e.g., "60% A").

5. **Rationale is a schema-declared sub-schema.** The schema author declares whatever rationale shape suits the workflow. The comparator renders the rationale sub-schema beneath the preference. v1 places no constraint on the rationale's contents beyond what [[schema-definition]] permits.

6. **Span-anchored notes are supported on A and on B.** The human can select a contiguous region within A's content or B's content and attach a note. Each note records (a) which side it anchors to (A or B), (b) the span anchor within that side's content, and (c) the note payload. The note payload uses the schema-declared rationale sub-schema, the same shape used for the pair-level rationale. v1 does not allow a different sub-schema for span notes.

7. **Span anchors are durable across reads.** Reloading the artifact restores the exact highlighted regions. The anchor's on-disk shape follows the encoding in [[component-library-core]]'s *Anchor encoding* section: the target is the side (`A` or `B`); the region is code-point offsets when A/B is a text/markdown/code/rationale leaf, or a JSON Pointer (optionally with sub-string offsets) when A/B is a structured sub-schema.

8. **Multiple span notes on overlapping regions are allowed.** The component renders overlaps in a way that keeps each note discoverable.

9. **Span notes are optional and unbounded.** The schema does not declare a fixed number of span notes; zero is permitted, many are permitted. Span notes never gate completion.

10. **Required preference and required rationale gate completion.** The schema may declare the preference field required (typical) and may declare the rationale required (less typical). Required-and-missing fields surface in the validation summary on completion attempts, per the standard flow.

11. **State shape mirrors observable structure.** The state produced by the comparator includes: the preference choice, the rationale sub-schema state, and a list of span notes each with (side, span anchor, note payload). The component does not invent additional state.

12. **Identical content on both sides is permitted.** A and B are not required to differ. The comparator does not detect or warn on identical inputs.

## Edge cases & error behavior

- A schema declaring a preference vocabulary outside the v1 fixed set is a schema construction error (per [[schema-definition]] requirement 11 / Edge cases).
- A schema declaring A and B as types the SDK cannot render (e.g., a binary file with no associated component) is a schema construction error.
- A pair where A or B is empty/null content is permitted; the side renders an empty placeholder. The human may still pick a preference and add span notes only on the non-empty side.
- A span anchor within A (or B) that becomes invalid for any reason renders as an unanchored note attached to the side, with a clear "anchor lost" indicator.
- A pair with very long content (e.g., A and B are each multi-page markdown) remains usable; layout switches from side-by-side to stacked at narrow viewport widths. The exact threshold is not specified in v1.
- Switching the preference choice does not clear the rationale or span notes; they persist across preference changes.
- A schema declaring rationale as required but the human fills only a span note (no pair-level rationale) is invalid — pair-level rationale is its own field, distinct from span notes; span notes do not satisfy a required pair-level rationale.

## Acceptance criteria

- [ ] A comparator with `A | B | tie` renders three preference buttons; one with `A | B | tie | both-bad` renders four.
- [ ] Selecting a preference and then changing it leaves the rationale and span notes intact.
- [ ] The rationale renders as whatever the schema-declared rationale sub-schema dictates; e.g., a multi-select renders as a multi-select.
- [ ] Selecting a region within A and attaching a note creates a span note anchored to A; the same is possible on B.
- [ ] Reloading the artifact re-renders span highlights at the same regions.
- [ ] Multiple span notes on overlapping regions in the same side are all preserved and discoverable.
- [ ] An unfilled required preference blocks completion and is named in the validation summary.
- [ ] A pair with empty A and non-empty B is renderable; the human can attach span notes to B and pick a preference.
- [ ] State returned by `session.read()` includes the preference, the full rationale sub-schema state, and every span note with its side and anchor.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md), [session-lifecycle](./session-lifecycle.md), [component-library-core](./component-library-core.md)
- Frequently composed with: [annotation-queue](./annotation-queue.md) (for many pairs in one session)
- Related: [trajectory-viewer](./trajectory-viewer.md) and [diff-reviewer](./diff-reviewer.md) also use span-anchored notes; the concept is a candidate to promote into [[component-library-core]] after diff-reviewer is spec'd.

## Open questions

- Should A and B be required to be the same type in v1? Currently permissive; revisit if mixed types confuse users.
- Is there a canonical layout for the preference control (above the pair vs between A and B vs below)? Spec stays neutral; default chosen during implementation.
- Is there an "abstain" option distinct from "tie" — i.e., "I cannot evaluate this pair"? Not in v1's preference vocabularies; could be added.
- Maximum allowed span notes per side? Currently unbounded.

## Out of scope

- Multiple pairs in one comparator instance (use [[annotation-queue]]).
- Partial / probabilistic preferences (e.g., "70% A").
- Side-by-side diffs of A vs B (use [[diff-reviewer]] for that).
- Auto-detection of differences between A and B.
- Hiding / collapsing one side after a preference is chosen.
- Per-span-note variation in payload shape (all span notes use the same rationale sub-schema).
- Comparing more than two items (no triadic, no N-way comparison in v1).
