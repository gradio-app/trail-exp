<script lang="ts" module>
	export interface QueueItem {
		title: string;
		meta?: string;
		status?: 'unlabeled' | 'in-progress' | 'done' | 'flagged';
	}
</script>

<script lang="ts" generics="T extends QueueItem = QueueItem">
	import type { Snippet } from 'svelte';
	import { SvelteMap } from 'svelte/reactivity';

	// Dense-variant annotation queue. Layout:
	//   .qstrip   — 36px column with numbered dots, always visible
	//   .qdrawer  — 240px overlay that slides from the strip when expanded
	//   .scrim    — dims main area while drawer is open
	//   .main     — renders the active item via the `item` snippet
	// Item-level prev/next, filtering, and dropdown jump-to are still deferred
	// (see [[annotation-queue]] reqs).

	interface Props {
		items: T[];
		activeIndex: number;
		drawerOpen?: boolean;
		header?: string;
		item: Snippet<[T, number]>;
	}

	let {
		items,
		activeIndex = $bindable(),
		drawerOpen = $bindable(false),
		header,
		item
	}: Props = $props();

	const doneCount = $derived(items.filter((q) => q.status === 'done').length);
	const flaggedCount = $derived(items.filter((q) => q.status === 'flagged').length);
	const openCount = $derived(items.length - doneCount - flaggedCount);
	const headerLabel = $derived(header ?? `Queue · ${items.length}`);

	const rowEls = new SvelteMap<number, HTMLElement>();

	function registerRow(i: number) {
		return (el: HTMLElement) => {
			rowEls.set(i, el);
			return () => {
				if (rowEls.get(i) === el) rowEls.delete(i);
			};
		};
	}

	function activate(i: number) {
		if (i < 0 || i >= items.length) return;
		activeIndex = i;
	}

	function focusRow(i: number) {
		rowEls.get(i)?.focus();
	}

	function onKeydown(e: KeyboardEvent, i: number) {
		if (e.key === 'Enter' || e.key === ' ') {
			e.preventDefault();
			activate(i);
		} else if (e.key === 'ArrowDown') {
			e.preventDefault();
			const next = Math.min(items.length - 1, i + 1);
			activate(next);
			focusRow(next);
		} else if (e.key === 'ArrowUp') {
			e.preventDefault();
			const prev = Math.max(0, i - 1);
			activate(prev);
			focusRow(prev);
		}
	}

	function pad2(n: number): string {
		return String(n).padStart(2, '0');
	}

	function closeDrawer() {
		drawerOpen = false;
	}
</script>

