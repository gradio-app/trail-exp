<script lang="ts">
	import type { EditAnnotation, Span, Step } from './types';
	import ToolCall from './ToolCall.svelte';
	import Observation from './Observation.svelte';

	interface PendingSelection {
		stepId: string;
		start: number;
		end: number;
		text: string;
		x: number;
		y: number;
	}

	interface Props {
		step: Step;
		spans: Span[];
		activeSpanId: string | null;
		onSelect: (sel: PendingSelection) => void;
		onSpanClick: (id: string) => void;
		getEditFor: (
			stepId: string,
			target: 'content' | 'arg',
			anchor: string
		) => EditAnnotation | undefined;
		onEditUpsert: (
			stepId: string,
			target: 'content' | 'arg',
			anchor: string,
			original: unknown,
			proposed: unknown
		) => void;
		onEditRemove: (id: string) => void;
	}

	let {
		step,
		spans,
		activeSpanId,
		onSelect,
		onSpanClick,
		getEditFor,
		onEditUpsert,
		onEditRemove
	}: Props = $props();

	const ROLE_ABBR: Record<string, string> = {
		system: 'SYS',
		user: 'USR',
		assistant: 'AST',
		tool: 'TL'
	};

	const txt = $derived(step.content ?? '');

	const stepSpans = $derived(
		spans.filter((s) => s.stepId === step.id).sort((a, b) => a.start - b.start)
	);

	type Segment =
		| { kind: 'text'; text: string; key: string }
		| { kind: 'span'; span: Span; text: string };

	const segments: Segment[] = $derived.by(() => {
		if (stepSpans.length === 0) {
			return txt ? [{ kind: 'text', text: txt, key: 't0' } as Segment] : [];
		}
		const out: Segment[] = [];
		let cursor = 0;
		stepSpans.forEach((s, i) => {
			if (s.start > cursor) {
				out.push({ kind: 'text', text: txt.slice(cursor, s.start), key: `t${i}` });
			}
			out.push({ kind: 'span', span: s, text: txt.slice(s.start, s.end) });
			cursor = s.end;
		});
		if (cursor < txt.length) {
			out.push({ kind: 'text', text: txt.slice(cursor), key: 'tend' });
		}
		return out;
	});

	const contentEdit = $derived(getEditFor(step.id, 'content', ''));
	let editorOpen = $state(false);
	let editorValue = $state('');

	function openEditor() {
		const existing = getEditFor(step.id, 'content', '');
		editorValue = existing ? String(existing.proposed) : (step.content ?? '');
		editorOpen = true;
	}

	function saveEditor() {
		onEditUpsert(step.id, 'content', '', step.content ?? '', editorValue);
		editorOpen = false;
	}

	function cancelEditor() {
		editorOpen = false;
	}

	function discardEdit() {
		const existing = getEditFor(step.id, 'content', '');
		if (existing) onEditRemove(existing.id);
		editorOpen = false;
	}

	function handleMouseUp(e: MouseEvent) {
		const sel = window.getSelection();
		if (!sel || sel.isCollapsed || sel.rangeCount === 0) return;
		const range = sel.getRangeAt(0);
		const container = e.currentTarget as HTMLElement;
		if (!container.contains(range.commonAncestorContainer)) return;
		const text = sel.toString();
		if (!text.trim()) return;

		const pre = range.cloneRange();
		pre.selectNodeContents(container);
		pre.setEnd(range.startContainer, range.startOffset);
		const preStr = pre.toString();
		const start = [...preStr].length;
		const end = start + [...text].length;

		if (start === end) return;

		const rect = range.getBoundingClientRect();
		onSelect({
			stepId: step.id,
			start,
			end,
			text,
			x: rect.left + rect.width / 2,
			y: rect.top
		});
	}

	function handleSpanClick(e: MouseEvent, id: string) {
		e.stopPropagation();
		onSpanClick(id);
	}

	const stepLabel = $derived(step.id.replace(/^s/, ''));
	const roleAbbr = $derived(ROLE_ABBR[step.role] ?? step.role.toUpperCase());
