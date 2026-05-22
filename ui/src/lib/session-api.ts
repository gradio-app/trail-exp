/**
 * When the UI is loaded from the MCP gateway, the session id is passed as a
 * query parameter and API routes are prefixed with `/session/<id>`.
 * Standalone sessions (one server per session) keep flat `/schema`, `/state`, …
 */

/** API path prefix, e.g. ``/session/abc…`` or ``""`` for standalone. */
export function sessionApiPrefix(): string {
	if (typeof window === 'undefined') return '';
	const sid = new URLSearchParams(window.location.search).get('session_id');
	if (!sid) return '';
	return `/session/${encodeURIComponent(sid)}`;
}

/** Resolve a session-scoped API path (``/schema`` → ``/session/<id>/schema``). */
export function sessionApiPath(path: string): string {
	const prefix = sessionApiPrefix();
	const normalized = path.startsWith('/') ? path : `/${path}`;
	return prefix ? `${prefix}${normalized}` : normalized;
}
