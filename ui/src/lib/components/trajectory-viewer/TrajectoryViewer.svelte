<script lang="ts">
	import type {
		Category,
		EditAnnotation,
		Span,
		SpanTone,
		TraceAnnotation,
		Trajectory
	} from './types';
	import LabelRail from './LabelRail.svelte';
	import QuickPopover from './QuickPopover.svelte';
	import Step from './Step.svelte';

	// Dense single-column threaded-trace viewer. Tuned for narrow embedded
	// frames (560-820px). Layout:
	//   .focus-dense (column, position: relative)
	//     .tmeta           — sticky header with title + outcome/quality stripe
	//     .trace-d         — scrollable trace content
	//     .pinlist         — collapsed list of span pin chips
	//     .shelf           — bottom hot-key shelf
	//     LabelRail        — bottom drawer (absolute, slides up when span active)
	//   QuickPopover       — fixed, shown on text selection
	//   flash toast        — fixed, transient confirmation

	interface PendingSelection {
		stepId: string;
		start: number;
		end: number;
		text: string;
		x: number;
		y: number;
	}

	interface Props {
		trajectory: Trajectory;
		spans: Span[];
		overall: TraceAnnotation;
		edits: EditAnnotation[];
		categories: Category[];
	}

	let {
		trajectory,
		spans = $bindable(),
		overall = $bindable(),
		edits = $bindable(),
		categories
	}: Props = $props();

	let activeSpanId = $state<string | null>(null);
	let pendingSelection = $state<PendingSelection | null>(null);
	let flash = $state<string>('');
	let flashTimer: ReturnType<typeof setTimeout> | undefined;

	const TONE_TO_CATEGORY: Record<SpanTone, string> = {
		amber: 'capability',
		sage: 'tone',
		plum: 'safety'
	};

	const OUTCOMES = ['resolved', 'unresolved', 'partial'] as const;
	const SCALE = [1, 2, 3, 4, 5] as const;

	function showFlash(msg: string) {
		flash = msg;
		clearTimeout(flashTimer);
		flashTimer = setTimeout(() => {
			flash = '';
		}, 1400);
	}

	function handleSelect(sel: PendingSelection) {
		pendingSelection = sel;
	}

	function finishSpan(tone: SpanTone) {
		if (!pendingSelection) return;
		const newSpan: Span = {
			id: 'sp' + Date.now(),
			stepId: pendingSelection.stepId,
			start: pendingSelection.start,
			end: pendingSelection.end,
			text: pendingSelection.text,
			tone,
			category: TONE_TO_CATEGORY[tone],
			value: '',
			severity: 3,
			rationale: '',
			pin: spans.length + 1
		};
		spans = [...spans, newSpan];
		activeSpanId = newSpan.id;
		pendingSelection = null;
		if (typeof window !== 'undefined') {
			window.getSelection()?.removeAllRanges();
		}
		showFlash('span added');
	}

	function cancelPending() {
		pendingSelection = null;
		if (typeof window !== 'undefined') {
			window.getSelection()?.removeAllRanges();
		}
	}

	function updateSpan(id: string, patch: Partial<Span>) {
		spans = spans.map((s) => (s.id === id ? { ...s, ...patch } : s));
	}

	function deleteSpan(id: string) {
		spans = spans.filter((s) => s.id !== id);
		if (activeSpanId === id) activeSpanId = null;
		showFlash('span removed');
	}

	function setOverall(patch: Partial<TraceAnnotation>) {
		overall = { ...overall, ...patch };
	}

	function getEdit(
		stepId: string,
		target: 'content' | 'arg',
		anchor: string
	): EditAnnotation | undefined {
		return edits.find((e) => e.stepId === stepId && e.target === target && e.anchor === anchor);
	}

	function upsertEdit(
		stepId: string,
		target: 'content' | 'arg',
		anchor: string,
		original: unknown,
		proposed: unknown
	): void {
		const ts = new Date().toISOString();
		const existing = edits.find(
			(e) => e.stepId === stepId && e.target === target && e.anchor === anchor
		);
		if (existing) {
			edits = edits.map((e) => (e.id === existing.id ? { ...e, proposed, ts } : e));
		} else {
			const id = 'ed' + Date.now() + Math.random().toString(36).slice(2, 6);
			edits = [...edits, { id, stepId, target, anchor, original, proposed, ts }];
		}
	}

	function removeEdit(id: string): void {
		edits = edits.filter((e) => e.id !== id);
	}

	function activateSpan(id: string) {
		activeSpanId = id;
	}

	function clearActive() {
		activeSpanId = null;
	}

	$effect(() => {
		if (!pendingSelection) return;
		const onDown = () => {
			pendingSelection = null;
		};
		const t = setTimeout(() => {
			document.addEventListener('mousedown', onDown);
		}, 0);
		return () => {
			clearTimeout(t);
			document.removeEventListener('mousedown', onDown);
		};
	});

	const activeSpan = $derived(spans.find((s) => s.id === activeSpanId) ?? null);
	const overallFieldCount = $derived(Object.values(overall).filter(Boolean).length);

	function toneToChipClass(tone: SpanTone): string {
		// Amber is the default chip class; sage/plum override it.
		return tone === 'amber' ? '' : tone;
	}
