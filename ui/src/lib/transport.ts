import { sessionApiPath } from './session-api';

// Thin POST /state wrapper. The server response (per src/trail/session/server.py)
// is { valid, message } on 2xx; 4xx is an error envelope; the HTTP response
// itself is the ack — no client_seq.

export interface SubmitResult {
	valid: boolean;
	message: string | null;
}

export class TransportError extends Error {
	/** HTTP status if the request reached the server; null for network errors. */
	status: number | null;
	body: unknown;

	constructor(message: string, status: number | null, body: unknown) {
		super(message);
		this.name = 'TransportError';
		this.status = status;
		this.body = body;
	}
}

export async function submit(path: string, value: unknown): Promise<SubmitResult> {
	let res: Response;
	try {
		res = await fetch(sessionApiPath('/state'), {
			method: 'POST',
			headers: { 'content-type': 'application/json' },
			body: JSON.stringify({ path, value })
		});
	} catch (e) {
		throw new TransportError('network error', null, e instanceof Error ? e.message : String(e));
	}

	let body: unknown = null;
	try {
		body = await res.json();
	} catch {
		// ignore — handled below
	}

	if (!res.ok) {
		throw new TransportError(`HTTP ${res.status}`, res.status, body);
	}

	if (body && typeof body === 'object' && 'valid' in body) {
		const b = body as { valid: unknown; message: unknown };
		return {
			valid: b.valid === true,
			message: typeof b.message === 'string' ? b.message : null
		};
	}
	return { valid: true, message: null };
}
