export const API_BASE = (
  import.meta.env.VITE_API_BASE_URL?.trim() || "/api/v1"
).replace(/\/$/, "");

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
