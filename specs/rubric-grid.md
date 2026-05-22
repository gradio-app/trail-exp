# Rubric Grid

## Summary
A grid component for grading a set of items against a set of criteria. Each item is a row, each criterion is a column, each cell is the score (and optional rationale) for that (item, criterion) intersection. Criteria are fixed for the session; items can grow during. Each criterion declares its own score type from a small fixed vocabulary, so a single grid can mix integer scores, pass/fail, and enum choices across columns. Rationale lives per cell, optional and collapsed by default. Cells distinguish "unfilled" from explicit "N/A". This is the headline component for Recipe 2 (post-training preference grading).

## User-facing behavior

The human sees a table. Items are rows; criteria are columns. Each row begins with a preview of the item (text, structured value, or whatever the schema declares for the item shape). Each cell shows a score control whose form depends on the criterion's declared score type — a 1–5 integer might render as a numeric or Likert control, a boolean as a pass/fail toggle, a ternary as three buttons, a `Literal` enum as a single-select.

A small affordance on every cell expands an inline rationale text area. The rationale is collapsed by default; opening it does not change layout enough to disrupt scanning the rest of the grid. A second affordance on every cell marks it explicitly as N/A — visually distinct from both filled and unfilled, and counted as a value rather than a missing one.

If the schema permits, a control beneath the grid lets the human add a new item to the items list. The added item appears as a new row, with all its cells unfilled. Removing items is not supported in v1.

Invalid or missing cells are flagged in a way recognizable across components (per [[component-library-core]] requirement 7); attempting to complete the session while any required cell is unfilled surfaces those cells in the validation summary.

## Behavioral requirements

1. **The grid is a Cartesian product of items × criteria.** Every (item, criterion) pair has exactly one cell. The number of cells is the number of items times the number of criteria.

2. **Criteria are fixed at session start.** The schema declares the criteria list as part of the rubric grid's sub-schema. Once the session starts, the criteria neither grow nor shrink. Adding a criterion mid-session is not supported in v1.

3. **Items may grow during the session if the schema permits.** The schema declares whether the items list is fixed or growable. If growable, the human can add new items via a control rendered by the grid; new items appear as additional rows with unfilled cells. Items may not be removed in v1.

4. **Each criterion declares its own score type from a fixed vocabulary.** v1 supports: integer range with declared min/max, boolean pass/fail, ternary pass/fail/ambiguous, and `Literal` enum of any orderable values. A grid may mix score types across criteria (e.g., column 1 is 1–5, column 2 is pass/fail, column 3 is an enum).

5. **Each criterion declares whether it is required.** A required criterion's cells must be filled (or marked N/A) for every item before the session can complete. A non-required criterion's cells may remain unfilled.

6. **Each cell has three terminal states.** Unfilled (the initial state; counts as missing for required criteria), filled (a value of the criterion's score type), or N/A (an explicit abstain marker; counts as a value, does not block completion).

7. **Each cell carries an optional rationale.** Every cell has an optional free-text rationale slot. The rationale is collapsed by default and expanded via a per-cell affordance. The rationale's presence or absence is independent of the cell's score state — a cell can be filled with no rationale, unfilled with a rationale, or N/A with a rationale.

8. **Per-criterion rationale-default is declarable.** The schema may declare a criterion as "rationale-expected," in which case cells in that column expose the rationale slot as visible-by-default rather than collapsed. This affects display only; rationale itself is always optional unless declared required (see Open questions).

9. **The item preview is rendered using the item's sub-schema.** The grid does not invent a way to display items; it uses the item sub-schema's natural rendering (a `Markdown` field as markdown, a `Text` field as text, a structured object as a structured view) inline at the start of each row.

10. **Completion is gated on required cells.** Any required criterion with unfilled cells across any item blocks completion. The validation summary lists the offending (item, criterion) pairs.

11. **The grid stays scannable as it grows.** Expanding a rationale does not shift sibling rows in a way that loses the user's place. Adding an item appends rather than reorders.

12. **State shape mirrors the grid shape.** The state produced by the grid is structured as a list of items, each carrying a mapping from criterion name to a `(value, na, rationale)` triple. (The exact in-state representation is owned by [[schema-definition]] requirement 2; this requirement names the externally observable structure, not the implementation.)

## Edge cases & error behavior

- An items list that is initially empty renders an empty grid with the criteria header and the "add item" control (if the items list is growable). If the items list is empty and not growable, the grid is in a degenerate state; completion is permitted iff no criterion is required.
- A grid with zero criteria is a schema construction error; the grid must declare at least one criterion.
- A grid with very many cells (e.g., 100 items × 20 criteria) remains usable but visual density and scrolling are not specified beyond "scannable" in v1; pagination is open.
- Marking a cell N/A while it has a rationale keeps the rationale; the rationale is recorded alongside the N/A marker.
- Switching a cell from filled back to unfilled clears the score; the rationale, if any, is preserved (the user may have written it before scoring and is still working out the score).
- If the schema declares a criterion as `Literal` enum with no values, that's a schema construction error.
- Adding an item while another caller is reading state via `session.read()` is consistent with [[session-lifecycle]] requirement 10 — the new item appears in the next read after the add is acknowledged.

## Acceptance criteria

- [ ] A grid with N items and M criteria renders as N×M cells with appropriate score controls per column.
- [ ] A grid mixing an integer-1–5 criterion, a boolean criterion, and a `Literal` enum criterion renders all three correctly in the same row.
- [ ] An unfilled required cell prevents session completion and is named in the validation summary.
- [ ] Marking a cell N/A unblocks completion for that cell even if the criterion is required.
- [ ] Expanding a rationale on one cell does not displace the user's view of unrelated rows.
- [ ] If the items list is declared growable, an "add item" control is rendered; pressing it appends a new row with unfilled cells.
- [ ] If the items list is not growable, no add affordance is rendered.
- [ ] The state returned by `session.read()` reflects every cell's value, N/A status, and rationale exactly as the human entered them.
- [ ] An invalid cell flag uses the same visual indicator as invalid fields in other components.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md), [session-lifecycle](./session-lifecycle.md), [component-library-core](./component-library-core.md)

## Open questions

- Is rationale ever required (vs always optional with a "show by default" hint)? The current spec says always optional; check against the preference-grading recipe.
- How are very large grids paginated or virtualized? Threshold for "large" undefined in v1.
- What's the default visual orientation if the schema doesn't specify — items-as-rows or criteria-as-rows? (Items-as-rows assumed throughout this spec; confirm.)
- How are items identified for the purpose of state — by index, by a stable ID derived from item content, or by a schema-declared key field? Affects what happens if items reorder.
- Does the human ever reorder items? v1 says no; revisit if real users want it.
- N/A semantics: is it always available, or can the schema disable N/A per criterion?

## Out of scope

- Removing items or criteria from a running session.
- Adding criteria from the UI.
- Bulk-fill operations ("score every item the same way").
- Inter-cell dependencies (e.g., "if criterion A is fail, criterion B is automatically N/A").
- Aggregations or scores rolled up across the grid (totals, averages). The grid produces raw cells; downstream code aggregates if needed.
- Pixel-level layout customization.
- Filtering / sorting items inside the grid.