</script>

<main class="focus-dense">
	<div class="tmeta">
		<div class="row">
			<h1>{trajectory.title}</h1>
			{#if trajectory.meta}
				<span class="sub">{trajectory.meta}</span>
			{/if}
		</div>
		<div class="stripe">
			<span class="lbl">Outcome</span>
			{#each OUTCOMES as t (t)}
				<button
					type="button"
					class="pellet {overall.outcome === t ? 'on' : ''}"
					onclick={() => setOverall({ outcome: t })}>{t}</button
				>
			{/each}
			<span style="width: 4px"></span>
			<span class="lbl">Q</span>
			{#each SCALE as n (n)}
				<button
					type="button"
					class="mini-pip {overall.quality === n ? 'on' : ''}"
					onclick={() => setOverall({ quality: n })}>{n}</button
				>
			{/each}
		</div>
	</div>

	<!-- svelte-ignore a11y_click_events_have_key_events -->
	<!-- svelte-ignore a11y_no_static_element_interactions -->
	<div class="trace-d" onclick={clearActive}>
		{#each trajectory.steps as step (step.id)}
			<Step
				{step}
				{spans}
				{activeSpanId}
				onSelect={handleSelect}
				onSpanClick={activateSpan}
				getEditFor={getEdit}
				onEditUpsert={upsertEdit}
				onEditRemove={removeEdit}
			/>
		{/each}
	</div>

	{#if spans.length > 0}
		<div class="pinlist">
			<span class="plbl">Spans</span>
			{#each spans as s (s.id)}
				<button
					type="button"
					class="pinchip {toneToChipClass(s.tone)}{s.id === activeSpanId ? ' active' : ''}"
					onclick={() => activateSpan(s.id)}
					title={s.text}
				>
					<span class="pn">{s.pin}</span>
					<span>{s.category ?? 'unset'}</span>
				</button>
			{/each}
		</div>
	{/if}

	<div class="shelf">
		<div class="group">
			<span class="kbd-d">Q</span><span>queue</span>
		</div>
		<div class="group">
			<span class="kbd-d">J</span><span class="kbd-d">K</span><span>nav</span>
		</div>
		<div class="group">
			<span class="kbd-d">L</span><span>label</span>
		</div>
		<div class="group">
			<span class="kbd-d">F</span><span>flag</span>
		</div>
		<div class="right">{spans.length} spans · {overallFieldCount} fields</div>
	</div>

	<LabelRail
		span={activeSpan}
		{categories}
		onUpdateSpan={updateSpan}
		onDeleteSpan={deleteSpan}
		onClose={clearActive}
	/>
</main>

{#if pendingSelection}
	<QuickPopover
		x={pendingSelection.x}
		y={pendingSelection.y}
		onPick={finishSpan}
		onCancel={cancelPending}
	/>
{/if}

<div class="flashd" class:show={flash !== ''}>{flash}</div>

<style>
	.focus-dense {
		flex: 1;
		min-width: 0;
		min-height: 0;
		background: var(--paper-2);
		display: flex;
		flex-direction: column;
		overflow: hidden;
		position: relative;
	}

	.tmeta {
		flex: 0 0 auto;
		background: var(--paper);
		border-bottom: 1px solid var(--hair);
		padding: 8px 12px 7px;
	}
	.tmeta .row {
		display: flex;
		align-items: baseline;
		gap: 8px;
	}
	.tmeta h1 {
		font-family: var(--serif);
		font-weight: 400;
		font-size: 15px;
		margin: 0;
		letter-spacing: -0.005em;
		line-height: 1.25;
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.tmeta .sub {
		font-family: var(--mono);
		font-size: 9.5px;
		color: var(--mute);
		letter-spacing: 0.04em;
		flex: 0 0 auto;
	}
	.tmeta .stripe {
		display: flex;
		align-items: center;
		gap: 6px;
		margin-top: 6px;
		font-family: var(--mono);
		font-size: 10px;
		color: var(--graphite);
		flex-wrap: wrap;
	}
	.tmeta .stripe .lbl {
		color: var(--mute);
		text-transform: uppercase;
		letter-spacing: 0.08em;
		font-size: 9px;
		margin-right: 2px;
	}
	.tmeta .stripe .pellet {
		font-size: 10px;
		padding: 1px 6px;
		border: 1px solid var(--hair);
		border-radius: 999px;
		color: var(--ink-2);
		background: var(--paper);
		cursor: pointer;
		font-family: inherit;
	}
	.tmeta .stripe .pellet.on {
		background: var(--ink);
		color: var(--paper);
		border-color: var(--ink);
	}
	.tmeta .stripe .mini-pip {
		width: 14px;
		height: 16px;
		border-radius: 2px;
		border: 1px solid var(--hair);
		background: var(--paper);
		font-family: var(--mono);
		font-size: 9px;
		color: var(--graphite);
		cursor: pointer;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		padding: 0;
	}
	.tmeta .stripe .mini-pip.on {
		background: var(--ink);
		color: var(--paper);
		border-color: var(--ink);
	}

	.trace-d {
		flex: 1;
		overflow-y: auto;
		padding: 10px 12px 12px;
		scrollbar-width: thin;
		scrollbar-color: var(--hair-2) transparent;
	}
	.trace-d::-webkit-scrollbar {
		width: 6px;
	}
	.trace-d::-webkit-scrollbar-thumb {
		background: var(--hair-2);
		border-radius: 3px;
	}

	.pinlist {
		display: flex;
		align-items: center;
		gap: 4px;
		flex-wrap: wrap;
		padding: 6px 12px;
		border-top: 1px dashed var(--hair);
		background: var(--paper);
		flex: 0 0 auto;
	}
	.pinlist .plbl {
		font-family: var(--mono);
		font-size: 9px;
		letter-spacing: 0.08em;
		text-transform: uppercase;
		color: var(--mute);
		margin-right: 2px;
	}
	.pinlist .pinchip {
		display: inline-flex;
		align-items: center;
		gap: 4px;
		font-size: 10.5px;
		padding: 1px 7px 1px 5px;
		border-radius: 999px;
		background: var(--amber-soft);
		color: var(--amber-ink);
		border: 1px solid var(--amber-border);
		cursor: pointer;
		font-family: var(--sans);
	}
	.pinlist .pinchip.sage {
		background: var(--sage-soft);
		color: var(--sage-ink);
		border-color: var(--sage-border);
	}
	.pinlist .pinchip.plum {
		background: var(--plum-soft);
		color: var(--plum-ink);
		border-color: var(--plum-border);
	}
	.pinlist .pinchip.active {
		outline: 1px solid var(--ink);
		outline-offset: 1px;
	}
	.pinlist .pinchip .pn {
		font-family: var(--mono);
		font-size: 9px;
		opacity: 0.7;
	}

	.shelf {
		flex: 0 0 auto;
		height: 24px;
		border-top: 1px solid var(--hair);
		background: var(--paper);
		display: flex;
		align-items: center;
		padding: 0 8px;
		gap: 10px;
		font-family: var(--mono);
		font-size: 9.5px;
		color: var(--graphite);
		overflow: hidden;
	}
	.shelf .group {
		display: flex;
		gap: 4px;
		align-items: center;
	}
	.shelf .group + .group::before {
		content: '';
		width: 1px;
		height: 10px;
		background: var(--hair);
		margin-right: 6px;
	}
	.shelf .kbd-d {
		font-family: var(--mono);
		font-size: 9px;
		padding: 0 4px;
		line-height: 14px;
		border: 1px solid var(--hair);
		border-bottom-width: 2px;
		border-radius: 2px;
		color: var(--graphite);
		background: var(--paper);
		min-width: 14px;
		text-align: center;
	}
	.shelf .right {
		margin-left: auto;
		color: var(--mute);
	}

	.flashd {
		position: fixed;
		bottom: 36px;
		left: 50%;
		transform: translateX(-50%);
		background: var(--ink);
		color: var(--paper);
		padding: 5px 10px;
		border-radius: 999px;
		font-size: 11px;
		font-family: var(--mono);
		letter-spacing: 0.04em;
		pointer-events: none;
		opacity: 0;
		transition: opacity 200ms ease;
		z-index: 100;
	}
	.flashd.show {
		opacity: 1;
	}

	@media (max-width: 640px) {
		.shelf .group:nth-child(3),
		.shelf .group:nth-child(4) {
			display: none;
		}
	}
	@media (max-width: 560px) {
		.tmeta .sub {
			display: none;
		}
	}
</style>
