<script lang="ts">
	import { untrack } from 'svelte';
	import TrajectoryViewer from './TrajectoryViewer.svelte';
	import { SAMPLE_CATEGORIES } from './sample';
	import type { EditAnnotation, Span, TraceAnnotation, Trajectory } from './types';

	// Per-item annotation host. The +page-level dispatcher owns a Map keyed by
	// the queue item's index; this host pulls the current entry into local
	// `$state`, binds it into TrajectoryViewer, and writes it back to the map
	// via $effect so navigating away preserves work.
	//
	// Re-mount this on activeIndex change ({#key activeIndex} in parent) so
	// we don't carry one item's spans into another's session.

	interface Props {
		index: number;
		trajectory: Trajectory;
		spansByItem: Map<number, Span[]>;
		overallByItem: Map<number, TraceAnnotation>;
		editsByItem: Map<number, EditAnnotation[]>;
	}

	let { index, trajectory, spansByItem, overallByItem, editsByItem }: Props = $props();

	// Snapshot the initial values from the parent's Map. We intentionally use
	// untrack so the lint doesn't fire — this component is re-keyed on index
	// change by the parent, so reading the initial value is correct here.
	let spans = $state<Span[]>(untrack(() => spansByItem.get(index) ?? []));
	let overall = $state<TraceAnnotation>(untrack(() => overallByItem.get(index) ?? {}));
	let edits = $state<EditAnnotation[]>(untrack(() => editsByItem.get(index) ?? []));

	$effect(() => {
		spansByItem.set(index, spans);
	});
	$effect(() => {
		overallByItem.set(index, overall);
	});
	$effect(() => {
		editsByItem.set(index, edits);
	});
</script>

<TrajectoryViewer {trajectory} bind:spans bind:overall bind:edits categories={SAMPLE_CATEGORIES} />
