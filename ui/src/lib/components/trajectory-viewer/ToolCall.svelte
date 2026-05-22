<script lang="ts">
	import type { EditAnnotation, ToolCall } from './types';

	interface Props {
		call: ToolCall;
		index: number;
		stepId: string;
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

	let { call, index, stepId, getEditFor, onEditUpsert, onEditRemove }: Props = $props();

	// Compact summary preview, truncated to 60 chars to match the prototype.
	const preview = $derived.by(() => {
		const a = call.arguments;
		const s =
			typeof a === 'string'
				? a
				: (() => {
						try {
							return JSON.stringify(a);
						} catch {
							return String(a);
						}
					})();
		return s.length > 60 ? s.slice(0, 60) + '…' : s;
	});

	// Build the editable row list out of `call.arguments`. We only expose a
	// keyed view when arguments is a plain object; for scalar/string/array
	// shapes we fall back to a single "value" row.
	type Row = { key: string; value: unknown };
	const rows: Row[] = $derived.by(() => {
		const a = call.arguments;
		if (a !== null && typeof a === 'object' && !Array.isArray(a)) {
			return Object.entries(a as Record<string, unknown>).map(([k, v]) => ({ key: k, value: v }));
		}
		// Single-value fallback (string, number, boolean, array, null).
		return [{ key: 'value', value: a }];
	});

	function anchorFor(key: string): string {
		return `tool_calls.${index}.arguments.${key}`;
	}

	function typeOf(value: unknown): 'string' | 'number' | 'boolean' | 'null' | 'object' {
		if (value === null || value === undefined) return 'null';
		if (typeof value === 'string') return 'string';
		if (typeof value === 'number') return 'number';
		if (typeof value === 'boolean') return 'boolean';
		return 'object';
	}

	// Per-row local state. We use a plain Svelte $state for the in-flight
	// edit buffer so the input controls feel responsive, then commit on
	// blur/enter/toggle. Keys correspond to the row's `key`.
	let editingKey = $state<string | null>(null);
	let bufferText = $state('');
	let bufferNumber = $state<number | string>('');
	let jsonError = $state<Record<string, boolean>>({});
	let nullSetMode = $state<Record<string, boolean>>({});

	function displayValue(row: Row): unknown {
		const e = getEditFor(stepId, 'arg', anchorFor(row.key));
		return e ? e.proposed : row.value;
	}

	function startEdit(row: Row) {
		const cur = displayValue(row);
		editingKey = row.key;
		if (typeof cur === 'number') {
			bufferNumber = cur;
			bufferText = '';
		} else if (typeof cur === 'string') {
			bufferText = cur;
		} else if (typeof cur === 'boolean') {
			bufferText = String(cur);
		} else {
			try {
				bufferText = JSON.stringify(cur, null, 2);
			} catch {
				bufferText = String(cur);
			}
		}
	}

	function commitString(row: Row, val: string) {
		onEditUpsert(stepId, 'arg', anchorFor(row.key), row.value, val);
		editingKey = null;
	}

	function commitNumber(row: Row, val: number | string) {
		const n = typeof val === 'number' ? val : Number(val);
		if (!Number.isFinite(n)) {
			editingKey = null;
			return;
		}
		onEditUpsert(stepId, 'arg', anchorFor(row.key), row.value, n);
		editingKey = null;
	}

	function commitBoolean(row: Row, val: boolean) {
		onEditUpsert(stepId, 'arg', anchorFor(row.key), row.value, val);
		editingKey = null;
	}

	function commitJSON(row: Row, raw: string) {
		try {
			const parsed = JSON.parse(raw);
			onEditUpsert(stepId, 'arg', anchorFor(row.key), row.value, parsed);
			jsonError = { ...jsonError, [row.key]: false };
			editingKey = null;
		} catch {
			jsonError = { ...jsonError, [row.key]: true };
		}
	}

	function commitNullSet(row: Row, val: string) {
		onEditUpsert(stepId, 'arg', anchorFor(row.key), row.value, val);
		nullSetMode = { ...nullSetMode, [row.key]: false };
		editingKey = null;
	}

	function revertRow(row: Row) {
		const e = getEditFor(stepId, 'arg', anchorFor(row.key));
		if (e) onEditRemove(e.id);
		editingKey = null;
		jsonError = { ...jsonError, [row.key]: false };
	}

	function keyCommitsString(e: KeyboardEvent, row: Row) {
		if (e.key === 'Enter' && !(e as KeyboardEvent).shiftKey) {
			e.preventDefault();
			commitString(row, (e.currentTarget as HTMLInputElement).value);
		} else if (e.key === 'Escape') {
			editingKey = null;
		}
	}

	function keyCommitsNumber(e: KeyboardEvent, row: Row) {
		if (e.key === 'Enter') {
			e.preventDefault();
			commitNumber(row, (e.currentTarget as HTMLInputElement).value);
		} else if (e.key === 'Escape') {
			editingKey = null;
		}
	}
</script>

<details class="toolcall" open>
	<summary>
		<span class="twist" aria-hidden="true">›</span>
		<span class="name">{call.name}</span>
		<span class="arg">({preview})</span>
		{#if call.ms !== undefined}
			<span class="ms">{call.ms}ms</span>
		{/if}
	</summary>
	<div class="body">
		<table class="args">
			<tbody>
				{#each rows as row (row.key)}
					{@const edit = getEditFor(stepId, 'arg', anchorFor(row.key))}
					{@const shown = edit ? edit.proposed : row.value}
					{@const t = typeOf(shown)}
					{@const isEditing = editingKey === row.key}
					<tr class="arg-row" class:edited={edit !== undefined}>
						<td class="k">{row.key}</td>
						<td class="v">
							{#if t === 'boolean'}
								<label class="bool">
									<input
										type="checkbox"
										checked={shown === true}
										onchange={(e) =>
											commitBoolean(row, (e.currentTarget as HTMLInputElement).checked)}
									/>
									<span>{shown === true ? 'true' : 'false'}</span>
								</label>
							{:else if t === 'null'}
								{#if nullSetMode[row.key]}
									<input
										class="ds-input"
										type="text"
										bind:value={bufferText}
										onblur={() => commitNullSet(row, bufferText)}
										onkeydown={(e) => {
											if (e.key === 'Enter') {
												e.preventDefault();
												commitNullSet(row, bufferText);
											} else if (e.key === 'Escape') {
												nullSetMode = { ...nullSetMode, [row.key]: false };
											}
										}}
									/>
								{:else}
									<span class="null">null</span>
									<button
										class="ds-btn ghost set-btn"
										type="button"
										onclick={() => {
											bufferText = '';
											nullSetMode = { ...nullSetMode, [row.key]: true };
										}}
									>
										set
									</button>
								{/if}
							{:else if t === 'number'}
								{#if isEditing}
									<!-- svelte-ignore a11y_autofocus -->
									<input
										class="ds-input"
										type="number"
										bind:value={bufferNumber}
										onblur={() => commitNumber(row, bufferNumber)}
										onkeydown={(e) => keyCommitsNumber(e, row)}
										autofocus
									/>
								{:else}
									<span class="value-display num">{String(shown)}</span>
								{/if}
							{:else if t === 'string'}
								{#if isEditing}
									<!-- svelte-ignore a11y_autofocus -->
									<input
										class="ds-input"
										type="text"
										bind:value={bufferText}
										onblur={() => commitString(row, bufferText)}
										onkeydown={(e) => keyCommitsString(e, row)}
										autofocus
									/>
								{:else}
									<span class="value-display">{shown as string}</span>
								{/if}
							{:else if isEditing}
								<!-- svelte-ignore a11y_autofocus -->
								<textarea
									class="ds-input json"
									class:invalid={jsonError[row.key]}
									bind:value={bufferText}
									oninput={() => {
										// Live-validate so the highlight clears as soon as JSON is valid.
										try {
											JSON.parse(bufferText);
											jsonError = { ...jsonError, [row.key]: false };
										} catch {
											jsonError = { ...jsonError, [row.key]: true };
										}
									}}
									onblur={() => commitJSON(row, bufferText)}
									rows="4"
									autofocus
								></textarea>
							{:else}
								<pre class="value-display json-display">{(() => {
										try {
											return JSON.stringify(shown, null, 2);
										} catch {
											return String(shown);
										}
									})()}</pre>
							{/if}

							<span class="row-actions">
								{#if edit}
									<span class="edited-tag">edited</span>
								{/if}
								{#if t !== 'boolean' && t !== 'null'}
									<button
										class="icon-btn"
										type="button"
										aria-label="Edit {row.key}"
										title="Edit {row.key}"
										onclick={() => startEdit(row)}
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
											<path d="M12 20h9" />
											<path d="M16.5 3.5a2.121 2.121 0 1 1 3 3L7 19l-4 1 1-4 12.5-12.5z" />
										</svg>
									</button>
								{/if}
								{#if edit}
									<button
										class="icon-btn revert"
										type="button"
										aria-label="Revert {row.key}"
										title="Revert {row.key}"
										onclick={() => revertRow(row)}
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
											<path d="M18 6 6 18" />
											<path d="m6 6 12 12" />
										</svg>
									</button>
								{/if}
							</span>
						</td>
					</tr>
				{/each}
			</tbody>
		</table>
	</div>
</details>

<style>
	.toolcall {
		margin-top: 4px;
		border: 1px solid var(--hair);
		border-radius: 4px;
		background: var(--paper);
		overflow: hidden;
		font-family: var(--mono);
		font-size: 10.5px;
	}
	.toolcall summary {
		padding: 4px 8px;
		cursor: pointer;
		display: flex;
		align-items: center;
		gap: 6px;
		color: var(--graphite);
		list-style: none;
		user-select: none;
		line-height: 1.3;
	}
	.toolcall summary::-webkit-details-marker {
		display: none;
	}
	.toolcall summary .twist {
		transition: transform 160ms ease;
		color: var(--mute);
		display: inline-block;
	}
	.toolcall[open] summary .twist {
		transform: rotate(90deg);
	}
	.toolcall summary .name {
		color: var(--ink);
	}
	.toolcall summary .arg {
		color: var(--graphite);
		flex: 1;
		min-width: 0;
		overflow: hidden;
		text-overflow: ellipsis;
		white-space: nowrap;
		font-size: 10px;
	}
	.toolcall summary .ms {
		color: var(--mute);
		flex: 0 0 auto;
		font-size: 9.5px;
	}
	.toolcall .body {
		border-top: 1px solid var(--hair);
		background: var(--paper-2);
		color: var(--ink-2);
		font-size: 10.5px;
		line-height: 1.45;
	}

	.args {
		width: 100%;
		border-collapse: collapse;
	}
	.arg-row {
		border-bottom: 1px solid var(--hair);
	}
	.arg-row:last-child {
		border-bottom: none;
	}
	.arg-row.edited {
		background: var(--amber-soft);
	}
	.k {
		width: 30%;
		min-width: 90px;
		max-width: 180px;
		padding: 6px 10px;
		font-family: var(--mono);
		font-size: 10px;
		color: var(--graphite);
		vertical-align: top;
		word-break: break-all;
	}
	.v {
		padding: 6px 10px;
		vertical-align: top;
		font-family: var(--mono);
		font-size: 10.5px;
		color: var(--ink-2);
		position: relative;
	}
	.v :global(.ds-input) {
		width: 100%;
		font-family: var(--mono);
		font-size: 10.5px;
	}
	textarea.ds-input.json {
		resize: vertical;
		min-height: 60px;
	}
	textarea.ds-input.json.invalid {
		border-color: var(--plum);
		background: var(--plum-soft);
	}
	.value-display {
		display: inline-block;
		white-space: pre-wrap;
		word-break: break-word;
		max-width: 100%;
	}
	.value-display.num {
		color: var(--ink);
	}
	.json-display {
		margin: 0;
		font-family: var(--mono);
		font-size: 11.5px;
		white-space: pre-wrap;
		word-break: break-word;
	}
	.null {
		color: var(--mute);
		font-style: italic;
	}
	.bool {
		display: inline-flex;
		align-items: center;
		gap: 8px;
		cursor: pointer;
		user-select: none;
	}
	.bool input[type='checkbox'] {
		appearance: none;
		width: 14px;
		height: 14px;
		border: 1px solid var(--graphite);
		border-radius: 2px;
		background: var(--paper);
		cursor: pointer;
		position: relative;
		margin: 0;
	}
	.bool input[type='checkbox']:checked {
		background: var(--ink);
		border-color: var(--ink);
	}
	.bool input[type='checkbox']:checked::after {
		content: '';
		position: absolute;
		left: 3px;
		top: 0px;
		width: 4px;
		height: 8px;
		border: solid var(--paper);
		border-width: 0 1.5px 1.5px 0;
		transform: rotate(45deg);
	}

	.row-actions {
		display: inline-flex;
		gap: 4px;
		margin-left: 8px;
		align-items: center;
		vertical-align: middle;
	}
	.icon-btn {
		background: transparent;
		border: 1px solid transparent;
		border-radius: var(--r-sm, 4px);
		color: var(--graphite);
		padding: 2px 4px;
		cursor: pointer;
		display: inline-flex;
		align-items: center;
		justify-content: center;
		opacity: 0.55;
		transition:
			opacity 120ms ease,
			border-color 120ms ease,
			background 120ms ease;
	}
	.arg-row:hover .icon-btn {
		opacity: 1;
	}
	.icon-btn:hover {
		border-color: var(--hair);
		background: var(--paper);
	}
	.icon-btn.revert:hover {
		color: var(--plum-ink);
		border-color: var(--plum-border);
		background: var(--plum-soft);
	}
	.edited-tag {
		display: inline-block;
		font-family: var(--mono);
		font-size: 9.5px;
		letter-spacing: 0.06em;
		text-transform: uppercase;
		padding: 1px 6px;
		border-radius: 999px;
		background: var(--amber-soft);
		color: var(--amber-ink);
		border: 1px solid var(--amber-border);
	}
	.set-btn {
		margin-left: 8px;
		font-size: 10px;
		padding: 2px 8px;
	}
</style>
