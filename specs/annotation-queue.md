# Annotation Queue

## Summary
A wrapper component that paginates a list of items, each rendered with the same sub-schema. The queue is the way to handle many comparisons, many tool-call records, many diffs, or many of anything else in a single session — wrap the per-item component (e.g., [[pairwise-comparator]], [[diff-reviewer]], [[schema-prober]]) in a queue and the human walks through them one at a time. Navigation is item-by-item with prev/next plus a jump-to affordance. An item is "done" when its required fields are filled. The queue may be fixed or growable, declared by the schema. A small filter lets the human focus on undone (or done) items.

## User-facing behavior

The human sees one item at a time, rendered with the sub-schema the schema author declared. The current item occupies the main region of the page. Above or beside the item, a navigation strip shows the queue's progress: position in the queue, total items, and a small filter (show all / undone / done). Prev and next controls move between items. A jump-to affordance (a numbered list, sidebar, or dropdown) lets the human go directly to any item.

As the human fills in fields on an item, the queue tracks whether the item is now "done" — meaning all its required fields are filled (or marked N/A where the inner component supports that distinction). Done and undone items are visually distinguished in the navigation. The filter restricts the navigable set to all / undone / done.

If the schema declared the queue as growable, an "add item" affordance appears at the end of the queue (and possibly in the navigation strip). Pressing it appends a new item with empty fields. Items are not removed in v1.

When all required items across the queue are done (subject to the schema's gating — see below), the session-level Done control becomes activatable.

## Behavioral requirements

1. **One item visible at a time.** The queue renders exactly one item in its main region. The non-current items are accessible via navigation but not rendered in the main region.

2. **Each item is rendered with the same sub-schema.** The schema declares one sub-schema for the queue's items; every item conforms to and is rendered by that sub-schema. The inner sub-schema may itself reference any other component (a pairwise comparator, a diff reviewer, a schema prober, a rubric grid, or a leaf input — whatever the schema declares).

3. **Navigation is item-by-item with prev/next + jump-to.** The queue exposes prev, next, and a jump-to affordance. The jump-to affordance shows enough information about each item (the index, plus a brief preview if the schema-rendered item supports one) to be useful for navigation in lists of dozens of items.

4. **Per-item doneness is inferred from required-field completeness.** An item is "done" when every required field within its sub-schema is filled (or marked N/A where the field's component supports that). There is no separate "mark item done" affordance per item. This matches the global validation flow.

5. **Doneness is reflected in navigation.** The navigation strip shows total / done counts (e.g., "12 / 50 done"). The jump-to affordance distinguishes done from undone items visually.

6. **The queue supports a filter: all / undone / done.** A control toggles the visible set of items. With "undone" selected, prev/next and jump-to navigate only undone items. Filtering does not delete or reorder items; it constrains navigation.

7. **The queue may be fixed or growable, schema-declared.** If growable, an "add item" affordance is rendered (the queue chooses where — likely at the navigation strip and at the end of the queue). Pressing it appends a new item with empty fields and navigates to it. If fixed, no add affordance is rendered.

8. **Items are not removed in v1.** No "delete item" affordance. A queue's items list only grows or stays the same.

9. **Items are presented in supplied order; new items append to the end.** Order is the order items were supplied at session construction; growable additions append to the end. v1 has no reorder affordance.

10. **Completion gating works the same as elsewhere.** The session can complete when every required field across all items is filled. The schema may declare some items optional and others required (typically all items are required); this is expressed as required/optional on the sub-schema's fields, not as a separate per-item required flag. A standard validation summary lists offending items and fields when the human attempts to complete with incomplete required content.

11. **State shape mirrors the queue.** State is a list of items, each carrying the human's filled-in sub-schema state. The current item index, the filter selection, and similar UI state are also recorded so reload restores the navigation context.

12. **The queue does not invent its own annotation channels.** All per-item state lives within the inner sub-schema. There is no queue-level field (no per-item flag, no queue-level note slot) added by the queue itself.

## Edge cases & error behavior

- An empty queue (no items, fixed) is permitted. The queue renders an empty placeholder. The session can complete immediately if there are no other required components.
- An empty growable queue renders the empty placeholder and the add affordance. The session cannot complete until at least one item is added if the schema requires the queue to be non-empty (this is a schema-declared constraint, not a queue default).
- A queue inside a queue is not supported in v1 — the inner sub-schema cannot itself be an annotation-queue. Schema construction error.
- A jump-to navigation to an item outside the current filter (e.g., jumping to a done item while the filter is "undone") is permitted and does not change the filter; the navigated-to item is shown but the prev/next continue to honor the filter.
- Adding an item while the filter is "done" does not change the filter; the new (undone) item is not visible in the current filter view but is reachable via "all" or "undone".
- A very long queue (hundreds of items) remains navigable via the jump-to affordance; prev/next remain usable but inefficient for long jumps.
- Switching filters does not change the current item if the current item is in the new filter; if it isn't, the queue navigates to the nearest matching item (or shows an "no items" state if the filter is empty).
- Loading an artifact whose recorded current-item index is out of range (e.g., the queue was shrunk in some way — should not happen since items don't shrink, but defensive) clamps to a valid index.

## Acceptance criteria

- [ ] A queue of N items renders one item at a time using the declared sub-schema; prev/next moves between them.
- [ ] The jump-to affordance shows all items and lets the human navigate to any one directly.
- [ ] Filling all required fields on an item marks the item as done in the navigation; clearing one un-marks it.
- [ ] The filter restricts prev/next and jump-to to the chosen subset (all / undone / done).
- [ ] A growable queue exposes an "add item" affordance; a fixed queue does not.
- [ ] Adding an item appends it at the end and navigates to it.
- [ ] The session-level Done control is activatable only when all required content across all items is filled.
- [ ] State returned by `session.read()` contains all items with their filled sub-schema state, the current item index, and the filter selection.
- [ ] Reloading the artifact restores the same item position and filter.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md), [session-lifecycle](./session-lifecycle.md), [component-library-core](./component-library-core.md)
- Frequently composes: [pairwise-comparator](./pairwise-comparator.md), [diff-reviewer](./diff-reviewer.md), [schema-prober](./schema-prober.md), [trajectory-viewer](./trajectory-viewer.md), [rubric-grid](./rubric-grid.md)

## Open questions

- What's the default jump-to affordance — a sidebar list, a numbered grid, a dropdown? Likely sidebar for desktop, dropdown for narrow viewports, but spec stays neutral.
- How are items previewed in the jump-to affordance? Reuse the inner sub-schema's natural rendering, or expose a schema-author-declared "summary" field? Likely the latter for usability with long items.
- Should the queue support keyboard shortcuts (j/k for next/prev, etc.) in v1? Not required; nice to have.
- Is there a "reset item" affordance to clear an item's filled fields? Not in v1.
- For very large queues, is virtualization of the jump-to list required? Implementation choice.
- Does adding a queue inside an inner sub-schema (e.g., a queue whose items have a queue field) ever make sense? v1 says no; revisit if real users want it.

## Out of scope

- Removing items.
- Reordering items.
- Sorting items by content fields.
- Bulk operations (mark all done, clear all, etc.).
- Per-item flags or notes added by the queue itself (all per-item state lives in the inner sub-schema).
- Nested queues.
- Multi-human assignment of items (one human per session; assignment is a platform feature out of scope per [[core]]).
- Queue-level analytics / progress visualizations beyond a simple count.
- Auto-advance to the next undone item after filling the current item (small UX polish; not in v1).
