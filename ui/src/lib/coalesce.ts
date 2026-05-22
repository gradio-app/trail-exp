// Per-path debounce + in-flight serialization for POST /state.
//
// Each path has at most one pending entry (the next write) and at most one
// in-flight POST. New enqueues at a path while one is in flight wait for it
// to complete and then fire; new enqueues at a path with an existing pending
// entry replace the supplier (last write wins) and reset the debounce timer.
//
// Per-path serialization matters because browsers open multiple parallel
// HTTP/1.1 connections, so two concurrent POSTs at the same path could land
// out of order on the server. Funnelling them through one in-flight slot
// preserves the order the user produced edits in.

import { submit, type SubmitResult } from './transport';

const TEXT_DEBOUNCE_MS = 150;

type Settle = { ok: true; result: SubmitResult } | { ok: false; error: Error };

interface Pending {
	supply: () => unknown;
	resolvers: Array<(s: Settle) => void>;
	timer: ReturnType<typeof setTimeout> | null;
}

interface PathState {
	pending: Pending | null;
	inFlight: boolean;
}

const paths = new Map<string, PathState>();

function getState(path: string): PathState {
	let s = paths.get(path);
	if (!s) {
		s = { pending: null, inFlight: false };
		paths.set(path, s);
	}
	return s;
}

export interface EnqueueOptions {
	/** If true (default), flush as soon as no in-flight blocks us. If false,
	 * debounce by the text-input window. */
	immediate?: boolean;
}

export function enqueue(
	path: string,
	supply: () => unknown,
	opts: EnqueueOptions = {}
): Promise<SubmitResult> {
	const immediate = opts.immediate ?? true;
	const s = getState(path);

	if (!s.pending) {
		s.pending = { supply, resolvers: [], timer: null };
	} else {
		s.pending.supply = supply;
		if (s.pending.timer) {
			clearTimeout(s.pending.timer);
			s.pending.timer = null;
		}
	}

	const ack = new Promise<SubmitResult>((resolve, reject) => {
		s.pending!.resolvers.push((settled) => {
			if (settled.ok) resolve(settled.result);
			else reject(settled.error);
		});
	});

	if (s.inFlight) {
		// Will fire when the current in-flight completes.
		return ack;
	}

	if (immediate) {
		flushPath(path);
	} else {
		s.pending.timer = setTimeout(() => flushPath(path), TEXT_DEBOUNCE_MS);
	}

	return ack;
}

/** Synchronously flush every path that has a pending entry and no in-flight
 * request. Pending entries waiting behind an in-flight POST will fire when
 * the in-flight one completes. */
export function flush(): void {
	for (const path of Array.from(paths.keys())) {
		const s = paths.get(path);
		if (s && s.pending && !s.inFlight) {
			if (s.pending.timer) {
				clearTimeout(s.pending.timer);
				s.pending.timer = null;
			}
			flushPath(path);
		}
	}
}

function flushPath(path: string): void {
	const s = paths.get(path);
	if (!s || !s.pending || s.inFlight) return;
	if (s.pending.timer) {
		clearTimeout(s.pending.timer);
		s.pending.timer = null;
	}
	const { supply, resolvers } = s.pending;
	s.pending = null;
	s.inFlight = true;

	const value = supply();
	submit(path, value).then(
		(result) => {
			s.inFlight = false;
			for (const r of resolvers) r({ ok: true, result });
			drain(path);
		},
		(error: Error) => {
			s.inFlight = false;
			for (const r of resolvers) r({ ok: false, error });
			drain(path);
		}
	);
}

function drain(path: string): void {
	const s = paths.get(path);
	if (!s) return;
	if (s.pending) flushPath(path);
}
