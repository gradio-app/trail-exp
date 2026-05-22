<script lang="ts">
	interface Props {
		observation: unknown;
	}

	let { observation }: Props = $props();

	// Pretty-print structured values; pass strings through verbatim. This is a
	// fixed (non-collapsible) panel — observations are step-level and worth
	// keeping visible alongside the tool calls that produced them.
	const body = $derived.by(() => {
		if (typeof observation === 'string') return observation;
		try {
			return JSON.stringify(observation, null, 2);
		} catch {
			return String(observation);
		}
	});
</script>

<div class="observation">
	<div class="header">observation</div>
	<div class="body">{body}</div>
</div>

<style>
	.observation {
		margin-top: 6px;
		border: 1px solid var(--hair);
		border-radius: var(--r-md);
		background: var(--paper);
		overflow: hidden;
		font-family: var(--mono);
		font-size: 11.5px;
	}
	.observation .header {
		padding: 8px 12px;
		color: var(--graphite);
		font-family: var(--mono);
		font-size: 11.5px;
		letter-spacing: 0.04em;
		user-select: none;
	}
	.observation .body {
		border-top: 1px solid var(--hair);
		padding: 10px 14px;
		background: var(--paper-3);
		color: var(--ink-2);
		font-size: 11.5px;
		line-height: 1.55;
		white-space: pre-wrap;
	}
</style>
