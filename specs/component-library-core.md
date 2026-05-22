# Component Library Core

## Summary
The contract every component in the library implements. A component is a self-contained unit that consumes a schema shape, renders a UI for it, and produces state conforming to that same shape. Leaf inputs (text, slider, score, etc.) and composite components (rubric grid, trajectory viewer, etc.) implement the same contract — leaf components consume primitive types, composites consume sub-schemas. The schema layer owns validation; components render validation state. The set of components is curated and closed in v1; the contract is what a future extension model would be built on. This spec is the shared ground every concrete component spec ([[rubric-grid]], [[trajectory-viewer]], [[pairwise-comparator]], [[schema-prober]], [[diff-reviewer]], [[annotation-queue]]) builds on.

## User-facing behavior

To a schema author, choosing a component is the act of attaching a marker. A `str` field with no marker renders as a default text input; the same `str` field marked as `Markdown` renders as a markdown editor. A list of a sub-schema with no marker renders as a stacked repeating form; the same list marked as `Queue` renders as the [[annotation-queue]] component. The rendered region appears wherever the field appears in the form's layout, and behaves the same way regardless of where it's nested.

To the human filling out the form, a component is a region of the page that responds to interaction and shows the validity of what's been entered. Invalid fields are flagged with the same kind of indicator regardless of which component is rendering them — a leaf text input, a rubric cell, and a pairwise comparator all signal invalidity in a recognizable way.

## Behavioral requirements

1. **A component declares the schema shape it accepts.** Each component is associated with one or more recognized schema shapes (e.g., "a `Literal` of strings," "a list of pair sub-schemas with rationale fields," "any sub-schema"). The SDK refuses to render a component against an incompatible shape.

2. **A component produces state of the same shape it consumes.** A component that consumes a list of pairs produces a list of pairs with values filled in. State produced by a component always validates against the schema it consumes (modulo missing/required fields the user has not yet supplied).

3. **A component occupies a rendered region.** Each component renders into a contiguous region of the page determined by where its field appears in the form. Components do not render content outside their region. Two components do not overlap.

4. **Leaf inputs and composite components implement the same contract.** A text input, a numeric slider, a score widget, a rubric grid, and a trajectory viewer are all components by the same definition: schema-shape in, state-shape out, rendered region. There is no separate "primitive widget" concept. Leaf components consume primitive types (`str`, `int`, `bool`, `Literal`, etc.); composite components consume sub-schemas.

5. **Configuration flows through markers, not a separate channel.** Anything a component needs to know about how to render itself for a particular field is declared via the curated marker vocabulary on that field. Components do not accept ad-hoc per-instance configuration arguments outside of what markers express. (See [[schema-definition]] requirement 3.)

6. **The schema layer owns validation.** A component does not define what is valid; the schema and its markers do. The validation engine evaluates each field and provides each component with the validity status of its fields. Components render that status; they do not invent additional validation rules.

7. **Validation indicators are visually consistent across components, and pair with an explanation.** A field flagged invalid renders with a recognizable indicator (an inline error region, a coloured border, an icon — the exact form is a styling concern but the recognizability is a behavioral one) regardless of which component renders the field. The indicator is accompanied by the field-local explanation produced by the validation engine ([[schema-definition]] requirement 6); a component shows the indicator and the explanation together, not the indicator alone. A user familiar with one component recognizes invalidity in another.

8. **Unset, filled, and invalid are visually distinct field states.** Every field rendered by a component distinguishes three states by sight: unset (no value supplied, including an optional field left as `None`), filled (a value the validation engine accepts), and invalid (a value the validation engine has flagged). The three treatments are not interchangeable; a user does not mistake an unset field for an invalid one or vice versa. Composite components apply this distinction at every cell, slot, or sub-field they expose.

9. **Rendered output is a pure function of current session state.** A component's rendered output reflects the session state it observes; components do not hold an internal cache that can drift from that state. Edits made through the component's region propagate to the rendered UI immediately. (Per [[core]] requirement 4, the human acting through this component is the only writer to session state after `start()`; the requirement is stated in pure-function form so it remains correct if that constraint is ever relaxed.)

