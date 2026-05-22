// The integration point components call. Wraps `enqueue` from coalesce with
// per-path status tracking so the UI can render a "syncing" / "invalid" /
// "not saved" indicator.
//
// Per the design plan §4/§5:
// - 2xx valid:true → idle.
// - 2xx valid:false → invalid (server persisted the write; we don't roll back,
//   we just surface the validation message).
// - 4xx / network error → error (the optimistic write is now divergent from
//   what the server holds; the caller may choose to roll back via the
//   provided `rollback` callback).
//
// The caller is expected to have already applied the optimistic mutation to
// local state before calling `mutate`. `supply` is invoked at flush time so
// the wire value always reflects the latest local state.

import { enqueue, flush as flushCoalesce } from './coalesce';
import { TransportError } from './transport';

export type SyncStatus = 'idle' | 'syncing' | 'invalid' | 'error';

export interface PathStatus {
	status: SyncStatus;
	message: string | null;
}

const IDLE: PathStatus = { status: 'idle', message: null };

const statuses = new Map<string, PathStatus>();
type Listener = (snapshot: ReadonlyMap<string, PathStatus>) => void;
const listeners = new Set<Listener>();

function notify(): void {
	const snap: ReadonlyMap<string, PathStatus> = new Map(statuses);
	for (const l of listeners) l(snap);
}

function setStatus(path: string, status: SyncStatus, message: string | null): void {
	if (status === 'idle') {
		statuses.delete(path);
	} else {
		statuses.set(path, { status, message });
	}
	notify();
}

export function getStatus(path: string): PathStatus {
	return statuses.get(path) ?? IDLE;
}

export function subscribeStatus(listener: Listener): () => void {
	listeners.add(listener);
	listener(new Map(statuses));
	return () => {
		listeners.delete(listener);
	};
}

export interface MutateOptions {
	/** Debounce at the text-input window (150ms) instead of firing immediately.
	 * Reset on each subsequent call at the same path. */
	debounce?: boolean;
	/** Invoked if the POST fails (network error or 4xx). Use to restore the
	 * caller's local state to its pre-mutation value. Not invoked on a
	 * 2xx-with-valid:false response — the server persisted that write. */
	rollback?: () => void;
}

export function mutate(path: string, supply: () => unknown, opts: MutateOptions = {}): void {
	setStatus(path, 'syncing', null);
	enqueue(path, supply, { immediate: !opts.debounce }).then(
		({ valid, message }) => {
			if (valid) setStatus(path, 'idle', null);
			else setStatus(path, 'invalid', message);
		},
		(error: Error) => {
			if (opts.rollback) opts.rollback();
			let msg = error.message || 'error';
			if (error instanceof TransportError) {
				if (error.status === 409) msg = 'session is completed';
				else if (error.status === null) msg = 'not saved — retry';
			}
			setStatus(path, 'error', msg);
		}
	);
}

export function flush(): void {
	flushCoalesce();
}

/** True iff any path is currently syncing, invalid, or errored. */
export function hasOutstanding(): boolean {
	return statuses.size > 0;
}
