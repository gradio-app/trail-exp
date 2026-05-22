<script lang="ts">
	import type { Category, Span } from './types';

	// Dense-variant span editor — a bottom-sliding sheet that overlays the
	// trace when an active span is selected. Trace-level annotations (outcome,
	// quality) live in the sticky TraceMeta header in TrajectoryViewer; this
	// component only handles the per-span editor.

	interface Props {
		span: Span | null;
		categories: Category[];
		onUpdateSpan: (id: string, patch: Partial<Span>) => void;
		onDeleteSpan: (id: string) => void;
		onClose: () => void;
	}

	let { span, categories, onUpdateSpan, onDeleteSpan, onClose }: Props = $props();

	const activeCategoryTones = $derived(
		span ? (categories.find((c) => c.key === span.category)?.tones ?? []) : []
	);

	const SCALE = [1, 2, 3, 4, 5] as const;
</script>

<div class="sheet" class:open={span !== null} aria-hidden={span === null}>
	{#if span}
		<div class="sheet-head">
			<span class="pin-bg">{span.pin}</span>
			<div class="q">{span.text}</div>
			<button class="x" type="button" onclick={onClose} title="Close">
				<svg
					viewBox="0 0 24 24"
					width="13"
					height="13"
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
		<div class="sheet-body ds-scroll">
			<div class="grp">
				<div class="grp-lbl">Category</div>
				<div class="chips">
					{#each categories as c (c.key)}
						<button
							type="button"
							class="chip {c.key === span.category ? 'on' : ''}"
							onclick={() => onUpdateSpan(span.id, { category: c.key })}
						>
							{c.label}
						</button>
					{/each}
				</div>
			</div>
			{#if activeCategoryTones.length > 0}
				<div class="grp">
					<div class="grp-lbl">Value</div>
					<div class="chips">
						{#each activeCategoryTones as t (t)}
							<button
								type="button"
								class="chip {t === span.value ? 'on' : ''}"
								onclick={() => onUpdateSpan(span.id, { value: t })}
							>
								{t}
							</button>
						{/each}
					</div>
				</div>
			{/if}
			<div class="grp">
				<div class="grp-lbl">Severity</div>
				<div class="scaled">
					{#each SCALE as n (n)}
						<button
							type="button"
							class="pip {n === span.severity ? 'on' : ''}"
							onclick={() => onUpdateSpan(span.id, { severity: n })}
						>
							{n}
						</button>
					{/each}
				</div>
			</div>
			<div class="grp" style="margin-bottom: 4px">
				<div class="grp-lbl">Rationale</div>
				<textarea
					class="ta"
					placeholder="Why this label? (optional)"
					value={span.rationale ?? ''}
					oninput={(e) =>
						onUpdateSpan(span.id, {
							rationale: (e.currentTarget as HTMLTextAreaElement).value
						})}
				></textarea>
			</div>
		</div>
		<div class="sheet-foot">
			<button class="ghostbtn danger" type="button" onclick={() => onDeleteSpan(span.id)}>
				<svg
					viewBox="0 0 24 24"
					width="11"
					height="11"
					fill="none"
					stroke="currentColor"
					stroke-width="1.5"
					stroke-linecap="round"
					stroke-linejoin="round"
					aria-hidden="true"
				>
					<path d="M6 6l12 12M18 6L6 18" />
				</svg>
				Remove
			</button>
			<button class="ghostbtn" style="margin-left: auto" type="button" onclick={onClose}>
				Done
			</button>
		</div>
	{/if}
</div>

<style>
	.sheet {
		position: absolute;
		left: 0;
		right: 0;
		bottom: 0;
		background: var(--paper);
		border-top: 1px solid var(--hair-2);
		box-shadow: 0 -6px 16px oklch(0.18 0.01 60 / 0.06);
		z-index: 12;
		display: flex;
		flex-direction: column;
		transform: translateY(100%);
		transition: transform 220ms cubic-bezier(0.4, 0, 0.2, 1);
		max-height: 62%;
	}
	.sheet.open {
		transform: translateY(0);
	}
	.sheet-head {
		flex: 0 0 auto;
		padding: 8px 10px 6px 12px;
		border-bottom: 1px solid var(--hair);
		display: flex;
		align-items: center;
		gap: 8px;
	}
	.pin-bg {
		width: 18px;
		height: 18px;
		border-radius: 50%;
		background: var(--paper);
		border: 1px solid var(--graphite);
		font-family: var(--mono);
		font-size: 9px;
		color: var(--graphite);
		display: inline-flex;
		align-items: center;
		justify-content: center;
		flex: 0 0 auto;
	}
	.q {
		flex: 1;
		min-width: 0;
		font-family: var(--serif);
		font-style: italic;
		font-size: 12px;
		color: var(--ink-2);
		line-height: 1.3;
		overflow: hidden;
		display: -webkit-box;
		-webkit-line-clamp: 2;
		line-clamp: 2;
		-webkit-box-orient: vertical;
	}
	.q::before {
		content: '“';
		color: var(--mute);
	}
	.q::after {
		content: '”';
		color: var(--mute);
	}
	.x {
		background: transparent;
		border: 0;
		color: var(--graphite);
		padding: 4px;
		border-radius: 3px;
		cursor: pointer;
		display: inline-flex;
	}
	.x:hover {
		background: var(--paper-2);
		color: var(--ink);
	}

	.sheet-body {
		flex: 1;
		overflow-y: auto;
		padding: 8px 12px 12px;
	}
	.grp {
		margin-bottom: 10px;
	}
	.grp-lbl {
		font-family: var(--mono);
		font-size: 9px;
		letter-spacing: 0.1em;
		text-transform: uppercase;
		color: var(--mute);
		margin-bottom: 5px;
	}
	.chips {
		display: flex;
		flex-wrap: wrap;
		gap: 4px;
	}
	.chip {
		padding: 3px 8px;
		border: 1px solid var(--hair);
		border-radius: 999px;
		font-size: 11px;
		background: var(--paper);
		color: var(--ink-2);
		cursor: pointer;
		transition: all 120ms ease;
		line-height: 1.3;
	}
	.chip:hover {
		border-color: var(--graphite);
	}
	.chip.on {
		background: var(--ink);
		color: var(--paper);
		border-color: var(--ink);
	}
	.scaled {
		display: flex;
		gap: 3px;
	}
	.scaled .pip {
		flex: 1;
		height: 22px;
		border: 1px solid var(--hair);
		border-radius: 3px;
		background: var(--paper);
		font-family: var(--mono);
		font-size: 10.5px;
		color: var(--graphite);
		cursor: pointer;
	}
	.scaled .pip:hover {
		background: var(--paper-2);
	}
	.scaled .pip.on {
		background: var(--ink);
		color: var(--paper);
		border-color: var(--ink);
	}
	.ta {
		width: 100%;
		padding: 5px 7px;
		border: 1px solid var(--hair);
		border-radius: 4px;
		background: var(--paper);
		color: inherit;
		outline: none;
		font-family: var(--serif);
		font-size: 12.5px;
		line-height: 1.4;
		resize: vertical;
		min-height: 40px;
	}
	.ta:focus {
		border-color: var(--ink);
	}
	.sheet-foot {
		flex: 0 0 auto;
		border-top: 1px solid var(--hair);
		padding: 6px 10px;
		display: flex;
		gap: 6px;
		background: var(--paper-2);
	}
	.ghostbtn {
		height: 24px;
		padding: 0 8px;
		border: 1px solid var(--hair);
		background: var(--paper);
		border-radius: 4px;
		font-size: 11px;
		color: var(--ink-2);
		display: inline-flex;
		align-items: center;
		gap: 4px;
		cursor: pointer;
	}
	.ghostbtn:hover {
		background: var(--paper-3);
	}
	.ghostbtn.danger {
		color: var(--plum-ink);
	}
</style>
