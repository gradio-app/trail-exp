<script lang="ts">
	import '$lib/styles/design-system.css';
	import { SvelteMap } from 'svelte/reactivity';
	import { onMount } from 'svelte';
	import TrajectoryViewer from '$lib/components/trajectory-viewer/TrajectoryViewer.svelte';
	import QueueItemHost from '$lib/components/trajectory-viewer/QueueItemHost.svelte';
	import AnnotationQueue, {
		type QueueItem
	} from '$lib/components/annotation-queue/AnnotationQueue.svelte';
	import { SAMPLE_CATEGORIES } from '$lib/components/trajectory-viewer/sample';
	import type {
		EditAnnotation,
		Span,
		Step,
		TraceAnnotation,
		Trajectory
	} from '$lib/components/trajectory-viewer/types';
	import { flush, mutate, subscribeStatus, type PathStatus } from '$lib/sync';
	import { fetchStatus, postComplete, type Blocker } from '$lib/complete';
	import { notifyCompleted, notifyPreferredSize } from '$lib/mcp-ui';
	import { sessionApiPath } from '$lib/session-api';

	type ComponentId =
		| 'text'
		| 'markdown'
		| 'slider'
		| 'numeric'
		| 'boolean'
		| 'single-select'
		| 'multi-select'
		| 'nested-form'
		| 'stacked-list'
		| 'trajectory-viewer'
		| 'annotation-queue';

	interface FieldSchema {
		title?: string;
		description?: string;
		properties?: Record<string, FieldSchema>;
		items?: FieldSchema;
		$ref?: string;
		'x-trail'?: {
			component?: ComponentId;
			label?: string;
			field_order?: string[];
			[k: string]: unknown;
		};
		[k: string]: unknown;
	}

	interface SchemaDoc {
		title?: string;
		description?: string;
		properties?: Record<string, FieldSchema>;
		$defs?: Record<string, FieldSchema>;
		'x-trail'?: {
			field_order?: string[];
			label?: string;
			[k: string]: unknown;
		};
		[k: string]: unknown;
	}

	// Extended trace-level annotation: the dense top bar exposes a Flag toggle
	// that round-trips through the existing `_ui_annotations.overall` blob.
	interface OverallExt extends TraceAnnotation {
		flag?: boolean;
	}

	let schema = $state<SchemaDoc | null>(null);
	let sessionState = $state<Record<string, unknown> | null>(null);
	let error = $state<string | null>(null);

	let completed = $state(false);
	let submitting = $state(false);
	let blockers = $state<Blocker[]>([]);
	let completeError = $state<string | null>(null);
	let sessionId = $state('');

	let spans = $state<Span[]>([]);
	let overall = $state<OverallExt>({});
	let edits = $state<EditAnnotation[]>([]);

	const spansByItem = new SvelteMap<number, Span[]>();
	const overallByItem = new SvelteMap<number, OverallExt>();
	const editsByItem = new SvelteMap<number, EditAnnotation[]>();

	let activeIndex = $state(0);
	let drawerOpen = $state(false);

	const ANNOTATIONS_PATH = '_ui_annotations';
	let annotationStatus = $state<PathStatus>({ status: 'idle', message: null });

	let loaded = $state(false);
	let lastSentJson: string | null = null;

	interface PersistedItem {
		spans?: Span[];
		overall?: OverallExt;
		edits?: EditAnnotation[];
	}

	interface PersistedAnnotations {
		activeIndex?: number;
		spans?: Span[];
		overall?: OverallExt;
		edits?: EditAnnotation[];
		byItem?: Record<string, PersistedItem>;
	}

	function buildAnnotationsBlob(): PersistedAnnotations {
		const byItem: Record<string, PersistedItem> = {};
		for (const [i, v] of spansByItem) {
			if (v.length > 0) (byItem[String(i)] ||= {}).spans = v;
		}
		for (const [i, v] of overallByItem) {
			if (Object.keys(v).length > 0) (byItem[String(i)] ||= {}).overall = v;
		}
		for (const [i, v] of editsByItem) {
			if (v.length > 0) (byItem[String(i)] ||= {}).edits = v;
		}
		return {
			activeIndex,
			spans,
			overall,
			edits,
			byItem
		};
	}

	function seedFromPersisted(st: Record<string, unknown>): void {
		const raw = st[ANNOTATIONS_PATH];
		if (!raw || typeof raw !== 'object') return;
		const p = raw as PersistedAnnotations;
		if (Array.isArray(p.spans)) spans = p.spans;
		if (p.overall && typeof p.overall === 'object') overall = p.overall;
		if (Array.isArray(p.edits)) edits = p.edits;
		if (typeof p.activeIndex === 'number' && Number.isFinite(p.activeIndex)) {
			activeIndex = p.activeIndex;
		}
		if (p.byItem && typeof p.byItem === 'object') {
			for (const [k, v] of Object.entries(p.byItem)) {
				const i = Number(k);
				if (!Number.isInteger(i) || !v || typeof v !== 'object') continue;
				if (Array.isArray(v.spans)) spansByItem.set(i, v.spans);
				if (v.overall && typeof v.overall === 'object') overallByItem.set(i, v.overall);
				if (Array.isArray(v.edits)) editsByItem.set(i, v.edits);
			}
		}
	}

	onMount(() => {
		const unsub = subscribeStatus((snap) => {
			annotationStatus = snap.get(ANNOTATIONS_PATH) ?? { status: 'idle', message: null };
		});
		const onBeforeUnload = () => flush();
		const onVisibility = () => {
			if (document.visibilityState === 'hidden') flush();
		};
		window.addEventListener('beforeunload', onBeforeUnload);
		document.addEventListener('visibilitychange', onVisibility);
		return () => {
			unsub();
			window.removeEventListener('beforeunload', onBeforeUnload);
			document.removeEventListener('visibilitychange', onVisibility);
		};
	});

	$effect(() => {
		(async () => {
			try {
				const [schemaRes, stateRes, status] = await Promise.all([
					fetch(sessionApiPath('/schema')),
					fetch(sessionApiPath('/state')),
					fetchStatus()
				]);
				if (!schemaRes.ok) throw new Error(`${sessionApiPath('/schema')} → ${schemaRes.status}`);
				if (!stateRes.ok) throw new Error(`${sessionApiPath('/state')} → ${stateRes.status}`);
				const [s, st] = await Promise.all([schemaRes.json(), stateRes.json()]);
				schema = s as SchemaDoc;
				sessionState = st as Record<string, unknown>;
				completed = status.completed;
				sessionId = status.session_id;
				seedFromPersisted(sessionState);
				lastSentJson = JSON.stringify(buildAnnotationsBlob());
				loaded = true;
			} catch (e) {
				error = e instanceof Error ? e.message : String(e);
			}
		})();
	});

	$effect(() => {
		if (!loaded) return;
		notifyPreferredSize();
		const id = requestAnimationFrame(() => notifyPreferredSize());
		return () => cancelAnimationFrame(id);
	});

	async function clickDone(): Promise<void> {
		if (submitting || completed) return;
		submitting = true;
		completeError = null;
		blockers = [];
		try {
			flush();
			await new Promise((r) => setTimeout(r, 0));
			const result = await postComplete();
			if (result.success) {
				completed = true;
				notifyCompleted(sessionId);
			} else {
				blockers = result.blockers;
			}
		} catch (e) {
			completeError = e instanceof Error ? e.message : String(e);
		} finally {
			submitting = false;
		}
	}

	function dismissBlockers(): void {
		blockers = [];
		completeError = null;
	}

	function toggleFlag(): void {
		overall = { ...overall, flag: !overall.flag };
	}

	const doneDisabled = $derived(submitting || completed);

	const annotationsJson = $derived.by<string>(() => JSON.stringify(buildAnnotationsBlob()));

	$effect(() => {
		const json = annotationsJson;
		if (!loaded) return;
		if (json === lastSentJson) return;
		lastSentJson = json;
		const snapshot = JSON.parse(json);
		mutate(ANNOTATIONS_PATH, () => snapshot, { debounce: true });
	});

	function fieldOrderOf(node: FieldSchema | SchemaDoc): string[] {
		const order = node['x-trail']?.field_order;
		if (Array.isArray(order) && order.length > 0) return order;
		return Object.keys(node.properties ?? {});
	}

	function resolveSchemaNode(
		node: FieldSchema | undefined,
		root: SchemaDoc | null
	): FieldSchema | null {
		if (!node || !root) return null;
		if (node.properties) return node;
		const ref = node.$ref;
		if (typeof ref === 'string' && ref.startsWith('#/$defs/')) {
			const name = ref.slice('#/$defs/'.length);
			return root.$defs?.[name] ?? null;
		}
		return null;
	}

	const fieldOrder = $derived<string[]>(schema ? fieldOrderOf(schema) : []);

	interface ResolvedField {
		name: string;
		component: ComponentId | string | undefined;
		field: FieldSchema;
		value: unknown;
	}

	const fields = $derived.by<ResolvedField[]>(() => {
		if (!schema) return [];
		const props = schema.properties ?? {};
		return fieldOrder
			.filter((name) => name in props)
			.map((name) => ({
				name,
				component: props[name]['x-trail']?.component,
				field: props[name],
				value: sessionState ? sessionState[name] : undefined
			}));
	});

	const queueField = $derived(fields.find((f) => f.component === 'annotation-queue') ?? null);
	const isSoloQueue = $derived(fields.length === 1 && queueField !== null);

	const trajectoryFields = $derived(fields.filter((f) => f.component === 'trajectory-viewer'));
	const isSoloTrajectory = $derived(
		fields.length === 1 && trajectoryFields.length === 1 && queueField === null
	);

	const sessionTitle = $derived(
		schema?.['x-trail']?.label ??
			(typeof schema?.title === 'string' ? schema.title : undefined) ??
			'trail session'
	);
	const schemaTitleLabel = $derived(typeof schema?.title === 'string' ? schema.title : '');

	function buildTrajectory(field: ResolvedField): Trajectory {
		const steps = Array.isArray(field.value) ? (field.value as Step[]) : [];
		const label = (field.field['x-trail']?.label as string | undefined) ?? undefined;
		return {
			id: (typeof schema?.title === 'string' && schema.title) || 'trail-session',
			title: label ?? (typeof schema?.title === 'string' ? schema.title : field.name) ?? field.name,
			meta: `${steps.length} steps`,
			steps
		};
	}

	function findTrajectoryFieldName(itemSchema: FieldSchema | null): string | null {
		if (!itemSchema) return null;
		const props = itemSchema.properties ?? {};
		const order = fieldOrderOf(itemSchema);
		for (const name of order) {
			if (name in props && props[name]['x-trail']?.component === 'trajectory-viewer') return name;
		}
		return null;
	}

	const itemSchema = $derived<FieldSchema | null>(
		queueField ? resolveSchemaNode(queueField.field.items, schema) : null
	);

	const queueItemsRaw = $derived.by<Record<string, unknown>[]>(() => {
		if (!queueField) return [];
		const v = queueField.value;
		return Array.isArray(v) ? (v as Record<string, unknown>[]) : [];
	});

	const trajectoryFieldName = $derived(findTrajectoryFieldName(itemSchema));

	const queueItems = $derived<QueueItem[]>(
		queueItemsRaw.map((it, i) => {
			const rawTitle = typeof it.title === 'string' ? it.title : null;
			const rawId = typeof it.id === 'string' ? it.id : null;
			const title = rawTitle ?? rawId ?? `Item ${i + 1}`;

			let meta: string | undefined;
			const rawMeta = typeof it.meta === 'string' ? it.meta : null;
			if (rawMeta) {
				meta = rawMeta;
			} else if (trajectoryFieldName) {
				const steps = it[trajectoryFieldName];
				if (Array.isArray(steps)) meta = `${steps.length} steps`;
			}

			// Derive a soft status from per-item annotations: flagged → flagged,
			// any annotation present → in-progress, otherwise unlabeled.
			const itemOverall = overallByItem.get(i);
			const itemSpans = spansByItem.get(i);
			const itemEdits = editsByItem.get(i);
			let status: QueueItem['status'] = 'unlabeled';
			if (itemOverall?.flag) {
				status = 'flagged';
			} else if (
				(itemSpans && itemSpans.length > 0) ||
				(itemEdits && itemEdits.length > 0) ||
				(itemOverall && Object.keys(itemOverall).length > 0)
			) {
				status = 'in-progress';
			}

			return { title, meta, status };
		})
	);

	function buildQueueItemTrajectory(item: Record<string, unknown>, index: number): Trajectory {
		const stepsField = trajectoryFieldName;
		const steps = stepsField && Array.isArray(item[stepsField]) ? (item[stepsField] as Step[]) : [];
		const itemTitle = typeof item.title === 'string' ? item.title : null;
		const itemId = typeof item.id === 'string' ? item.id : null;
		return {
			id: itemId ?? `item-${index}`,
			title: itemTitle ?? itemId ?? `Item ${index + 1}`,
			meta: `${steps.length} steps`,
			steps
		};
	}

	function prevItem() {
		if (queueItems.length === 0) return;
		activeIndex = (activeIndex - 1 + queueItems.length) % queueItems.length;
	}
	function nextItem() {
		if (queueItems.length === 0) return;
		activeIndex = (activeIndex + 1) % queueItems.length;
	}

	// Global keyboard shortcuts. Mirror the dense prototype: Q toggles the
	// queue drawer; J/K nav prev/next; Esc closes drawer; ignore when typing.
	function onKeydown(e: KeyboardEvent) {
		const tag = (e.target as HTMLElement | null)?.tagName;
		if (
			tag === 'TEXTAREA' ||
			tag === 'INPUT' ||
			(e.target as HTMLElement | null)?.isContentEditable
		) {
			return;
		}
		if (e.metaKey || e.ctrlKey || e.altKey) return;
		const k = e.key.toLowerCase();
		if (k === 'q' && isSoloQueue) {
			e.preventDefault();
			drawerOpen = !drawerOpen;
		} else if (k === 'j' && isSoloQueue) {
			e.preventDefault();
			prevItem();
		} else if (k === 'k' && isSoloQueue) {
			e.preventDefault();
			nextItem();
		} else if (e.key === 'Escape') {
			if (drawerOpen) {
				e.preventDefault();
				drawerOpen = false;
			}
		}
	}
