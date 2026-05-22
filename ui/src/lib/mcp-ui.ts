// MCP-UI bridge. When the trail UI is embedded in an MCP-UI capable host
// (Claude Desktop, Codex, ...), the Python wrapper returns the session as
// an iframe resource. The trail app is rendered one frame deep inside the
// host's sandbox iframe, so postMessage actions travel through one extra
// hop (handled by the wrapper script the Python side emits).
//
// On a successful Done press, we send a `tool` action that invokes the
// MCP `complete_session` tool on the trail server — that returns the
// completed artifact to the agent in one round-trip, no extra prompting.

/** Default height requested when the MCP host has not sized the iframe yet. */
export const MCP_UI_PREFERRED_HEIGHT = 720;

export function isEmbedded(): boolean {
	if (typeof window === 'undefined') return false;
	try {
		return window.parent !== window;
	} catch {
		// Cross-origin access can throw; if it does, we're certainly embedded.
		return true;
	}
}

/** Ask the MCP host to expand the tool panel (forwarded by the shell iframe). */
export function notifyPreferredSize(height?: number): void {
	if (!isEmbedded()) return;
	const measured =
		height ??
		Math.max(
			MCP_UI_PREFERRED_HEIGHT,
			document.documentElement?.scrollHeight ?? 0,
			document.body?.scrollHeight ?? 0
		);
	try {
		window.parent.postMessage(
			{
				jsonrpc: '2.0',
				method: 'ui/notifications/size-changed',
				params: { height: measured }
			},
			'*'
		);
	} catch {
		// Best-effort: hosts that ignore sizing still work via the session URL.
	}
}

export function notifyCompleted(sessionId: string): void {
	if (!isEmbedded() || !sessionId) return;
	try {
		window.parent.postMessage(
			{
				type: 'tool',
				payload: {
					toolName: 'complete_session',
					params: { session_id: sessionId }
				}
			},
			'*'
		);
	} catch {
		// Best-effort: a host that doesn't accept the message is fine.
	}
}
