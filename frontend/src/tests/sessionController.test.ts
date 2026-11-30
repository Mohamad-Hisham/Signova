// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Candidate, InputLimits, LiveEvent, Mode, Session } from "../api/contracts";
import { connectLive } from "../api/liveSocket";
import { useSessionController } from "../app/sessionController";

const mocks = vi.hoisted(() => ({
  cameraStop: vi.fn(),
  sampleStart: vi.fn(),
  sampleStop: vi.fn(),
}));

vi.mock("../api/client", async importOriginal => {
  const original = await importOriginal<typeof import("../api/client")>();
  return {
    ...original,
    api: {
      getModels: vi.fn(),
      createSession: vi.fn(),
      capture: vi.fn(),
      switchMode: vi.fn(),
      confirm: vi.fn(),
    },
  };
});
vi.mock("../api/liveSocket", () => ({ connectLive: vi.fn() }));
vi.mock("../camera/frameSampler", () => ({
  FrameSampler: class {
    start = mocks.sampleStart;
    stop = mocks.sampleStop;
  },
}));
vi.mock("../camera/useCamera", () => {
  const stream = {};
  const camera = { status: "ready", videoRef: { current: { srcObject: stream } }, stream, stop: mocks.cameraStop };
  return { useCamera: () => camera };
});

const input: InputLimits = {
  format: "jpeg",
  max_width: 640,
  max_height: 480,
  max_jpeg_bytes: 163840,
  max_message_bytes: 262144,
  max_fps: 10,
  required_sample_fps: null,
  window_samples: 1,
  mirrored: false,
};
const timestamp = "2026-11-30T12:00:00Z";
const initial: Session = {
  session_id: "session-1",
  mode: "alphabet",
  status: "paused",
  state_version: 1,
  expires_at: timestamp,
  absolute_expires_at: timestamp,
  idle_timeout_seconds: 900,
  reconnect_grace_seconds: 120,
  model_version: "alphabet-test",
  stream_id: null,
  recovery_enabled: false,
  transcript: { revision: 1, text: "ب", items: [], updated_at: timestamp },
};
const capturing: Session = { ...initial, status: "capturing", state_version: 2, stream_id: "alphabet-stream" };
const paused: Session = { ...initial, state_version: 3 };
const readyEvent: LiveEvent = {
  protocol_version: 1,
  type: "session.ready",
  session_id: initial.session_id,
  event_seq: 1,
  data: { session: initial, confirmation_policy: "manual" },
};

