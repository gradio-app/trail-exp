<script lang="ts">
	import '$lib/styles/design-system.css';
	import TrajectoryViewer from '$lib/components/trajectory-viewer/TrajectoryViewer.svelte';
	import {
		SAMPLE_CATEGORIES,
		SAMPLE_QUEUE,
		SAMPLE_SPANS,
		SAMPLE_TRAJECTORY
	} from '$lib/components/trajectory-viewer/sample';
	import type {
		EditAnnotation,
		Span,
		TraceAnnotation
	} from '$lib/components/trajectory-viewer/types';

	// Inline icon paths — ported from the prototype's shared/icons.js
	// (24px viewBox, 1.5 stroke, currentColor).
	const ICON_PATHS: Record<string, string> = {
		chevron: 'M9 6l6 6-6 6',
		chevronLeft: 'M15 6l-6 6 6 6',
		check: 'M5 12l5 5L20 7',
		x: 'M6 6l12 12M18 6L6 18',
		flag: 'M5 4v17M5 4h11l-2 4 2 4H5',
		filter: 'M3 5h18M6 12h12M10 19h4'
	};

	let activeQueueId = $state(SAMPLE_QUEUE[0].id);
	let spans = $state<Span[]>([...SAMPLE_SPANS]);
	let overall = $state<TraceAnnotation>({ outcome: 'resolved', quality: 4, notes: '' });
	let edits = $state<EditAnnotation[]>([]);

	const idx = $derived(SAMPLE_QUEUE.findIndex((q) => q.id === activeQueueId));
	const traceFieldCount = $derived(Object.values(overall).filter(Boolean).length);

	function navigate(dir: 1 | -1) {
		const next = (idx + dir + SAMPLE_QUEUE.length) % SAMPLE_QUEUE.length;
		activeQueueId = SAMPLE_QUEUE[next].id;
	}
</script>

