# Schema Prober

## Summary
A component for reviewing tool calls. Each record consists of (a) a JSON Schema describing the tool's input shape, (b) the actual call payload that was sent, and (c) the response that came back. The schema is rendered as a populated, read-only form so the human can see exactly what was invoked. The response is rendered alongside. The human attaches an evaluation per call from a schema-declared evaluation sub-schema; the SDK ships a small library of evaluation templates, including the Recipe-3 default (pass / fail / ambiguous + suggested description rewrite + notes), so schema authors don't have to design from scratch. v1 is review-only — the prober never originates a call. This is the headline component for Recipe 3 (MCP server iteration).

## User-facing behavior

The human sees a list of call records. They navigate through them; each shows the JSON Schema rendered as a populated form (the call payload filled in, fields non-editable), and the response that the call returned, rendered as a structured value. If the response was an error, that's visually distinguished from a successful response.

For each call, the human fills in the evaluation slot. The shape of the evaluation slot is whatever the schema author declared — typically a quick verdict and rationale, sometimes more elaborate. If the author chose a shipped template, the human gets a familiar form; if the author declared a custom one, they get whatever form the schema produces.

When the human is done with a call, they move to the next one. When all required evaluations are filled, the session can complete.

## Behavioral requirements

1. **A prober consumes a list of call records.** Each call record is a structured value of the shape: JSON Schema (the tool input schema, supplied as data), call payload (a value conforming to that schema), response (an arbitrary structured value), and optionally a success flag and metadata fields. v1 expects the JSON Schema to be valid; malformed schemas are surfaced (see Edge cases).

2. **Records are supplied as data at session construction.** The session's static schema declares the prober's sub-schema (a list-of-call-records); the actual records are passed in as the session's data. v1 does not support adding records mid-session via the human (the agent-read-only-after-start contract from [[core]] applies to the agent; the human could theoretically add records, but the prober's UI does not expose this in v1).

3. **The JSON Schema is rendered as a populated read-only form.** The prober uses the schema-rendering machinery (the same that drives [[schema-definition]]) to render the JSON Schema as a form, with the call payload populating its fields. Field values are not editable — this is a record of what was sent, not a place to edit it.

4. **The response is rendered structurally.** The response value is rendered using the SDK's structured-value display: nested objects expand, lists are navigable, strings respect markdown when declared so by the response shape, etc. The exact rendering is the same display the SDK uses for structured data elsewhere; the prober does not invent its own.

5. **Successful and error responses are visually distinguished.** A call record may carry a `success` flag (or equivalent error indicator); when present, error responses render with a clear visual signal distinct from successful ones. When no flag is supplied, the response renders neutrally.

6. **Per-call evaluation is a schema-declared sub-schema.** The session schema declares the evaluation sub-schema. Every call record gets an evaluation slot of that shape. Different calls in the same session use the same evaluation sub-schema in v1.

7. **The SDK ships evaluation templates.** v1 includes a small set of named evaluation sub-schemas the schema author can import directly rather than design from scratch. The Recipe 3 template — `verdict: Literal["pass", "fail", "ambiguous"]` + `description_rewrite: Optional[str]` + `notes: Optional[str]` — is shipped as the default template. Templates are ordinary schema sub-types; the schema author writes `evaluation: Annotated[Recipe3Eval, ...]` instead of defining a new class.

8. **Required evaluations gate completion.** The schema may declare each call's evaluation as required (typical for grading workflows) or optional. Required-and-missing evaluations surface in the validation summary on completion attempts.

9. **The list of records is navigable.** The prober renders a list affordance (sidebar, tabs, paginated, or scrollable — exact form is implementation) that lets the human jump to any call. Already-evaluated calls are visually distinguished from unevaluated ones.

10. **State shape mirrors the records.** The state produced by the prober is the same list of records, each augmented with the human's filled-in evaluation. The original call/response/schema fields are preserved verbatim.

11. **The prober does not invoke anything.** v1 has no transport, no HTTP client, no MCP client, no function-reference invocation. Nothing the human does in the UI causes a call to leave the SDK.

## Edge cases & error behavior

- A call record whose `schema` field is not a valid JSON Schema renders the call payload generically (label + value) with a clear "schema not interpretable" indicator; the human can still evaluate the call.
- A call payload that does not validate against its declared schema renders in the form with the offending fields flagged; this does not block evaluation but is visible.
- A call record with a missing or null `response` renders an empty response area with an indicator; evaluation is still possible (e.g., the human grades that the lack of response is a failure).
- A call record with a `success: false` flag renders the response with the error styling regardless of response shape.
- An empty list of call records is permitted; the prober renders an empty placeholder. The session can complete immediately if no required evaluations are pending.
- Very large lists of call records (hundreds) remain navigable; virtualization is permitted but not specified.
- A response field that contains binary or otherwise unrenderable content is rendered with a "non-renderable response" indicator and a (truncated) hex/length summary.

## Acceptance criteria

- [ ] A list of call records, each with a valid JSON Schema, a populated payload, and a structured response, renders fully — schema as form, payload populated, response structured — with no editing affordances on the call form.
- [ ] A response carrying `success: false` renders visually distinguished from successful responses.
- [ ] Each call has its own evaluation slot rendering the schema-declared evaluation sub-schema.
- [ ] Importing the shipped Recipe 3 evaluation template and using it as the evaluation sub-schema produces the verdict + description-rewrite + notes form without further schema authoring.
- [ ] An unfilled required evaluation blocks completion and is named in the validation summary.
- [ ] The list of records is navigable; evaluated and unevaluated records are visually distinguished.
- [ ] State returned by `session.read()` contains every record verbatim plus the human's evaluation for each.
- [ ] No code path in the prober originates a network call or function invocation.

## Dependencies

- Depends on: [core](./core.md), [schema-definition](./schema-definition.md), [session-lifecycle](./session-lifecycle.md), [component-library-core](./component-library-core.md)

## Open questions

- What other evaluation templates should v1 ship beyond the Recipe 3 one? Candidates: a single-score template, a free-text-only template, a multi-criterion template.
- Should the SDK's template library be a documented extension surface (third parties contributing templates) or closed in v1? Likely closed but worth confirming.
- What's the canonical way to render an arbitrary JSON Schema as a form? Reuses [[schema-definition]] machinery, but JSON Schemas can express things the curated marker vocabulary does not (e.g., `oneOf`, `allOf`, `$ref`); v1's coverage is a separate question.
- What's the navigation affordance for long lists — sidebar, paginated, or both?
- Does the prober ever expose span-anchored notes within a response (e.g., highlighting the bad part of a tool's output)? Not in v1; revisit if real users want it.
- Should the prober be usable outside Recipe 3 contexts — e.g., for grading non-tool API call records (HTTP requests/responses)? The shape is general; the spec does not restrict to MCP tools.

## Out of scope

- Live invocation of tools / HTTP / MCP servers from the prober.
- Editing call payloads in v1 (the prober is a record viewer, not a tool tester).
- Adding new call records via the human in the UI.
- Responding to streaming responses (responses are complete values).
- A built-in MCP client that executes calls and emits records (an adjacent recipe could provide this; the prober consumes the records).
- Tool-call diff between two probers (e.g., before-rewrite vs after-rewrite); use [[diff-reviewer]] downstream if needed.
- User-defined evaluation templates as a runtime extension point in v1 (templates are first-class schema fragments; users can write their own evaluation sub-schemas, but registering a new template into the SDK's named library is an SDK change).
