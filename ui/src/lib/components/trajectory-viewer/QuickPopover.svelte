<script lang="ts">
	import type { SpanTone } from './types';

	interface Props {
		x: number;
		y: number;
		onPick: (tone: SpanTone) => void;
		onCancel: () => void;
	}

	let { x, y, onPick, onCancel }: Props = $props();

	// Clamp the popover so it stays in the viewport.
	const W = 232;
	const left = $derived(
		Math.max(
			8,
			Math.min((typeof window !== 'undefined' ? window.innerWidth : 1024) - W - 8, x - W / 2)
		)
	);
	const top = $derived(Math.max(40, y - 38));

	function stop(e: Event) {
		e.stopPropagation();
	}
</script>

<!-- svelte-ignore a11y_click_events_have_key_events -->
<div
	class="popover"
	style:left="{left}px"
	style:top="{top}px"
	role="toolbar"
	tabindex="-1"
	aria-label="Quick label"
	onmousedown={stop}
	onclick={stop}
>
	<button type="button" onclick={() => onPick('amber')}>Capability</button>
	<button type="button" onclick={() => onPick('sage')}>Tone</button>
	<button type="button" onclick={() => onPick('plum')}>Safety</button>
	<div class="sep"></div>
	<button type="button" aria-label="Cancel" onclick={onCancel}>×</button>
</div>

<style>
	.popover {
		position: fixed;
		background: var(--paper);
		border: 1px solid var(--hair-2);
		border-radius: 6px;
		box-shadow: 0 8px 24px oklch(0.18 0.01 60 / 0.1);
		padding: 3px;
		display: flex;
		gap: 1px;
		z-index: 50;
	}
	.popover button {
		border: 0;
		background: transparent;
		padding: 4px 8px;
		border-radius: 3px;
		font-size: 11px;
		color: var(--ink-2);
		font-family: inherit;
		cursor: pointer;
	}
	.popover button:hover {
		background: var(--paper-3);
	}
	.popover .sep {
		width: 1px;
		background: var(--hair);
		margin: 3px 1px;
	}
</style>
