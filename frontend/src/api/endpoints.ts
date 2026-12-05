export const API_BASE = (
  import.meta.env.VITE_API_BASE_URL?.trim() || "/api/v1"
).replace(/\/$/, "");

/**
 * Construct the live session WebSocket URL from the configured API or socket base and the current
 * origin.
 *
 * @param sessionId - Session ID to encode in the route.
 * @returns Absolute URL with ws or wss protocol for HTTP or HTTPS hosts.
 */
export function liveSessionUrl(sessionId: string): URL {
  const base = (
    import.meta.env.VITE_WS_BASE_URL?.trim() || API_BASE
  ).replace(/\/$/, "");
  const url = new URL(
    `${base}/ws/sessions/${encodeURIComponent(sessionId)}`,
    window.location.origin,
  );
  if (url.protocol === "http:") url.protocol = "ws:";
  if (url.protocol === "https:") url.protocol = "wss:";
  return url;
}