10. **A component's rendered output is observable identically by every visitor.** Two browsers visiting the same session URL see the same component output for the same state. (Concurrent edits are undefined per [[core]] requirement 3, so "the same state" is the operative qualifier.)

11. **The v1 component set is closed.** v1 ships exactly the components in the marker → component map below — the leaf inputs and the composites specified in [[rubric-grid]], [[trajectory-viewer]], [[pairwise-comparator]], [[schema-prober]], [[diff-reviewer]], and [[annotation-queue]]. The map is authoritative: a placement not in it is a schema construction error. Adding a new component requires a change to the SDK; there is no third-party extension surface in v1.

12. **Accessibility targets WCAG AA.** Every v1 component is built against WCAG AA (keyboard navigation, focus management, ARIA roles, color-contrast). Reaching full AA is not a release gate for v1; documented gaps per component are acceptable. Each concrete component spec lists known gaps in its own Edge cases section.

13. **A component is a single conceptual unit at the contribution level.** Adding or modifying a component should be a self-contained change to the SDK, not a cross-cutting one. (This is a contribution principle the spec asserts; the implementation choices that enable it are out of scope for the spec.)

14. **Components may opt into span-anchored notes.** A component whose rendered content has internal structure the human can address (text content, code, a diff, a step's content, A or B in a pairwise) may opt into supporting span-anchored notes. The shared contract is described in the next section. v1 components that use it: [[trajectory-viewer]], [[pairwise-comparator]], [[diff-reviewer]]. Components that do not: [[rubric-grid]], [[schema-prober]], [[annotation-queue]].

## Span-anchored notes (shared contract)

Several v1 components let the human attach notes to contiguous regions within the component's content. The exact content varies by component — a step's body in [[trajectory-viewer]], A or B in [[pairwise-comparator]], a line range or sub-line range in [[diff-reviewer]] — but the shared properties are:

1. **A span anchor names a contiguous region of some content within the component.** The component owns what "content" means for it; the anchor's on-disk shape follows *Anchor encoding* below and is deterministic and stable across reads.
2. **The anchor is durable.** Reloading the artifact re-renders the highlighted region identically. If the underlying content has shifted in a way that breaks the anchor, the note renders as unanchored with a clear "anchor lost" indicator rather than disappearing.
3. **The note's payload is a schema-declared sub-schema.** The session schema declares the note shape once; every span note in that component uses that shape. A component may share a single sub-schema between span notes and a component-level note slot (e.g., the rationale field on a [[pairwise-comparator]] is the same shape as a span note on A or B), or declare them separately.
4. **Multiple notes per region are allowed.** Two notes may anchor to overlapping or nested spans. The component renders overlaps so each note remains discoverable.
5. **Span notes are optional and unbounded by default.** Required span notes are not a v1 concept; required-ness applies to component-level slots (e.g., the per-step annotation in [[trajectory-viewer]]) but not to span notes.
6. **Selection-driven creation.** The human creates a span note by selecting a region within content and committing the selection; releasing without committing leaves no anchor.

### Anchor encoding

A span anchor is a record with two parts: a **target** that names *which* content the anchor lives in, and an **encoding** that names a region within that content. Targets are component-specific; encodings are shared and depend on the content kind.

**Target** is supplied by the component:

- [[trajectory-viewer]] — the index of the step within the trajectory.
- [[pairwise-comparator]] — the side (`A` or `B`).
- [[diff-reviewer]] — the side (`before`, `after`, or `both` for a line range on lines unchanged between sides; `both` is line-range-only and rejects sub-line offsets).

**Encoding by content kind:**

| Content kind | Form | Region representation |
|---|---|---|
| Plain text (`Text`, `Rationale`) | `offsets` | `(start, end)` code-point indices into the source string, half-open |
| Markdown (`Markdown`, or trajectory step `content` rendered as markdown) | `offsets` | `(start, end)` code-point indices into the markdown source. Highlights on the rendered output are computed from source offsets at render time; the artifact records source offsets only. |
| Code (`Code`) | `offsets` | `(start, end)` code-point indices into the source string. Line/column displays are derived from the offset pair. |
| Structured JSON ([[diff-reviewer]] JSON mode, and any future structured content) | `path` | A JSON Pointer (RFC 6901) naming a single value within the structured content. If the named value is a string, the anchor may additionally carry `(start, end)` code-point offsets into that string. |

Four properties of this encoding are observable contracts, not implementation choices — two implementations that disagree on any of them produce non-portable artifacts:

- **Offsets are code-point indices**, not bytes and not UTF-16 units. Python and JS sides converge on code-point counts at the boundary.
- **Ranges are half-open.** `(0, 5)` covers five code points.
- **Zero-width anchors are not valid.** A commit where `start == end` is rejected; the human must select at least one code point. (Releasing without selecting leaves no anchor per shared contract item 6; the zero-width rule is the analogue at commit time.)
- **Single-target anchors only in v1.** An anchor names exactly one target (one step, one side, one JSON-pointer location). A region that crosses targets is expressed as multiple notes, not one note with a compound anchor.

"Anchor lost" (shared contract item 2) is triggered when an `offsets` range falls outside the current bounds of its target content, or when a `path` does not resolve. In v1 this is only reachable across SDK versions, since in-session content is read-only per the components' own specs.

## Marker → component map (v1)

The complete authoritative v1 mapping from (schema shape, selector marker) to component. A placement not in this map is a schema construction error (per [[schema-definition]] requirement 11 / Edge cases).

**Leaf components** consume a primitive type. A primitive type without a marker uses its default leaf component; a selector marker may swap the default for another leaf component.

| Type | Selector marker | Component | Marker parameters |
|---|---|---|---|
| `str` | — *(default)* | Text (single-line) | — |
| `str` | `Markdown` | Markdown (multi-line, rendered preview) | — |
| `str` | `Code` | Code (monospaced) | optional `language` hint |
| `str` | `Rationale` | Free-text rationale (visually distinct multi-line) | — |
| `int`, `float` | — *(default)* | Numeric | — |
| `int`, `float` | `Slider` | Slider | `min`, `max`, optional `step` |
| `int` | `Score` | Score | `min`, `max`, optional `display` ∈ {`stars`, `dots`, `numeric`} |
| `bool` | — *(default)* | Boolean | — |
| `Literal[...]` | — *(default)* | Single-select | — |
| `list[Literal[...]]` | — *(default)* | Multi-select | — |
| file primitive | `File` | File upload | included in v1 iff [[artifact-format]] resolves upload durability; otherwise deferred to v2 |

**Composite components** consume a sub-schema or a list of sub-schemas. A sub-schema without a composite-selector marker renders as a nested or repeating form by default. Each composite imposes its own constraints on the sub-schema's fields (e.g., `RubricGrid` requires items × criteria, `Pairwise` requires A and B fields); those constraints are owned by each composite's spec.

| Shape | Selector marker | Component | Constraint owner |
|---|---|---|---|
| sub-schema | — *(default)* | nested form (stacked) | — |
| `list[<sub-schema>]` | — *(default)* | repeating form (stacked) | — |
| `list[<sub-schema>]` | `Queue` | annotation-queue | [[annotation-queue]] |
| sub-schema | `RubricGrid` | rubric-grid | [[rubric-grid]] |
| sub-schema | `Trajectory` | trajectory-viewer | [[trajectory-viewer]] |
| sub-schema | `Pairwise` | pairwise-comparator | [[pairwise-comparator]] |
| sub-schema | `SchemaProber` | schema-prober | [[schema-prober]] |
| sub-schema | `DiffReview` | diff-reviewer | [[diff-reviewer]] |

The markers in the two tables above are the SDK's complete v1 *component-selection* vocabulary. Markers that attach UI metadata (label, help text, ordering hint) or validation constraints (numeric range, string pattern, length) do not select components; they are enumerated in [[schema-definition]]'s marker vocabulary.

## External interface

The contract is internal between the SDK and its components, not an external API for third-party consumers (third-party components are out of scope in v1). The contract is documented here so that the concrete component specs can refer to "the component contract" as a shared term without restating it.

## Edge cases & error behavior

- A schema that attempts to use a component against a shape the component does not declare is a schema construction error, surfaced before the session starts (per [[schema-definition]] requirement 11 / Edge cases). Sessions never start with an incompatible component placement.
- A component rendered with the human's in-flight invalid input shows the invalid value and the validity indicator simultaneously; it does not revert the input or hide the value.
- A component whose region is too small for its content (e.g., narrow viewport) is responsible for remaining usable; the spec does not prescribe how but does require that no component becomes unusable below a documented minimum width.
- A component receiving rapid-fire edits coalesces internally as needed; downstream observers (`session.read()`, `session.diff()`) only need to see the post-coalesce state, not every intermediate keystroke.

## Acceptance criteria

- [ ] Every v1 component renders for at least one schema shape and produces state conforming to that shape.
- [ ] Every component placement (type + optional selector marker) appearing in a working session matches a row in the marker → component map; a placement not in the map is rejected at schema construction.
- [ ] A schema swapping a default text input for a markdown editor (by adding a marker) changes only that field's rendered region.
- [ ] An invalid value flagged by the validation engine surfaces a visually consistent indicator *and* the engine's field-local explanation across all components in a session.
- [ ] An unset field (optional `None`), a filled valid field, and a flagged invalid field are visually distinguishable to a user comparing them in the same render — for leaf components and at every cell/slot/sub-field exposed by composites.
- [ ] No component in v1 requires per-instance configuration outside of marker-supplied parameters.
- [ ] Two browsers visiting the same session at the same state observe the same rendered output for every component.
- [ ] Each leaf input listed above is implemented and used in at least one of the concrete component specs or in a test schema.
- [ ] Each v1 composite component documents its known accessibility gaps (or affirms there are none) in its own spec.
- [ ] A span anchor committed in a session re-renders the same highlighted region after the artifact is reloaded — for each of the four content kinds in the anchor-encoding table. An anchor whose region no longer resolves renders with the "anchor lost" indicator.
- [ ] A commit attempting a zero-width selection (`start == end`) is rejected; no anchor is recorded.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md), [session-lifecycle](./session-lifecycle.md)
- Depended on by: [rubric-grid](./rubric-grid.md), [trajectory-viewer](./trajectory-viewer.md), [pairwise-comparator](./pairwise-comparator.md), [schema-prober](./schema-prober.md), [diff-reviewer](./diff-reviewer.md), [annotation-queue](./annotation-queue.md)

## Open questions

- Is `File upload` in v1 or v2? Decision depends on how uploads interact with the working-directory durability model and Hub artifact size limits.
- What's the documented minimum width below which a component is allowed to degrade?
- Is there a notion of "compact" vs "full" rendering modes (e.g., a rubric grid in a queue item should look smaller), or is responsive sizing alone sufficient?
- How is the visual style of validity indicators specified — as a styling token system, or as a pixel-level style guide?
- The component-selector subset of the marker vocabulary is enumerated in this spec's marker → component map. The remaining marker categories — UI metadata (label, help text, ordering hint) and validation constraints (numeric range, string pattern, length) — are still open in [[schema-definition]]. Confirm during their resolution that no concrete component needs a knob those categories don't already supply.

## Out of scope

- Third-party / user-defined components.
- Plugin loading at runtime (the v1 component set is compiled into the SDK).
- Cross-component communication (e.g., a rubric grid reacting to a pairwise comparator's value). All cross-field reactivity goes through the schema/state, not component-to-component channels.
- Components that emit side effects outside their rendered region (modals, global toasts, browser notifications). The session shell owns global UI surfaces; components do not.
- Themeable / user-styleable components. v1 ships one visual style.
- Internationalization beyond what the schema author explicitly provides as text.