describe("translator session controller", () => {
  let receive: (event: LiveEvent) => void;
  let socket: ReturnType<typeof connectLive>;

  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getModels).mockResolvedValue({
      models: (["alphabet", "word"] as Mode[]).map(mode => ({
        mode,
        model_version: `${mode}-test`,
        ready: true,
        confirmation_policy: "manual",
        input,
        transcript_limits: { max_items: 2000, max_characters: 20000 },
      })),
    });
    vi.mocked(api.createSession).mockResolvedValue({ session: initial, token: "session-token" });
    vi.mocked(api.capture).mockImplementation(async (_session, _token, action) => (
      action === "pause" ? paused : capturing
    ));
    socket = { ready: Promise.resolve(readyEvent), readyState: WebSocket.OPEN, bufferedAmount: 0, close: vi.fn(), send: vi.fn() };
    vi.mocked(connectLive).mockImplementation((_id, _token, onEvent) => {
      receive = onEvent;
      onEvent(readyEvent);
      return socket;
    });
  });

  it("starts the new stream after switching the mode on the same session", async () => {
    const { result } = renderHook(() => useSessionController("alphabet"));
    await waitFor(() => expect(result.current.model?.ready).toBe(true));
    await act(() => result.current.startRecognition());
    const switched: Session = {
      ...capturing,
      state_version: 3,
      mode: "word",
      model_version: "word-test",
      stream_id: "word-stream",
    };
    vi.mocked(api.switchMode).mockImplementation(async () => {
      receive({ ...readyEvent, event_seq: 2, type: "session.state", data: { session: switched, reason: "mode_changed" } });
      return switched;
    });

    await act(() => result.current.switchMode("word"));

    expect(api.switchMode).toHaveBeenCalledWith(capturing, "session-token", "word");
    expect(connectLive).toHaveBeenCalledTimes(1);
    expect(mocks.cameraStop).not.toHaveBeenCalled();
    expect(mocks.sampleStart.mock.calls.map(call => call[2])).toEqual(["alphabet-stream", "word-stream"]);
    expect(result.current.state.session).toEqual(switched);
    expect(result.current.state.mode).toBe("word");
  });

  it("pauses when the page is hidden even when capture start is pending", async () => {
    const { result } = renderHook(() => useSessionController("alphabet"));
    await waitFor(() => expect(result.current.model?.ready).toBe(true));
    let resolveStart: (session: Session) => void = () => undefined;
    vi.mocked(api.capture).mockImplementationOnce(() => new Promise(resolve => {
      resolveStart = resolve;
    }));
    let start: Promise<void> | undefined;
    act(() => { start = result.current.startRecognition(); });
    await waitFor(() => expect(api.capture).toHaveBeenCalledWith(initial, "session-token", "start"));
    const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    try {
      act(() => { document.dispatchEvent(new Event("visibilitychange")); });
      expect(mocks.cameraStop).toHaveBeenCalled();
      await act(async () => {
        resolveStart(capturing);
        await start;
      });
      await waitFor(() => expect(result.current.state.session?.status).toBe("paused"));
      expect(api.capture).toHaveBeenCalledWith(capturing, "session-token", "pause");
      expect(mocks.sampleStart).not.toHaveBeenCalled();
    } finally {
      visibility.mockRestore();
    }
  });

  it("leaves a local preview open on a paused transcript update", async () => {
    const { result } = renderHook(() => useSessionController("alphabet"));
    await waitFor(() => expect(result.current.model?.ready).toBe(true));
    await act(() => result.current.startRecognition());
    await act(() => result.current.pauseCapture());
    mocks.cameraStop.mockClear();

    const updated: Session = { ...paused, transcript: { ...paused.transcript, revision: 2, text: "ب " } };
    act(() => receive({
      ...readyEvent,
      type: "transcript.updated",
      event_seq: 2,
      data: { session: updated, cause: "space", command_id: null, committed_item_id: null },
    }));

    expect(result.current.state.session?.transcript.text).toBe("ب ");
    expect(mocks.cameraStop).not.toHaveBeenCalled();
  });

  it("keeps the next preview when the previous confirmation response arrives late", async () => {
    const { result } = renderHook(() => useSessionController("alphabet"));
    await waitFor(() => expect(result.current.model?.ready).toBe(true));
    await act(() => result.current.startRecognition());

    const first: Candidate = {
      candidate_id: "first",
      stream_id: capturing.stream_id!,
      mode: "alphabet",
      label_id: "Alef",
      text: "ا",
      score: 0.99,
      stable: true,
      eligible: true,
      expires_in_ms: 2000,
      model_version: capturing.model_version!,
    };
    const next = { ...first, candidate_id: "next", label_id: "Beh", text: "ب" };
    const publish = (candidate: Candidate | null, event_seq: number) => receive({
      ...readyEvent,
      type: "candidate.updated",
      event_seq,
      data: { candidate },
    });
    act(() => publish(first, 2));
    vi.mocked(api.confirm).mockImplementation(async () => {
      publish(null, 3);
      publish(next, 4);
      return { ...capturing, transcript: { ...capturing.transcript, revision: 2, text: "با" } };
    });

    await act(() => result.current.confirmCandidate());

    expect(result.current.state.session?.transcript.text).toBe("با");
    expect(result.current.candidate).toEqual(next);
    expect(mocks.cameraStop).not.toHaveBeenCalled();
    expect(mocks.sampleStart).toHaveBeenCalledTimes(1);
  });
});