</script>

<svelte:window onkeydown={onKeydown} />

{#snippet syncPill(s: PathStatus)}
	{#if s.status === 'syncing'}
		<span class="sync-pill syncing" title="syncing…">
			<span class="dot"></span>
			syncing
		</span>
	{:else if s.status === 'invalid'}
		<span class="sync-pill invalid" title={s.message ?? 'validation failed'}>
			<span class="dot"></span>
			{s.message ?? 'invalid'}
		</span>
	{:else if s.status === 'error'}
		<span class="sync-pill error" title={s.message ?? 'error'}>
			<span class="dot"></span>
			{s.message ?? 'not saved'}
		</span>
	{:else}
		<span class="sync-pill idle" title="saved">
			<span class="dot"></span>
			saved
		</span>
	{/if}
{/snippet}

{#snippet doneControl()}
	{#if completed}
		<span class="completed-badge" title="Session is completed; no further edits accepted.">
			<span class="dot"></span>
			Done
		</span>
	{:else}
		<button
			class="btn primary"
			type="button"
			onclick={clickDone}
			disabled={doneDisabled}
			title="Mark done"
			aria-label="Mark done"
		>
			{#if submitting}
				<span class="submitting">…</span>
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
					<path d="M5 12l5 5L20 7" />
				</svg>
			{/if}
		</button>
	{/if}
{/snippet}

{#snippet flagControl()}
	<button
		class="btn"
		class:on={overall.flag === true}
		type="button"
		onclick={toggleFlag}
		title={overall.flag ? 'Unflag' : 'Flag'}
		aria-label={overall.flag ? 'Unflag trace' : 'Flag trace'}
		aria-pressed={overall.flag === true}
	>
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
			<path d="M5 4v17M5 4h11l-2 4 2 4H5" />
		</svg>
	</button>
{/snippet}

{#snippet navControls()}
	{#if isSoloQueue && queueItems.length > 0}
		<button
			class="btn ghost"
			type="button"
			onclick={prevItem}
			title="Previous (J)"
			aria-label="Previous"
		>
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
				<path d="M15 6l-6 6 6 6" />
			</svg>
		</button>
		<span class="counter">{activeIndex + 1}/{queueItems.length}</span>
		<button class="btn ghost" type="button" onclick={nextItem} title="Next (K)" aria-label="Next">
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
				<path d="M9 6l6 6-6 6" />
			</svg>
		</button>
		<span class="gap"></span>
	{/if}
{/snippet}

{#snippet blockersPanel()}
	{#if blockers.length > 0 || completeError}
		<div class="blockers" role="alert">
			<div class="blockers-header">
				<span class="ds-eyebrow">Cannot complete</span>
				<button class="ds-btn ghost dismiss" type="button" onclick={dismissBlockers}>
					Dismiss
				</button>
			</div>
			{#if completeError}
				<div class="blocker-line error">{completeError}</div>
			{/if}
			{#each blockers as b (b.path)}
				<div class="blocker-line">
					<span class="blocker-path">{b.path}</span>
					<span class="blocker-message">{b.message}</span>
				</div>
			{/each}
		</div>
	{/if}
{/snippet}

{#if error}
	<main class="page error-page">
		<div class="error-card">
			<div class="ds-eyebrow">Error</div>
			<pre>{error}</pre>
		</div>
	</main>
{:else if schema === null || sessionState === null}
	<main class="page loading-page">
		<span class="ds-eyebrow">loading…</span>
	</main>
{:else if isSoloQueue && queueField}
	<header class="topbar dense">
		<span class="brand">{sessionTitle}</span>
		<div class="crumb">
			<span>queue</span>
			{#if schemaTitleLabel && schemaTitleLabel !== sessionTitle}
				<span class="sep">/</span>
				<span class="which">{schemaTitleLabel}</span>
			{/if}
		</div>
		<div class="actions">
			{@render syncPill(annotationStatus)}
			{@render navControls()}
			{@render flagControl()}
			{@render doneControl()}
		</div>
	</header>
	{@render blockersPanel()}
	<div class="viewer-host">
		<AnnotationQueue items={queueItems} bind:activeIndex bind:drawerOpen>
			{#snippet item(_qi: QueueItem, i: number)}
				{@const raw = queueItemsRaw[i] ?? {}}
				{@const tfn = trajectoryFieldName}
				{#key i}
					{#if tfn}
						<QueueItemHost
							index={i}
							trajectory={buildQueueItemTrajectory(raw, i)}
							{spansByItem}
							{overallByItem}
							{editsByItem}
						/>
					{:else}
						<div class="item-fallback">
							<span class="ds-eyebrow">no trajectory-viewer field on item sub-schema</span>
							<pre class="field-value">{JSON.stringify(raw, null, 2)}</pre>
						</div>
					{/if}
				{/key}
			{/snippet}
		</AnnotationQueue>
	</div>
{:else if isSoloTrajectory}
	{@const tf = trajectoryFields[0]}
	<header class="topbar dense">
		<span class="brand">{sessionTitle}</span>
		{#if schemaTitleLabel && schemaTitleLabel !== sessionTitle}
			<div class="crumb">
				<span class="which">{schemaTitleLabel}</span>
			</div>
		{/if}
		<div class="actions">
			{@render syncPill(annotationStatus)}
			{@render flagControl()}
			{@render doneControl()}
		</div>
	</header>
	{@render blockersPanel()}
	<div class="viewer-host">
		<TrajectoryViewer
			trajectory={buildTrajectory(tf)}
			bind:spans
			bind:overall
			bind:edits
			categories={SAMPLE_CATEGORIES}
		/>
	</div>
{:else}
	<header class="topbar dense">
		<span class="brand">{sessionTitle}</span>
		{#if schemaTitleLabel && schemaTitleLabel !== sessionTitle}
			<div class="crumb">
				<span class="which">{schemaTitleLabel}</span>
			</div>
		{/if}
		<div class="actions">
			{@render syncPill(annotationStatus)}
			{@render doneControl()}
		</div>
	</header>
	{@render blockersPanel()}
	<main class="page stacked">
		{#each fields as f (f.name)}
			{#if f.component === 'trajectory-viewer'}
				<section class="field-block">
					<div class="field-header">
						<span class="field-name">{f.name}</span>
						<span class="ds-tag">{f.component}</span>
					</div>
					<div class="viewer-embed">
						<TrajectoryViewer
							trajectory={buildTrajectory(f)}
							bind:spans
							bind:overall
							bind:edits
							categories={SAMPLE_CATEGORIES}
						/>
					</div>
				</section>
			{:else if f.component === 'annotation-queue'}
				<section class="field-block">
					<div class="field-header">
						<span class="field-name">{f.name}</span>
						<span class="ds-tag">{f.component}</span>
					</div>
					<div class="viewer-embed">
						<AnnotationQueue items={queueItems} bind:activeIndex bind:drawerOpen>
							{#snippet item(_qi: QueueItem, i: number)}
								{@const raw = queueItemsRaw[i] ?? {}}
								{@const tfn = trajectoryFieldName}
								{#key i}
									{#if tfn}
										<QueueItemHost
											index={i}
											trajectory={buildQueueItemTrajectory(raw, i)}
											{spansByItem}
											{overallByItem}
											{editsByItem}
										/>
									{:else}
										<div class="item-fallback">
											<span class="ds-eyebrow">no trajectory-viewer field on item sub-schema</span>
											<pre class="field-value">{JSON.stringify(raw, null, 2)}</pre>
										</div>
									{/if}
								{/key}
							{/snippet}
						</AnnotationQueue>
					</div>
				</section>
			{:else}
				<section class="field-block stub">
					<div class="field-header">
						<span class="field-name">{f.name}</span>
						<span class="ds-tag">{f.component ?? 'unknown'}</span>
						<span class="deferred-pill" title="Component not implemented yet.">
							not implemented
						</span>
					</div>
					<p class="field-desc deferred-desc">
						<strong>{f.component ?? 'unknown component'}</strong> is part of the v1 component set (rubric-grid
						· pairwise-comparator · schema-prober · diff-reviewer) but is not implemented yet. trajectory-viewer
						is being validated end-to-end first; the rest will follow.
					</p>
					{#if f.field.description}
						<p class="field-desc">{f.field.description}</p>
					{/if}
					<pre class="field-value">{JSON.stringify(f.value, null, 2)}</pre>
				</section>
			{/if}
		{/each}
	</main>
{/if}

<style>
	:global(html),
	:global(body) {
		height: 100%;
		overflow: hidden;
	}

	/* Compact 32px top bar. Drives the .viewer-host height calc below. */
	.topbar.dense {
		height: 32px;
		border-bottom: 1px solid var(--hair);
		display: flex;
		align-items: center;
		padding: 0 8px;
		gap: 8px;
		background: var(--paper);
		position: relative;
		z-index: 10;
	}
	.topbar.dense .brand {
		font-family: var(--serif);
		font-style: italic;
		font-size: 13px;
		letter-spacing: 0.01em;
		color: var(--ink);
		flex: 0 0 auto;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		max-width: 36%;
	}
	.topbar.dense .crumb {
		display: flex;
		gap: 4px;
		align-items: center;
		font-size: 11px;
		color: var(--graphite);
		min-width: 0;
		overflow: hidden;
	}
	.topbar.dense .crumb .sep {
		color: var(--hair-2);
	}
	.topbar.dense .crumb .which {
		color: var(--ink-2);
		font-family: var(--mono);
		font-size: 10.5px;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
	}
	.topbar.dense .actions {
		margin-left: auto;
		display: flex;
		gap: 2px;
		align-items: center;
	}
	.topbar.dense .counter {
		font-family: var(--mono);
		font-size: 10px;
		color: var(--graphite);
		padding: 0 4px;
		letter-spacing: 0.02em;
	}
	.topbar.dense .gap {
		width: 4px;
	}

	.btn {
		height: 22px;
		padding: 0 6px;
		font-size: 11px;
		gap: 4px;
		border: 1px solid var(--hair);
		background: var(--paper);
		border-radius: var(--r-md);
		display: inline-flex;
		align-items: center;
		color: var(--ink-2);
		cursor: pointer;
		font-family: inherit;
		transition:
			background 120ms ease,
			border-color 120ms ease;
	}
	.btn:hover {
		background: var(--paper-2);
		border-color: var(--hair-2);
	}
	.btn[disabled] {
		opacity: 0.55;
		cursor: not-allowed;
	}
	.btn.primary {
		background: var(--ink);
		color: var(--paper);
		border-color: var(--ink);
	}
	.btn.primary:hover {
		background: var(--ink-2);
	}
	.btn.ghost {
		border-color: transparent;
	}
	.btn.ghost:hover {
		border-color: var(--hair);
	}
	.btn.on {
		background: var(--plum-soft);
		color: var(--plum-ink);
		border-color: var(--plum-border);
	}

	.submitting {
		font-family: var(--mono);
		font-size: 12px;
		line-height: 1;
		display: inline-flex;
		width: 12px;
		justify-content: center;
	}

	.sync-pill {
		display: inline-flex;
		align-items: center;
		gap: 4px;
		font-family: var(--mono);
		font-size: 9.5px;
		letter-spacing: 0.02em;
		color: var(--ink-2);
		padding: 0 6px;
		height: 18px;
		border: 1px solid var(--hair);
		border-radius: 999px;
		background: var(--paper);
		white-space: nowrap;
		max-width: 200px;
		overflow: hidden;
		text-overflow: ellipsis;
	}
	.sync-pill .dot {
		width: 5px;
		height: 5px;
		border-radius: 50%;
		flex-shrink: 0;
		background: var(--sage);
	}
	.sync-pill.idle .dot {
		background: var(--sage);
	}
	.sync-pill.syncing .dot {
		background: var(--amber);
		animation: sync-pulse 1.1s ease-in-out infinite;
	}
	.sync-pill.invalid {
		color: var(--amber-ink);
		background: var(--amber-soft);
		border-color: var(--amber-border);
	}
	.sync-pill.invalid .dot {
		background: var(--amber);
	}
	.sync-pill.error {
		color: var(--plum-ink);
		background: var(--plum-soft);
		border-color: var(--plum-border);
	}
	.sync-pill.error .dot {
		background: var(--plum);
	}

	.completed-badge {
		display: inline-flex;
		align-items: center;
		gap: 4px;
		height: 22px;
		padding: 0 8px;
		border: 1px solid var(--sage-border);
		background: var(--sage-soft);
		color: var(--sage-ink);
		border-radius: var(--r-md);
		font-family: var(--mono);
		font-size: 10px;
		letter-spacing: 0.04em;
	}
	.completed-badge .dot {
		width: 5px;
		height: 5px;
		border-radius: 50%;
		background: var(--sage);
	}

	.blockers {
		border-bottom: 1px solid var(--plum-border);
		background: var(--plum-soft);
		color: var(--plum-ink);
		padding: 8px 12px;
		display: flex;
		flex-direction: column;
		gap: 4px;
		font-family: var(--sans);
		font-size: 12px;
	}
	.blockers-header {
		display: flex;
		align-items: center;
		justify-content: space-between;
		gap: 12px;
	}
	.blockers-header .dismiss {
		height: 22px;
		padding: 0 10px;
		font-size: 11px;
	}
	.blocker-line {
		display: flex;
		gap: 8px;
		align-items: baseline;
		padding: 2px 0;
	}
	.blocker-path {
		font-family: var(--mono);
		font-size: 11px;
		min-width: 100px;
	}
	.blocker-message {
		color: var(--ink);
		flex: 1;
	}

	.deferred-pill {
		display: inline-flex;
		align-items: center;
		height: 18px;
		padding: 0 8px;
		border: 1px dashed var(--hair-2);
		border-radius: 999px;
		font-family: var(--mono);
		font-size: 10px;
		letter-spacing: 0.04em;
		color: var(--mute);
		margin-left: auto;
	}
	.deferred-desc {
		color: var(--ink-2);
	}
	.deferred-desc strong {
		font-family: var(--mono);
		font-weight: 500;
		color: var(--ink);
	}

	@keyframes sync-pulse {
		0%,
		100% {
			opacity: 0.4;
		}
		50% {
			opacity: 1;
		}
	}

	.viewer-host {
		height: calc(100vh - 32px);
		display: flex;
		min-height: 0;
		background: var(--paper-2);
	}

	.page {
		font-family: var(--sans);
		color: var(--ink);
	}
	.page.stacked {
		max-width: 720px;
		margin: 0 auto;
		padding: 16px;
		display: flex;
		flex-direction: column;
		gap: 12px;
	}

	.loading-page,
	.error-page {
		min-height: 100vh;
		display: flex;
		align-items: center;
		justify-content: center;
		padding: 24px;
	}
	.error-card {
		max-width: 640px;
		width: 100%;
		border: 1px solid var(--plum-border);
		background: var(--plum-soft);
		color: var(--plum-ink);
		border-radius: var(--r-md);
		padding: 16px;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.error-card pre {
		margin: 0;
		font-family: var(--mono);
		font-size: 12px;
		white-space: pre-wrap;
		word-break: break-word;
	}

	.field-block {
		border: 1px solid var(--hair);
		border-radius: var(--r-md);
		background: var(--paper);
		padding: 14px 16px;
		display: flex;
		flex-direction: column;
		gap: 8px;
	}
	.field-block.stub {
		background: var(--paper-2);
		color: var(--graphite);
	}
	.field-header {
		display: flex;
		align-items: center;
		gap: 10px;
	}
	.field-name {
		font-family: var(--serif);
		font-size: 14px;
		color: var(--ink);
	}
	.field-desc {
		margin: 0;
		font-family: var(--serif);
		font-size: 13px;
		color: var(--ink-2);
		line-height: 1.45;
	}
	.field-value {
		margin: 0;
		font-family: var(--mono);
		font-size: 11.5px;
		color: var(--graphite);
		background: var(--paper-3);
		border: 1px solid var(--hair);
		border-radius: var(--r-sm);
		padding: 10px 12px;
		overflow-x: auto;
		white-space: pre-wrap;
		word-break: break-word;
	}

	.viewer-embed {
		height: 70vh;
		min-height: 480px;
		display: flex;
		border: 1px solid var(--hair);
		border-radius: var(--r-md);
		overflow: hidden;
		background: var(--paper);
	}

	.item-fallback {
		flex: 1;
		padding: 16px;
		display: flex;
		flex-direction: column;
		gap: 8px;
		overflow: auto;
	}

	@media (max-width: 640px) {
		.topbar.dense .crumb .which {
			display: none;
		}
	}
</style>