<div class="qscaffold">
	<aside class="qstrip" onmouseleave={() => drawerOpen && closeDrawer()} role="presentation">
		<button
			class="qstrip-top"
			type="button"
			onclick={() => (drawerOpen = !drawerOpen)}
			title="Queue (Q)"
			aria-label={drawerOpen ? 'Close queue' : 'Open queue'}
		>
			{#if drawerOpen}
				<svg
					viewBox="0 0 24 24"
					width="12"
					height="12"
					fill="none"
					stroke="currentColor"
					stroke-width="1.5"
					stroke-linecap="round"
					stroke-linejoin="round"
					aria-hidden="true"
				>
					<path d="M6 6l12 12M18 6L6 18" />
				</svg>
			{:else}
				<svg
					viewBox="0 0 24 24"
					width="12"
					height="12"
					fill="none"
					stroke="currentColor"
					stroke-width="1.5"
					stroke-linecap="round"
					stroke-linejoin="round"
					aria-hidden="true"
				>
					<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01" />
				</svg>
			{/if}
		</button>
		<div class="qstrip-list">
			{#each items as it, i (i)}
				<button
					type="button"
					class="qsdot {i === activeIndex ? 'active' : ''}"
					onclick={() => activate(i)}
					title="{it.title} · {it.status ?? 'unlabeled'}"
				>
					{pad2(i + 1)}
					<span class="stat {it.status ?? 'unlabeled'}"></span>
				</button>
			{/each}
		</div>
		<div class="qstrip-foot">
			{doneCount}L<br />{openCount}O<br />{flaggedCount}F
		</div>
	</aside>

	<section class="main">
		{#if items.length === 0}
			<div class="empty">
				<span class="ds-eyebrow">empty queue</span>
			</div>
		{:else}
			{@render item(items[activeIndex], activeIndex)}
		{/if}

		<!-- svelte-ignore a11y_click_events_have_key_events -->
		<!-- svelte-ignore a11y_no_static_element_interactions -->
		<div class="scrim" class:on={drawerOpen} onclick={closeDrawer}></div>

		<aside class="qdrawer" class:open={drawerOpen}>
			<div class="qdrawer-head">
				<span class="ds-section-title">{headerLabel}</span>
				<button class="x" type="button" onclick={closeDrawer} aria-label="Close queue">
					<svg
						viewBox="0 0 24 24"
						width="12"
						height="12"
						fill="none"
						stroke="currentColor"
						stroke-width="1.5"
						stroke-linecap="round"
						stroke-linejoin="round"
						aria-hidden="true"
					>
						<path d="M6 6l12 12M18 6L6 18" />
					</svg>
				</button>
			</div>
			<div class="qd-list ds-scroll">
				{#each items as it, i (i)}
					<div
						{@attach registerRow(i)}
						class="qd-item {i === activeIndex ? 'active' : ''}"
						role="button"
						tabindex="0"
						aria-pressed={i === activeIndex}
						onclick={() => {
							activate(i);
							closeDrawer();
						}}
						onkeydown={(e) => onKeydown(e, i)}
					>
						<span class="qd-n">{pad2(i + 1)}</span>
						<div class="qd-body">
							<div class="qd-t">{it.title}</div>
							<div class="qd-m">
								<span class="ds-status-dot {it.status ?? 'unlabeled'}"></span>
								{#if it.meta}
									<span>{it.meta}</span>
								{/if}
							</div>
						</div>
					</div>
				{/each}
			</div>
			<div class="qdrawer-foot">
				{doneCount} LABELLED · {openCount} OPEN · {flaggedCount} FLAGGED
			</div>
		</aside>
	</section>
</div>

<style>
	.qscaffold {
		display: grid;
		grid-template-columns: 36px 1fr;
		flex: 1;
		min-height: 0;
		height: 100%;
		background: var(--paper);
		position: relative;
		overflow: hidden;
	}

	.qstrip {
		border-right: 1px solid var(--hair);
		background: var(--paper);
		display: flex;
		flex-direction: column;
		overflow: hidden;
		position: relative;
		z-index: 5;
	}
	.qstrip-top {
		height: 28px;
		border-bottom: 1px solid var(--hair);
		display: flex;
		align-items: center;
		justify-content: center;
		color: var(--graphite);
		cursor: pointer;
		background: transparent;
		border-left: 0;
		border-right: 0;
		border-top: 0;
		padding: 0;
	}
	.qstrip-top:hover {
		background: var(--paper-2);
		color: var(--ink);
	}
	.qstrip-list {
		flex: 1;
		overflow-y: auto;
		padding: 4px 0;
		display: flex;
		flex-direction: column;
		scrollbar-width: none;
	}
	.qstrip-list::-webkit-scrollbar {
		width: 0;
	}
	.qsdot {
		height: 28px;
		display: flex;
		align-items: center;
		justify-content: center;
		cursor: pointer;
		position: relative;
		color: var(--mute);
		font-family: var(--mono);
		font-size: 10px;
		background: transparent;
		border: 0;
		padding: 0;
	}
	.qsdot:hover {
		background: var(--paper-2);
		color: var(--ink);
	}
	.qsdot.active {
		background: var(--paper-3);
		color: var(--ink);
	}
	.qsdot.active::before {
		content: '';
		position: absolute;
		left: 0;
		top: 4px;
		bottom: 4px;
		width: 2px;
		background: var(--ink);
		border-radius: 0 2px 2px 0;
	}
	.qsdot .stat {
		position: absolute;
		right: 6px;
		top: 50%;
		transform: translateY(-50%);
		width: 5px;
		height: 5px;
		border-radius: 50%;
	}
	.qsdot .stat.unlabeled {
		background: var(--hair-2);
	}
	.qsdot .stat.in-progress {
		background: var(--amber);
	}
	.qsdot .stat.done {
		background: var(--sage);
	}
	.qsdot .stat.flagged {
		background: var(--plum);
	}
	.qstrip-foot {
		border-top: 1px solid var(--hair);
		padding: 6px 0;
		text-align: center;
		font-family: var(--mono);
		font-size: 9px;
		color: var(--mute);
		letter-spacing: 0.08em;
		line-height: 1.3;
	}

	.main {
		flex: 1;
		min-width: 0;
		overflow: hidden;
		display: flex;
		flex-direction: column;
		background: var(--paper-2);
		position: relative;
	}

	.scrim {
		position: absolute;
		inset: 0;
		background: oklch(0.18 0.01 60 / 0);
		pointer-events: none;
		transition: background 180ms ease;
		z-index: 7;
	}
	.scrim.on {
		background: oklch(0.18 0.01 60 / 0.18);
		pointer-events: auto;
	}

	.qdrawer {
		position: absolute;
		left: 0;
		top: 0;
		bottom: 0;
		width: 240px;
		max-width: calc(100% - 24px);
		background: var(--paper);
		border-right: 1px solid var(--hair-2);
		box-shadow: 4px 0 16px oklch(0.18 0.01 60 / 0.06);
		z-index: 8;
		display: flex;
		flex-direction: column;
		transform: translateX(-100%);
		opacity: 0;
		pointer-events: none;
		transition:
			transform 180ms cubic-bezier(0.4, 0, 0.2, 1),
			opacity 160ms ease;
	}
	.qdrawer.open {
		transform: translateX(0);
		opacity: 1;
		pointer-events: auto;
	}
	.qdrawer-head {
		height: 32px;
		padding: 0 10px 0 12px;
		border-bottom: 1px solid var(--hair);
		display: flex;
		align-items: center;
		justify-content: space-between;
	}
	.qdrawer-head .x {
		background: transparent;
		border: 0;
		color: var(--graphite);
		padding: 4px;
		border-radius: 3px;
		cursor: pointer;
		display: inline-flex;
	}
	.qdrawer-head .x:hover {
		background: var(--paper-2);
		color: var(--ink);
	}
	.qd-list {
		flex: 1;
		overflow-y: auto;
	}
	.qd-item {
		padding: 8px 12px;
		border-bottom: 1px solid var(--hair);
		cursor: pointer;
		display: flex;
		gap: 8px;
		align-items: flex-start;
		outline: none;
	}
	.qd-item:hover {
		background: var(--paper-2);
	}
	.qd-item:focus-visible {
		background: var(--paper-2);
		box-shadow: inset 0 0 0 1px var(--hair-2);
	}
	.qd-item.active {
		background: var(--paper-3);
	}
	.qd-n {
		font-family: var(--mono);
		font-size: 10px;
		color: var(--mute);
		width: 14px;
		flex: 0 0 14px;
		padding-top: 2px;
	}
	.qd-body {
		flex: 1;
		min-width: 0;
	}
	.qd-t {
		font-family: var(--serif);
		font-size: 12.5px;
		line-height: 1.3;
		color: var(--ink);
		margin-bottom: 2px;
	}
	.qd-m {
		font-family: var(--mono);
		font-size: 9.5px;
		color: var(--mute);
		display: flex;
		gap: 6px;
		align-items: center;
	}
	.qdrawer-foot {
		padding: 8px 12px;
		border-top: 1px solid var(--hair);
		font-family: var(--mono);
		font-size: 10px;
		color: var(--mute);
		letter-spacing: 0.04em;
	}

	.empty {
		flex: 1;
		display: flex;
		align-items: center;
		justify-content: center;
	}
</style>
