import { sessionApiPath } from './session-api';

// Thin wrapper around POST /complete and GET /status.
//
// POST /complete returns { success: boolean, blockers: Blocker[] }
//   success=true  → the session transitioned to completed; the URL now serves
//                   a frozen final state.
//   success=false → validation found blockers; the session is unchanged.
//
// GET /status returns { session_id, completed }. Used on cold-load so a
// page-refresh of an already-completed session lands in the right state.
//
// Errors here are surfaced via the topbar's general error path rather than
// the per-path sync pill, because /complete is a session-scoped action.

export interface Blocker {
	path: string;
	reason: string;
	message: string;
}

export interface CompleteResult {
	success: boolean;
	blockers: Blocker[];
}

export interface SessionStatus {
	session_id: string;
	completed: boolean;
}

export async function fetchStatus(): Promise<SessionStatus> {
	const res = await fetch(sessionApiPath('/status'));
	if (!res.ok) throw new Error(`/status → ${res.status}`);
	return (await res.json()) as SessionStatus;
}

export async function postComplete(): Promise<CompleteResult> {
	const res = await fetch(sessionApiPath('/complete'), {
		method: 'POST',
		headers: { 'content-type': 'application/json' },
		body: '{}'
	});
	if (!res.ok) {
		let detail = '';
		try {
			const body = await res.json();
			if (body && typeof body === 'object' && 'error' in body)
				detail = ` — ${(body as { error: string }).error}`;
		} catch {
			// ignore
		}
		throw new Error(`/complete → ${res.status}${detail}`);
	}
	const body = await res.json();
	const blockers = Array.isArray((body as { blockers?: unknown }).blockers)
		? (body as { blockers: Blocker[] }).blockers
		: [];
	return {
		success: (body as { success?: unknown }).success === true,
		blockers
	};
}
