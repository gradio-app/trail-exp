export type Role = 'system' | 'user' | 'assistant' | 'tool' | string;

/**
 * Canonical step shape per trajectory-viewer spec req 2.
 * Recognized fields: role, content, tool_calls, observation.
 * Any additional keys are passed through and rendered generically.
 */
export interface ToolCall {
	name: string;
	arguments: unknown;
	/** Optional latency in milliseconds — not in the spec's canonical shape,
	 * carried through if the source data supplies it. */
	ms?: number;
}

export interface Step {
	id: string;
	role: Role;
	content?: string;
	tool_calls?: ToolCall[];
	observation?: unknown;
	[extra: string]: unknown;
}

export interface Trajectory {
	id: string;
	title: string;
	meta?: string;
	steps: Step[];
}

export type SpanTone = 'amber' | 'sage' | 'plum';

/**
 * A span annotation anchored to a contiguous range within a step's `content`.
 * `start`/`end` are half-open code-point offsets per the shared anchor
 * encoding in component-library-core.
 */
export interface Span {
	id: string;
	stepId: string;
	start: number;
	end: number;
	text: string;
	tone: SpanTone;
	category?: string;
	value?: string;
	severity?: number;
	rationale?: string;
	pin: number;
}

export interface TraceAnnotation {
	outcome?: string;
	quality?: number;
	notes?: string;
}

/**
 * An edit annotation per trajectory-viewer spec req 7: a proposed
 * replacement for some part of the original (read-only) trajectory data.
 * The original content is preserved verbatim; the edit is an overlay.
 *
 * Targets:
 * - `content`: whole-step text. `anchor` is unused; identified by `stepId`.
 * - `arg`: a single tool-call argument value. `anchor` is the dotted path
 *   into the step (e.g. `tool_calls.0.arguments.order_id`).
 *
 * Span-level edits (target='span') are deferred to a follow-up — the spec
 * supports them but the v1 UI only exposes content + arg edits for now.
 */
export interface EditAnnotation {
	id: string;
	stepId: string;
	target: 'content' | 'arg';
	/** Dotted path into the step for `arg` edits; empty for `content` edits. */
	anchor: string;
	/** The original value preserved at the moment of the first edit. */
	original: unknown;
	/** The proposed replacement value. */
	proposed: unknown;
	/** ISO timestamp of the most recent change to `proposed`. */
	ts: string;
}

export interface Category {
	key: string;
	label: string;
	tones: string[];
}

export interface QueueItem {
	id: string;
	title: string;
	meta: string;
	status: 'unlabeled' | 'in-progress' | 'done' | 'flagged';
}