</script>

<div class="stepd {step.role}">
	<span class="markerd"></span>
	<div class="rolerow">
		<span class="who">{roleAbbr}</span>
		<span class="sn">·&nbsp;{stepLabel}</span>
		{#if step.content !== undefined}
			<button
				class="edit-btn"
				type="button"
				aria-label="Edit step content"
				title="Edit step content"
				onclick={openEditor}
			>
				<svg
					viewBox="0 0 24 24"
					width="10"
					height="10"
					fill="none"
					stroke="currentColor"
					stroke-width="1.5"
					stroke-linecap="round"
					stroke-linejoin="round"
					aria-hidden="true"
				>
					<path d="M12 20h9" />
					<path d="M16.5 3.5a2.121 2.121 0 1 1 3 3L7 19l-4 1 1-4 12.5-12.5z" />
				</svg>
			</button>
		{/if}
	</div>

	{#if step.content !== undefined}
		<!-- prettier-ignore -->
		<div
			class="bubbled {step.role}"
			class:edited={contentEdit !== undefined}
			role="presentation"
			onmouseup={handleMouseUp}
		>{#each segments as seg, i (seg.kind === 'span' ? seg.span.id : `${i}-${seg.kind}`)}{#if seg.kind === 'text'}{seg.text}{:else}<span
					class="spand {seg.span.tone}{seg.span.id === activeSpanId ? ' active' : ''}"
					role="button"
					tabindex="0"
					onclick={(e) => handleSpanClick(e, seg.span.id)}
					onkeydown={(e) => {
						if (e.key === 'Enter' || e.key === ' ') {
							e.preventDefault();
							onSpanClick(seg.span.id);
						}
					}}
				>{seg.text}<span class="pind">{seg.span.pin}</span></span>{/if}{/each}</div>
	{/if}

	{#if contentEdit && !editorOpen}
		<div class="proposed-edit">
			<div class="proposed-eyebrow">proposed edit</div>
			<div class="proposed-body">{String(contentEdit.proposed)}</div>
		</div>
	{/if}

	{#if editorOpen}
		<div class="editor">
			<textarea class="ds-input" bind:value={editorValue} rows="3"></textarea>
			<div class="editor-actions">
				<button class="ds-btn primary" type="button" onclick={saveEditor}>Save</button>
				<button class="ds-btn ghost" type="button" onclick={cancelEditor}>Cancel</button>
				{#if contentEdit}
					<button class="ds-btn ghost discard" type="button" onclick={discardEdit}
						>Discard edit</button
					>
				{/if}
			</div>
		</div>
	{/if}

	{#if step.tool_calls && step.tool_calls.length > 0}
		{#each step.tool_calls as call, i (i)}
			<ToolCall {call} index={i} stepId={step.id} {getEditFor} {onEditUpsert} {onEditRemove} />
		{/each}
	{/if}

	{#if step.observation !== undefined}
		<Observation observation={step.observation} />
	{/if}
</div>

<style>
	.stepd {
		position: relative;
		padding: 2px 0 4px 22px;
		margin-bottom: 2px;
	}
	.stepd::before {
		content: '';
		position: absolute;
		left: 6px;
		top: 0;
		bottom: -4px;
		width: 1px;
		background: var(--hair);
	}
	.stepd:last-child::before {
		bottom: 8px;
	}
	.stepd .markerd {
		position: absolute;
		left: 2px;
		top: 6px;
		width: 9px;
		height: 9px;
		border-radius: 50%;
		background: var(--paper);
		border: 1px solid var(--graphite);
		z-index: 1;
	}
	.stepd.user .markerd {
		background: var(--ink);
		border-color: var(--ink);
	}
	.stepd.assistant .markerd {
		background: var(--paper);
		border-color: var(--graphite);
	}
	.stepd.tool .markerd {
		background: var(--paper);
		border-color: var(--amber);
		border-style: dashed;
	}
	.stepd.system .markerd {
		background: var(--paper);
		border-color: var(--hair-2);
	}

	.rolerow {
		display: flex;
		align-items: baseline;
		gap: 6px;
		margin-bottom: 1px;
		font-family: var(--mono);
		font-size: 9.5px;
		letter-spacing: 0.1em;
		text-transform: uppercase;
		color: var(--mute);
		line-height: 1.2;
	}
	.rolerow .who {
		color: var(--graphite);
	}
	.stepd.user .rolerow .who {
		color: var(--ink);
	}
	.rolerow .sn {
		color: var(--mute);
	}
	.rolerow .edit-btn {
		margin-left: auto;
		background: transparent;
		border: 1px solid transparent;
		border-radius: var(--r-sm, 4px);
		color: var(--graphite);
		padding: 1px 3px;
		cursor: pointer;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		opacity: 0;
		transition:
			opacity 120ms ease,
			border-color 120ms ease,
			background 120ms ease;
	}
	.stepd:hover .rolerow .edit-btn {
		opacity: 0.7;
	}
	.rolerow .edit-btn:hover {
		opacity: 1;
		border-color: var(--hair);
		background: var(--paper);
	}

	.bubbled {
		font-family: var(--serif);
		font-size: 13px;
		line-height: 1.5;
		color: var(--ink);
		text-wrap: pretty;
		white-space: pre-wrap;
	}
	.bubbled.user {
		color: var(--ink-2);
	}
	.bubbled.edited {
		text-decoration: line-through wavy var(--amber);
		text-decoration-thickness: 1px;
		opacity: 0.6;
	}

	.spand {
		background: var(--amber-soft);
		box-shadow: inset 0 -1px 0 var(--amber-edge);
		border-radius: 2px;
		padding: 0 1px;
		cursor: pointer;
	}
	.spand.sage {
		background: var(--sage-soft);
		box-shadow: inset 0 -1px 0 var(--sage-edge);
	}
	.spand.plum {
		background: var(--plum-soft);
		box-shadow: inset 0 -1px 0 var(--plum-edge);
	}
	.spand.active {
		outline: 1px solid var(--ink);
		outline-offset: 1px;
	}

	.pind {
		display: inline-flex;
		align-items: center;
		justify-content: center;
		width: 12px;
		height: 12px;
		margin-left: 3px;
		vertical-align: -2px;
		border-radius: 50%;
		background: var(--paper);
		border: 1px solid var(--graphite);
		font-family: var(--mono);
		font-size: 8px;
		color: var(--graphite);
		line-height: 1;
	}

	.proposed-edit {
		margin-top: 4px;
		margin-left: 4px;
		padding: 4px 8px;
		border-left: 2px solid var(--amber);
		background: var(--paper);
	}
	.proposed-eyebrow {
		font-family: var(--mono);
		font-size: 9px;
		letter-spacing: 0.1em;
		text-transform: uppercase;
		color: var(--amber-ink);
		margin-bottom: 2px;
	}
	.proposed-body {
		font-family: var(--serif);
		font-size: 12.5px;
		line-height: 1.45;
		color: var(--ink);
		white-space: pre-wrap;
	}

	.editor {
		margin-top: 6px;
		display: flex;
		flex-direction: column;
		gap: 6px;
	}
	.editor textarea.ds-input {
		font-family: var(--serif);
		font-size: 12.5px;
		line-height: 1.45;
		min-height: 56px;
		resize: vertical;
	}
	.editor-actions {
		display: flex;
		gap: 6px;
		align-items: center;
	}
	.editor-actions .discard {
		margin-left: auto;
		color: var(--plum-ink);
	}
	.editor :global(.ds-btn) {
		height: 22px;
		padding: 0 8px;
		font-size: 11px;
	}
</style>
