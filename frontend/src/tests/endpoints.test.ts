import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

/** Group the tests for API base URLs and live socket URL construction. */
describe("frontend transport endpoints", () => {
  /**
   * Reset the endpoint module cache and give each test the same default browser origin and
   * environment.
   */
  beforeEach(() => {
    vi.resetModules();
    vi.stubGlobal("window", { location: { origin: "https://signova.example" } });
    vi.stubEnv("VITE_API_BASE_URL", "");
    vi.stubEnv("VITE_WS_BASE_URL", "");
  });

  /** Restore the real environment and browser globals after each test. */
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
  });

  /** Verify default same-origin routing, wss for HTTPS, and escaping of the session ID. */
  it("uses the frontend origin with the correct HTTPS WebSocket scheme", async () => {
    const { API_BASE, liveSessionUrl } = await import("../api/endpoints");
    expect(API_BASE).toBe("/api/v1");
    expect(liveSessionUrl("session/id").href).toBe(
      "wss://signova.example/api/v1/ws/sessions/session%2Fid",
    );
  });

  /** Verify that a configured FastAPI origin supplies the default live socket base. */
  it("derives the live endpoint from a separately configured FastAPI origin", async () => {
    vi.stubEnv("VITE_API_BASE_URL", "http://127.0.0.1:8000/api/v1/");
    const { API_BASE, liveSessionUrl } = await import("../api/endpoints");
    expect(API_BASE).toBe("http://127.0.0.1:8000/api/v1");
    expect(liveSessionUrl("session").href).toBe(
      "ws://127.0.0.1:8000/api/v1/ws/sessions/session",
    );
  });

  /** Verify that a separate WebSocket base takes precedence over the REST base. */
  it("honors an explicit WebSocket endpoint", async () => {
    vi.stubEnv("VITE_WS_BASE_URL", "wss://live.example/realtime/");
    const { API_BASE, liveSessionUrl } = await import("../api/endpoints");
    expect(API_BASE).toBe("/api/v1");
    expect(liveSessionUrl("session").href).toBe(
      "wss://live.example/realtime/ws/sessions/session",
    );
  });
});