{#snippet icon(name: string, size = 14)}
	<svg
		width={size}
		height={size}
		viewBox="0 0 24 24"
		fill="none"
		stroke="currentColor"
		stroke-width="1.5"
		stroke-linecap="round"
		stroke-linejoin="round"
		style="flex-shrink: 0;"
		aria-hidden="true"
	>
		<path d={ICON_PATHS[name] ?? ''} />
	</svg>
{/snippet}

<header class="topbar">
	<span class="brand">Label-explore</span>
	<div class="crumb">
		<span>01 · Threaded trace</span>
		<span class="sep">/</span>
		<span class="crumb-id">{SAMPLE_TRAJECTORY.id}</span>
	</div>
	<div class="actions">
		<button class="ds-btn ghost" onclick={() => navigate(-1)}>
			{@render icon('chevronLeft')} Prev
		</button>
		<span class="counter">{idx + 1} / {SAMPLE_QUEUE.length}</span>
		<button class="ds-btn ghost" onclick={() => navigate(1)}>
			Next {@render icon('chevron')}
		</button>
		<span class="gap"></span>
		<button class="ds-btn">{@render icon('flag')} Flag</button>
		<button class="ds-btn primary">{@render icon('check')} Mark done</button>
	</div>
</header>

<div class="scaffold">
	<aside class="rail">
		<div class="rail-header">
			<span class="ds-section-title">Queue · {SAMPLE_QUEUE.length} items</span>
			<button class="ds-btn ghost" title="Filter" aria-label="Filter">
				{@render icon('filter')}
			</button>
		</div>
		<div class="rail-scroll ds-scroll">
			{#each SAMPLE_QUEUE as q (q.id)}
				<button
					type="button"
					class="queue-item"
					class:active={q.id === activeQueueId}
					onclick={() => (activeQueueId = q.id)}
				>
					<div class="qt">{q.title}</div>
					<div class="qm">
						<span class="ds-status-dot {q.status}"></span>
						<span>{q.meta}</span>
					</div>
				</button>
			{/each}
		</div>
		<div class="rail-footer">2 LABELLED · 4 OPEN · 1 FLAGGED</div>
	</aside>

	<section class="focus-column">
		<div class="viewer-slot">
			<TrajectoryViewer
				trajectory={SAMPLE_TRAJECTORY}
				bind:spans
				bind:overall
				bind:edits
				categories={SAMPLE_CATEGORIES}
			/>
		</div>
		<div class="footer-bar">
			<div class="group">
				<span class="ds-kbd">⌘</span><span class="ds-kbd">↵</span><span>save &amp; next</span>
			</div>
			<div class="group"><span class="ds-kbd">L</span><span>add label</span></div>
			<div class="group"><span class="ds-kbd">F</span><span>flag</span></div>
			<div class="group"><span class="ds-kbd">/</span><span>search</span></div>
			<div class="group right">
				{spans.length} spans · {traceFieldCount} trace fields
			</div>
		</div>
	</section>
</div>

<style>
	.topbar {
		height: var(--topbar-h);
		border-bottom: 1px solid var(--hair);
		display: flex;
		align-items: center;
		padding: 0 14px;
		gap: 14px;
		background: var(--paper);
		position: relative;
		z-index: 10;
	}
	.brand {
		font-family: var(--serif);
		font-style: italic;
		font-size: 15px;
		letter-spacing: 0.01em;
		color: var(--ink);
	}
	.crumb {
		display: flex;
		gap: 6px;
		align-items: center;
		font-size: 12px;
		color: var(--graphite);
	}
	.crumb .sep {
		color: var(--hair-2);
	}
	.crumb-id {
		color: var(--ink-2);
		font-family: var(--mono);
		font-size: 11px;
	}
	.actions {
		margin-left: auto;
		display: flex;
		gap: 4px;
		align-items: center;
	}
	.counter {
		font-family: var(--mono);
		font-size: 11px;
		color: var(--graphite);
		padding: 0 6px;
	}
	.gap {
		width: 10px;
	}

	.scaffold {
		display: grid;
		grid-template-columns: var(--scaffold-rail) 1fr;
		height: calc(100vh - var(--topbar-h));
		overflow: hidden;
	}

	.rail {
		border-right: 1px solid var(--hair);
		background: var(--paper);
		display: flex;
		flex-direction: column;
		min-height: 0;
	}
	.rail-header {
		height: 38px;
		padding: 0 14px;
		display: flex;
		align-items: center;
		justify-content: space-between;
		border-bottom: 1px solid var(--hair);
		flex: 0 0 auto;
	}
	.rail-scroll {
		flex: 1;
		min-height: 0;
	}
	.rail-footer {
		padding: 10px 14px;
		border-top: 1px solid var(--hair);
		font-family: var(--mono);
		font-size: 10px;
		color: var(--mute);
		letter-spacing: 0.04em;
		flex: 0 0 auto;
	}

	.queue-item {
		width: 100%;
		text-align: left;
		padding: 10px 14px;
		border: 0;
		border-bottom: 1px solid var(--hair);
		background: transparent;
		cursor: pointer;
		display: flex;
		flex-direction: column;
		gap: 4px;
		position: relative;
		font: inherit;
		color: inherit;
	}
	.queue-item:hover {
		background: var(--paper-2);
	}
	.queue-item.active {
		background: var(--paper-3);
	}
	.queue-item.active::before {
		content: '';
		position: absolute;
		left: 0;
		top: 0;
		bottom: 0;
		width: 2px;
		background: var(--ink);
	}
	.queue-item .qt {
		font-family: var(--serif);
		font-size: 13px;
		line-height: 1.3;
		color: var(--ink);
		text-wrap: pretty;
	}
	.queue-item .qm {
		display: flex;
		gap: 8px;
		align-items: center;
		font-family: var(--mono);
		font-size: 10px;
		color: var(--mute);
	}

	.focus-column {
		display: flex;
		flex-direction: column;
		min-width: 0;
		min-height: 0;
		background: var(--paper-2);
		overflow: hidden;
	}
	.viewer-slot {
		flex: 1;
		min-height: 0;
		display: flex;
		overflow: hidden;
	}

	.footer-bar {
		height: 40px;
		border-top: 1px solid var(--hair);
		background: var(--paper);
		display: flex;
		align-items: center;
		padding: 0 16px;
		gap: 14px;
		font-family: var(--mono);
		font-size: 11px;
		color: var(--graphite);
		flex: 0 0 auto;
	}
	.footer-bar .group {
		display: flex;
		gap: 8px;
		align-items: center;
	}
	.footer-bar .group + .group::before {
		content: '';
		width: 1px;
		height: 14px;
		background: var(--hair);
		margin-right: 6px;
	}
	.footer-bar .group.right {
		margin-left: auto;
	}
</style>
