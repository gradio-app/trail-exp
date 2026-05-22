# Trajectory Viewer

## Summary
A component for reviewing and annotating an agent's run. The agent's trajectory — a sequence of steps each containing role, content, optional tool calls, and optional observations — is rendered in order with the original data preserved verbatim. The human attaches annotations at three scopes: per-trajectory (the whole run), per-step (a single step), and per-span (a contiguous region within a step's content). The human may also propose edits to step content; edits are recorded as a separate "edit annotation" overlay rather than mutating the original, so the original trajectory and the human's revision are both preserved in the artifact. This is the component for trajectory annotation in RL post-training, agent-failure-mode review, and trajectory-quality grading.

## User-facing behavior

The human sees the agent's steps rendered in order. Each step shows its role (assistant, tool, user, system), its content, and any tool calls and observations attached to it. Recognized canonical fields are rendered with appropriate styling — assistant messages as markdown, tool calls as structured invocations, observations as their natural form. Any additional fields the trajectory data carries are rendered generically alongside.

The human can:

- Attach an annotation to the whole trajectory via a control at the top or bottom of the view.
- Attach an annotation to a single step via a per-step affordance.
- Select a contiguous range within a step's content and attach an annotation anchored to that span. The selection is preserved with the annotation so the same span can be re-highlighted later.
- Propose an edit to a step's content. The edit appears alongside the original (not in place) — the original remains visible, and the proposed revision is shown as an overlay. Edits at the span level (revising a phrase) and the step level (revising the whole content) are both supported.

The trajectory itself is read-only with respect to its source data. No interaction in the UI removes a step, reorders steps, or replaces the original step content. Edits are always additive overlays.

## Behavioral requirements

1. **A trajectory is an ordered sequence of steps.** Order is preserved exactly as supplied. No step is added, removed, or reordered by the human.

2. **A step has a canonical recognized shape with a pass-through fallback.** v1 recognizes: `role` (one of: assistant, tool, user, system, or other strings rendered generically), `content` (text/markdown), `tool_calls` (list of structured invocations with name + arguments), `observation` (the result returned by a tool). Recognized fields render with type-aware affordances. Any additional field on a step is rendered generically (label + value) without special treatment.

3. **A step's source data is preserved verbatim in state and artifact.** Whatever the trajectory was when supplied at session construction is what the artifact records. The viewer does not normalize, reformat, or strip fields.

4. **Annotations exist at three scopes.** The session schema declares one annotation sub-schema. That sub-schema is instantiable at three scopes: per-trajectory (zero or one instance for the whole run), per-step (zero or one per step), per-span (zero or more per step, each anchored to a contiguous region of the step's content).

5. **Per-span annotations carry an anchor.** Each per-span annotation records the step it belongs to and the contiguous region within that step's content it covers. The anchor is durable — re-rendering the trajectory restores the highlighted region; loading the artifact later restores it identically. The anchor's on-disk shape follows the encoding in [[component-library-core]]'s *Anchor encoding* section: the target is the step index; the region is code-point offsets into the step's `content` source string.

6. **All scopes use the same annotation sub-schema.** The schema author declares one annotation shape (e.g., a category enum + free text + a score). Per-trajectory, per-step, and per-span annotations all conform to that shape. v1 does not allow different annotation shapes per scope.

7. **Edits are recorded as 'edit annotations' over original content.** When the human proposes an edit to a step's content (whole-step or span), the edit is stored as a separate state entry that records (a) the original content (or the original span text), (b) the proposed replacement, and (c) the anchor (whole step or span). The original step's content is not modified. State and artifact preserve both the original and the edits.

8. **An edit is itself an annotation in shape.** An edit annotation is identifiable in state as an edit (it carries a proposed-replacement field), distinguishing it from a regular annotation (which carries the schema-declared sub-schema). Both kinds coexist on the same step or span.

9. **Annotations are required-or-optional per the schema.** The schema may declare a scope as required (e.g., "every trajectory must have a per-trajectory annotation") or as optional (per-step and per-span annotations are optional unless otherwise declared). Required annotations gate completion via the standard validation flow.

10. **Re-anchoring a span on already-annotated content is allowed.** Multiple per-span annotations can anchor to overlapping regions within the same step. The viewer renders overlapping regions in a way that keeps each annotation discoverable.

11. **Rendering responds to selection.** When the user selects a region within a step's content, the per-span annotation control becomes available. Releasing the selection without committing leaves no anchor. Committing creates a per-span annotation slot with the anchor recorded.

12. **The viewer is responsive to long trajectories.** A trajectory with hundreds of steps remains usable. Steps may be collapsed or virtualized; the spec does not prescribe how but does require that locating a step by index, by an existing annotation, or by content remains possible.

## State shape

The state produced by the viewer separates source from annotation, conceptually:

- The original trajectory (verbatim, never mutated).
- A list of annotations, each carrying: scope (`trajectory` | `step` | `span`), step index (for `step` and `span`), span anchor (for `span`), and either the schema-declared annotation payload OR an edit-annotation payload (original text + proposed replacement).

The exact serialized representation is owned by [[artifact-format]]; this spec names what the artifact must let a downstream reader reconstruct.

## Edge cases & error behavior

- A trajectory supplied as an empty list is permitted. The viewer renders an empty placeholder; per-trajectory annotation is still available; per-step and per-span are inert.
- A step missing the `role` field is rendered with role "unknown" and a generic visual treatment. No error.
- A span anchor that becomes invalid (e.g., the underlying content was somehow truncated — should not happen in v1 since trajectories are read-only, but can happen across loads of artifacts written by future versions) renders as an unanchored annotation attached to the step, with a clear "anchor lost" indicator.
- Two browsers selecting different regions in the same step do not interfere within a single browser; concurrent humans are undefined per [[core]].
- Edit annotations on overlapping spans within the same step are permitted; the artifact preserves all of them in order of creation.
- A `tool_calls` field that is malformed (not a list of name+arguments shapes) is rendered generically (pass-through), not as a structured tool-call display.
- A trajectory with more steps than the viewer can comfortably render at once is virtualized; annotations on off-screen steps are still navigable via a step list / outline.

## Acceptance criteria

- [ ] A trajectory of mixed canonical-shape and unknown-field steps renders the canonical fields specially and the unknown fields generically, in order, without errors.
- [ ] The original trajectory data, after a session is completed and reloaded, is byte-equivalent (modulo serialization) to what was supplied at construction.
- [ ] Selecting a phrase within a step's content and attaching an annotation produces a per-span annotation; reloading the artifact re-renders the same highlight.
- [ ] A per-trajectory annotation, a per-step annotation, and a per-span annotation can coexist on the same trajectory and same step.
- [ ] Proposing an edit to a step's content does not change the original step content in state or artifact; the edit is recoverable as a separate annotation entry.
- [ ] An edit annotation on a span and a regular annotation on the same span coexist.
- [ ] A required per-trajectory annotation that has not been provided blocks completion and is named in the validation summary.
- [ ] A trajectory with hundreds of steps renders without breaking; locating a step by index or by an existing annotation is possible.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md), [session-lifecycle](./session-lifecycle.md), [component-library-core](./component-library-core.md)
- Related: [diff-reviewer](./diff-reviewer.md) and possibly [pairwise-comparator](./pairwise-comparator.md) may want similar span-anchoring; if so, the concept is a candidate to promote into [[component-library-core]].

## Open questions

- For canonical step shape recognition, should `role` values outside the recognized set (assistant/tool/user/system) trigger generic rendering of the whole step, or only generic rendering of the role label?
- How are trajectories from different agent frameworks normalized into the canonical shape? v1 likely supplies a small recipe; the spec does not commit to first-party converters.
- Is there an "edit-only" rendering mode that hides original content where edits exist (for clean review of the proposed revision)? Or does the viewer always show both?
- Pagination/virtualization threshold and behavior is not specified; "remains usable for hundreds of steps" is the baseline.
- For per-span annotations, is the maximum number per step bounded?

## Out of scope

- Removing, reordering, or splitting steps in the trajectory.
- Replaying the trajectory (executing the agent steps live).
- Tool-call results being recomputed in the viewer.
- Multi-step "macro" annotations spanning ranges of steps (decided per the question that span annotation is within-step only in v1; revisit if real users want it).
- Diff visualization between the original and the edit annotation (the edit is visible as an overlay; a true side-by-side diff is what [[diff-reviewer]] is for).
- Per-scope annotation sub-schema variation (different shape for trajectory vs step vs span). All scopes share one shape in v1.
- Live agent integration (the viewer renders supplied data; it does not connect to a running agent).
