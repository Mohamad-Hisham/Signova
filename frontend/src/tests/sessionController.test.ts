// @vitest-environment jsdom
import { act, renderHook, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api/client";
import type { Candidate, InputLimits, LiveEvent, Mode, Session } from "../api/contracts";
import { connectLive } from "../api/liveSocket";
import { useSessionController } from "../app/sessionController";

/**
 * Create the hoisted spies shared by the camera and sampler mocks.
 *
 * @returns Object with camera stop and sampler start and stop mocks.
 */
const mocks = vi.hoisted(() => ({
  cameraStop: vi.fn(),
  sampleStart: vi.fn(),
  sampleStop: vi.fn(),
}));

/**
 * Keep the API module's helpers and replace server operations with test doubles.
 *
 * @param importOriginal - Vitest callback that imports the real API module.
 * @returns Promise for a module object exposing the helper exports and mocked requests.
 */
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
/**
 * Replace socket creation with a test double for controlled event delivery.
 *
 * @returns Mock module with a configurable connectLive spy.
 */
vi.mock("../api/liveSocket", () => ({ connectLive: vi.fn() }));
/**
 * Replace the real frame sampler with an object exposing shared test spies.
 *
 * @returns Mock module whose FrameSampler uses the recorded start and stop calls.
 */
vi.mock("../camera/frameSampler", () => ({
  FrameSampler: class {
    start = mocks.sampleStart;
    stop = mocks.sampleStop;
  },
}));
/**
 * Supply a ready camera preview during controller tests.
 *
 * @returns Mock useCamera module providing a synthetic stream and a stop spy.
 */
vi.mock("../camera/useCamera", () => {
  const stream = {};
  const camera = { status: "ready", videoRef: { current: { srcObject: stream } }, stream, stop: mocks.cameraStop };
  /**
   * Expose the same ready camera object throughout the test render.
   *
   * @returns Mock camera state with video ref, stream, and stop method.
   */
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

/** Group controller tests around shared session, socket, and camera fixtures. */
describe("translator session controller", () => {
  /**
   * Deliver a synthetic live event using the mounted controller's event handler.
   *
   * @param event - Versioned server event to inject.
   */
  let receive: (event: LiveEvent) => void;
  let socket: ReturnType<typeof connectLive>;

  /**
   * Reset the spies and install deterministic model, session, capture, and socket behavior before
   * each test.
   */
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(api.getModels).mockResolvedValue({
      /**
       * Create a ready catalogue entry for one supported mode.
       *
       * @param mode - Recognition mode used by the test model.
       * @returns Versioned model record with test input and transcript limits.
       */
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
    /**
     * Return the fixture snapshot for a start or pause command.
     *
     * @param _session - Session snapshot passed by the controller, unused by the stub.
     * @param _token - Bearer token passed by the controller, unused by the stub.
     * @param action - Requested capture action.
     * @returns Promise resolving to the capturing or paused fixture.
     */
    vi.mocked(api.capture).mockImplementation(async (_session, _token, action) => (
      action === "pause" ? paused : capturing
    ));
    socket = { ready: Promise.resolve(readyEvent), readyState: WebSocket.OPEN, bufferedAmount: 0, close: vi.fn(), send: vi.fn() };
    /**
     * Capture the live event handler and immediately signal that the fixture socket is ready.
     *
     * @param _id - Session ID from the controller, unused by the stub.
     * @param _token - Session token from the controller, unused by the stub.
     * @param onEvent - Event handler used to send synthetic server events.
     * @returns Fake ready socket.
     */
    vi.mocked(connectLive).mockImplementation((_id, _token, onEvent) => {
      receive = onEvent;
      onEvent(readyEvent);
      return socket;
    });
  });

  /**
   * Verify that a mode change uses the same session and socket and binds sampling to its fresh
   * stream.
   */
  it("starts the new stream after switching the mode on the same session", async () => {
    /**
     * Mount the alphabet session controller for the mode switch case.
     *
     * @returns Controller hook state and methods exposed through the test render.
     */
    const { result } = renderHook(() => useSessionController("alphabet"));
    /** Wait until the test controller sees the loaded alphabet model. */
    await waitFor(() => expect(result.current.model?.ready).toBe(true));
    /**
     * Start recognition before exercising the mode switch.
     *
     * @returns Promise for the controller's start attempt.
     */
    await act(() => result.current.startRecognition());
    const switched: Session = {
      ...capturing,
      state_version: 3,
      mode: "word",
      model_version: "word-test",
      stream_id: "word-stream",
    };
    /**
     * Simulate a mode-change socket event preceding the REST response.
     *
     * @returns Promise for the new capturing word-mode snapshot.
     */
    vi.mocked(api.switchMode).mockImplementation(async () => {
      receive({ ...readyEvent, event_seq: 2, type: "session.state", data: { session: switched, reason: "mode_changed" } });
      return switched;
    });

    /**
     * Request word mode while the alphabet stream is active.
     *
     * @returns Promise for completion of the mocked mode switch.
     */
    await act(() => result.current.switchMode("word"));

    expect(api.switchMode).toHaveBeenCalledWith(capturing, "session-token", "word");
    expect(connectLive).toHaveBeenCalledTimes(1);
    expect(mocks.cameraStop).not.toHaveBeenCalled();
    /**
     * Read the stream ID passed to each sampler start call.
     *
     * @param call - Recorded sampler argument tuple.
     * @returns Stream ID passed as the sampler's third argument.
     */
    expect(mocks.sampleStart.mock.calls.map(call => call[2])).toEqual(["alphabet-stream", "word-stream"]);
    expect(result.current.state.session).toEqual(switched);
    expect(result.current.state.mode).toBe("word");
  });

  /**
   * Verify that hiding the tab during a pending start stops the camera and defers the server
   * pause until start resolves.
   */
  it("pauses when the page is hidden even when capture start is pending", async () => {
    /**
     * Mount the controller for the pending-visibility case.
     *
     * @returns Controller hook initialized in alphabet mode.
     */
    const { result } = renderHook(() => useSessionController("alphabet"));
    /** Wait for model availability before issuing the pending start. */
    await waitFor(() => expect(result.current.model?.ready).toBe(true));
    /**
     * Hold the successful completion callback for the mocked capture start.
     *
     * @param session - Capturing session snapshot to resolve the start with.
     */
    /**
     * Provide a temporary inert callback before the pending start installs its resolver.
     *
     * @returns Undefined.
     */
    let resolveStart: (session: Session) => void = () => undefined;
    /**
     * Replace the next capture response with a manually controlled promise.
     *
     * @returns Pending promise for the session snapshot.
     */
    /**
     * Retain the promise resolver so the test can complete capture after hiding the document.
     *
     * @param resolve - Callback that resolves the mocked API request with a session.
     */
    vi.mocked(api.capture).mockImplementationOnce(() => new Promise(resolve => {
      resolveStart = resolve;
    }));
    let start: Promise<void> | undefined;
    /** Begin the recognition start attempt and record its promise for later completion. */
    act(() => { start = result.current.startRecognition(); });
    /** Wait until the hook sends the start command with the fixture session and authorization. */
    await waitFor(() => expect(api.capture).toHaveBeenCalledWith(initial, "session-token", "start"));
    const visibility = vi.spyOn(document, "visibilityState", "get").mockReturnValue("hidden");
    try {
      /** Raise a visibility event after changing the document state to hidden. */
      act(() => { document.dispatchEvent(new Event("visibilitychange")); });
      expect(mocks.cameraStop).toHaveBeenCalled();
      /**
       * Release the pending start and allow the controller to process the deferred pause.
       *
       * @returns Promise resolving after the start attempt settles.
       */
      await act(async () => {
        resolveStart(capturing);
        await start;
      });
      /** Wait for the controller to apply the paused session snapshot. */
      await waitFor(() => expect(result.current.state.session?.status).toBe("paused"));
      expect(api.capture).toHaveBeenCalledWith(capturing, "session-token", "pause");
      expect(mocks.sampleStart).not.toHaveBeenCalled();
    } finally {
      visibility.mockRestore();
    }
  });

  /** Verify that a transcript-only update while paused leaves the still-open camera preview alone. */
  it("leaves a local preview open on a paused transcript update", async () => {
    /**
     * Mount the alphabet controller for the transcript-only update case.
     *
     * @returns Hook state and callbacks under test.
     */
    const { result } = renderHook(() => useSessionController("alphabet"));
    /** Wait for the test model to be reported ready. */
    await waitFor(() => expect(result.current.model?.ready).toBe(true));
    /**
     * Start recognition to establish the active session and stream.
     *
     * @returns Promise for completion of the controller's mocked start.
     */
    await act(() => result.current.startRecognition());
    /**
     * Pause recognition before injecting a transcript-only event.
     *
     * @returns Promise for completion of the controller's mocked pause.
     */
    await act(() => result.current.pauseCapture());
    mocks.cameraStop.mockClear();

    const updated: Session = { ...paused, transcript: { ...paused.transcript, revision: 2, text: "ب " } };
    /** Inject a newer transcript snapshot with the same paused session state. */
    act(() => receive({
      ...readyEvent,
      type: "transcript.updated",
      event_seq: 2,
      data: { session: updated, cause: "space", command_id: null, committed_item_id: null },
    }));

    expect(result.current.state.session?.transcript.text).toBe("ب ");
    expect(mocks.cameraStop).not.toHaveBeenCalled();
  });

  /**
   * Verify that an older confirmation response cannot clear the next candidate shown by the live
   * socket.
   */
  it("keeps the next preview when the previous confirmation response arrives late", async () => {
    /**
     * Mount the alphabet session controller for the confirmation ordering case.
     *
     * @returns Hook state and callbacks under test.
     */
    const { result } = renderHook(() => useSessionController("alphabet"));
    /** Wait for model readiness before starting recognition. */
    await waitFor(() => expect(result.current.model?.ready).toBe(true));
    /**
     * Start recognition and establish the capturing fixture stream.
     *
     * @returns Promise for completion of the mocked start.
     */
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
    /**
     * Send a sequenced candidate update through the stored socket event handler.
     *
     * @param candidate - Preview for the active stream, or null to clear it.
     * @param event_seq - Sequence number for the synthetic live event.
     */
    const publish = (candidate: Candidate | null, event_seq: number) => receive({
      ...readyEvent,
      type: "candidate.updated",
      event_seq,
      data: { candidate },
    });
    /** Send the first eligible preview before calling confirmation. */
    act(() => publish(first, 2));
    /**
     * Simulate preview clear and replacement arriving before the confirmation response.
     *
     * @returns Promise for the snapshot containing the newly confirmed transcript.
     */
    vi.mocked(api.confirm).mockImplementation(async () => {
      publish(null, 3);
      publish(next, 4);
      return { ...capturing, transcript: { ...capturing.transcript, revision: 2, text: "با" } };
    });

    /**
     * Confirm the visible preview and settle the mocked response so the final state can be
     * asserted.
     *
     * @returns Promise for completion of the controller's confirmation.
     */
    await act(() => result.current.confirmCandidate());

    expect(result.current.state.session?.transcript.text).toBe("با");
    expect(result.current.candidate).toEqual(next);
    expect(mocks.cameraStop).not.toHaveBeenCalled();
    expect(mocks.sampleStart).toHaveBeenCalledTimes(1);
  });
});
