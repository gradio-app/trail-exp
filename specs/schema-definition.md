# Schema Definition

## Summary
The schema is the typed declaration that drives an entire session: what the UI shows, what state may be captured, what counts as valid input, and what shape the resulting artifact takes. A user (or agent) writes a schema in Python using the SDK's typed class form, optionally parameterizing fields with a small curated set of markers that map types onto specific components and constrain inputs. Schemas compose: a field can itself be a schema, allowing realistic forms (a recipe with a list of structured ingredients; a queue of items each with their own form) without leaving the type system. Schemas are validated continuously as the human edits and serialize to JSON Schema for cross-language consumers.

## User-facing behavior

A user defines a session by writing a Python class. Each attribute of the class is a typed field. Field types determine what kind of input the UI shows: a string field becomes a text input, a boolean becomes a toggle, a `Literal[...]` becomes a single-select, a list of a sub-schema becomes a queue of forms, and so on. Any field can be wrapped with markers to refine that mapping — choosing a different component for the same type (e.g., a string rendered as a markdown editor instead of a single-line input), adding a label, supplying help text, or specifying a constraint such as a numeric range or allowed pattern.

Once the schema is provided to a session, the UI is generated automatically — the user does not write any UI code. As the human edits, fields are validated against the schema in real time. Invalid values are flagged inline next to the field, but the human can keep editing and may move freely between fields. The session cannot be marked complete while any required field is invalid or missing; completion surfaces a summary of what still needs to be fixed.

The same schema can be exported as a JSON Schema document. This export is what the artifact records, what cross-language clients consume, and what an agent inspects to understand what a session expects.

## Behavioral requirements

1. **A schema is a typed Python class declaration.** Every field has a declared type. Field order is meaningful and is preserved in the rendered UI and the serialized JSON Schema.

2. **Field type determines the default component.** For each supported type there is a deterministic default mapping to a component from the [[component-library-core]] vocabulary. Two schemas with the same field types render the same default UI.

3. **Markers refine the default.** A field's type may be wrapped to attach markers from the SDK's curated marker vocabulary. A marker may select a non-default component for the field's type, attach UI metadata (label, help text, ordering hint), or add a validation constraint. The set of markers is fixed in v1; third parties cannot register new markers without forking.

4. **Schemas compose as nested trees.** A field's type may itself be a schema, or a list of a schema. Nesting may be arbitrarily deep. Self-reference and cyclic schema graphs are not supported in v1.

5. **A list of sub-schemas renders as a repeating form.** When a field's type is a list of a schema, the UI shows the items as a sequence each rendered with its own sub-schema, with affordances appropriate to the consuming component (e.g., the [[annotation-queue]] paginates them; an inline list shows them stacked).

6. **Validation runs on every edit.** When the human changes any field, validation runs over that field and any field whose validity depends on it. Invalid fields display a clear, field-local indicator and an explanation. Validation does not block the edit — the invalid value is accepted into transient state and surfaced as invalid.

7. **Required fields and structural validity gate completion.** A session cannot be marked complete while any required field is missing or while any captured value fails its declared validation. Attempting to complete an invalid session surfaces a list of the offending fields and does not transition the session.

8. **Schemas serialize to JSON Schema.** Any schema can be exported to a JSON Schema document. The export captures field names, types, declared validation constraints, marker-supplied UI metadata that has a meaningful JSON Schema representation, and the nesting structure.

9. **JSON Schema export is one-way in v1.** The SDK can produce a JSON Schema from a Python schema; it does not construct a session from a JSON Schema input. Agents emitting schemas must do so via the Python class form (or the optional MCP wrapper, see [[mcp-server-wrapper]]).

10. **Every artifact records the schema it was produced under.** The artifact stores the JSON Schema export verbatim alongside the captured state, so a reader of the artifact can interpret the state without access to the original Python source. (Owned by [[artifact-format]].)

11. **Schemas are versioned by hash.** Each schema has a deterministic hash derived from its JSON Schema export. The hash is recorded in the artifact manifest and is the canonical identifier of "the schema this session was produced under."

## Edge cases & error behavior

- A field declared with a type the SDK does not know how to render (e.g., a custom Python class that is neither a primitive, a `Literal`, a sub-schema, nor a recognized container) is a schema construction error and surfaces before the session starts. Sessions never start with an unrenderable field.
- A field annotated with a marker that does not match the field's type (e.g., a numeric range marker on a string field) is a schema construction error.
- A self-referential or cyclic schema graph is rejected at session construction with a clear error message.
- Validation that raises an exception is treated as "invalid with the exception message as the indicator"; it does not crash the session.
- If a schema declares a deeply nested sub-schema and an intermediate sub-object has not been started by the user, validation treats the missing inner required fields as "not yet provided" rather than errors.
- Two structurally identical schemas (same fields, types, markers, in the same order) produce the same hash; field reordering produces a different hash.

## Acceptance criteria

- [ ] A schema written as a typed Python class produces a working UI with no additional UI code.
- [ ] Wrapping a string field with a markdown-component marker swaps that field's default text input for the markdown component without changing the rest of the UI.
- [ ] A schema with a list-of-sub-schema field renders as a repeating form aligned with the consuming component's pagination/layout.
- [ ] Editing a field to an invalid value flags it inline within the same render as the edit, without rejecting the edit.
- [ ] Attempting to complete a session with any invalid or missing required field surfaces the offenders and leaves the session in its pre-completion state.
- [ ] Calling the SDK's JSON Schema export on any v1-supported schema produces a valid JSON Schema document that a non-Python consumer can interpret.
- [ ] Two structurally identical schemas hash to the same value; reordering fields produces a different hash.
- [ ] A schema construction error (unknown type, type/marker mismatch, cyclic graph) is surfaced before session start, never at runtime mid-session.

## Dependencies

- Depends on: [core](./core.md)
- Depended on by: [session-lifecycle](./session-lifecycle.md), [component-library-core](./component-library-core.md), every component spec, [artifact-format](./artifact-format.md), [agent-loop-integration](./agent-loop-integration.md), [mcp-server-wrapper](./mcp-server-wrapper.md)

## Open questions

- Which Python typing surface is the canonical one in v1 — Pydantic models, `@dataclass`, or a custom decorator? This is a library / implementation choice but it shapes user ergonomics. Resolution does not change the spec but affects which Python types are first-class.
- What is the exact set of curated markers in v1? Component-selector markers are enumerated in [[component-library-core]]'s marker → component map. The remaining marker categories — UI metadata (label, help text, ordering hint) and validation constraints (numeric min/max, string pattern, length) — still need to be pinned down before v1.
- How is schema compatibility determined for resume / migration in future versions? v1 does not migrate — a hash mismatch means "different schema, different session" — but the migration story is open.
- Should there be a way to mark a field optional vs required other than via Python's `Optional[...]` / default-value conventions?

## Out of scope

- Schema migration (loading an artifact whose schema differs from the current Python source). Out of scope in v1; a hash mismatch is reported as such.
- Importing a JSON Schema and constructing a session from it directly.
- User-defined custom markers.
- Self-referential or cyclic schemas.
- Schemas that depend on runtime state (e.g., fields whose set of choices is computed from another field's value) are not supported in v1; a schema is a static declaration.
