import { useCallback, useEffect, useReducer, useRef } from "react";
import { ApiError, api, downloadBlob, downloadText } from "../api/client";
import {
  mergeSnapshot,
  type Candidate,
  type InputLimits,
  type LiveEvent,
  type Mode,
  type Session,
} from "../api/contracts";
import { connectLive, type LiveSocket } from "../api/liveSocket";
import { FrameSampler } from "../camera/frameSampler";
import { useCamera } from "../camera/useCamera";
import {
  initialTranslatorState,
  sessionReducer,
  type Notice,
} from "./sessionReducer";

/**
 * Translate transport and API failures into notices appropriate for the translator UI.
 *
 * @param error - Caught value from a command, request, or browser operation.
 * @returns Display text for a known failure or a generic connection message.
 */
function messageForError(error: unknown): string {
  if (error instanceof ApiError) {
    switch (error.code) {
      case "MODEL_UNAVAILABLE":
        return "This recognition mode is not available yet. Your camera preview remains local.";
      case "SOCKET_REQUIRED":
        return "Connect to the live service before starting recognition.";
      case "REVISION_CONFLICT":
        return "The transcript changed. Refresh the session and review your draft.";
      case "STATE_CONFLICT":
        return "The capture state changed. Review it before trying again.";
      case "CANDIDATE_UNAVAILABLE":
      case "STALE_STREAM":
        return "That preview is no longer ready to confirm. Wait for a fresh sign.";
      case "SPACE_NOT_ALLOWED":
        return "A space cannot be added at the beginning or after another space.";
      case "TRANSCRIPT_LIMIT":
        return "The transcript is full. Download or clear it before continuing.";
      case "SESSION_EXPIRED":
      case "SESSION_DELETED":
        return "This temporary session is no longer available.";
      case "CAPTURE_ACTIVE":
        return "Pause recognition before editing the transcript.";
    }
    return error.message;
  }
  if (error instanceof Error && error.name === "AbortError") {
    return "The request timed out. Check the connection and session status before retrying.";
  }
  return "Could not communicate with Signova. Check the backend connection and try again.";
}

/**
 * Build a translator notice payload for the reducer.
 *
 * @param tone - Severity and presentation tone.
 * @param text - User-facing notice text.
 * @returns Object holding the tone and text.
 */
function safeNotice(tone: Notice["tone"], text: string): Notice {
  return { tone, text };
}

// The editor saves a single correction item through PATCH /transcript.
const MAX_CORRECTION_CHARACTERS = 2000;

/**
 * Coordinate recognition, camera ownership, socket recovery, and authoritative transcript
 * operations for one translator page.
 *
 * @param initialMode - Mode used before a session snapshot supplies the active mode.
 * @returns Current translator state, camera and model data, candidate, limits, and action
 *   callbacks.
 */
export function useSessionController(initialMode: Mode) {
  const [state, dispatch] = useReducer(
    sessionReducer,
    initialMode,
    initialTranslatorState,
  );
  const mode = state.mode;
  const camera = useCamera();
  const samplerRef = useRef<FrameSampler | null>(null);
  const socketRef = useRef<LiveSocket | null>(null);
  const socketReadyRef = useRef(false);
  const tokenRef = useRef<string | null>(null);
  const sessionRef = useRef<Session | null>(null);
  const stateRef = useRef(state);
  const controllerGeneration = useRef(0);
  const busyRef = useRef(false);
  const retryTimer = useRef<number | null>(null);
  const retryAttempt = useRef(0);
  const reconnectDeadline = useRef<number | null>(null);
  const pauseRequested = useRef(false);
  /**
   * Represent the latest asynchronous pause handler for socket callbacks and deferred actions.
   *
   * @returns Promise for completion of the pause attempt.
   */
  /**
   * Supply an initial resolved pause callback before the real handler is assigned.
   *
   * @returns An already fulfilled promise with no value.
   */
  const pauseCaptureRef = useRef<() => Promise<void>>(async () => undefined);
  const draftRevision = useRef<number | null>(null);
  /** Represent the reconnect scheduler used by failure callbacks and pending retries. */
  /**
   * Supply an initial idle scheduler callback before the reconnect handler is assigned.
   *
   * @returns Undefined.
   */
  const scheduleReconnectRef = useRef<() => void>(() => undefined);
  /**
   * Represent the socket loss callback accessible to timers and sampler handlers.
   *
   * @param reason - Public reason code for the connection loss.
   */
  /**
   * Provide an inert initial socket loss handler before the real callback is assigned.
   *
   * @returns Undefined.
   */
  const loseSocketRef = useRef<(reason: string) => void>(() => undefined);
  const lastTrafficAt = useRef(performance.now());
  const pingNonce = useRef<string | null>(null);

  stateRef.current = state;
  sessionRef.current = state.session;

  /**
   * Show a notice in the translator reducer state.
   *
   * @param tone - Visual severity of the notice.
   * @param text - Text to display.
   */
  const setNotice = useCallback((tone: Notice["tone"], text: string) => {
    dispatch({ type: "NOTICE", notice: safeNotice(tone, text) });
  }, []);

  /** Clear the command lock and run a deferred capture pause when one was requested. */
  const finishCommand = useCallback(() => {
    busyRef.current = false;
    dispatch({ type: "PENDING", value: null });
    if (pauseRequested.current) {
      pauseRequested.current = false;
      void pauseCaptureRef.current();
    }
  }, []);

  /**
   * Merge a server snapshot only for the active session and notify the reducer of the accepted
   * versions.
   *
   * @param incoming - Server session received from a REST command or live event.
   * @returns Accepted snapshot, or the existing snapshot if the incoming session is different.
   */
  const applySnapshot = useCallback((incoming: Session) => {
    if (sessionRef.current && incoming.session_id !== sessionRef.current.session_id) {
      return sessionRef.current;
    }
    const accepted = mergeSnapshot(sessionRef.current, incoming);
    sessionRef.current = accepted;
    dispatch({ type: "SNAPSHOT", session: accepted });
    return accepted;
  }, []);

  /** Stop outgoing sampling and release the local camera before marking the preview off. */
  const stopLocalCapture = useCallback(() => {
    samplerRef.current?.stop();
    camera.stop();
    dispatch({ type: "CAMERA", status: "off" });
  }, [camera.stop]);

  const handleEvent = useCallback(
    /**
     * Apply server snapshots and candidate updates, route acknowledgments, and handle live
     * warnings and terminal events.
     *
     * @param event - Validated event from the current session socket.
     */
    (event: LiveEvent) => {
      lastTrafficAt.current = performance.now();
      switch (event.type) {
        case "session.ready":
          socketReadyRef.current = true;
          applySnapshot(event.data.session);
          dispatch({ type: "CONNECTION", status: "connected" });
          return;
        case "session.state":
        case "transcript.updated":
        case "session.ended": {
          const previous = sessionRef.current;
          const next = applySnapshot(event.data.session);
          if (
            next.status !== "capturing" &&
            (previous?.status === "capturing" || event.type === "session.ended")
          ) {
            stopLocalCapture();
          }
          if (event.type === "session.ended") {
            dispatch({
              type: "NOTICE",
              notice: safeNotice("info", "Session ended. Transcript is available for review."),
            });
          }
          return;
        }
        case "candidate.updated":
          dispatch({
            type: "CANDIDATE",
            candidate: event.data.candidate,
            deadline: event.data.candidate
              ? performance.now() + event.data.candidate.expires_in_ms
              : undefined,
          });
          return;
        case "frame.ack":
          samplerRef.current?.acknowledge(
            event.data.stream_id,
            event.data.frame_seq,
          );
          if (
            event.data.stream_id === sessionRef.current?.stream_id &&
            event.data.outcome === "discarded" &&
            event.data.reason
          ) {
            dispatch({
              type: "NOTICE",
              notice: safeNotice(
                "warning",
                `A camera sample was skipped (${event.data.reason}).`,
              ),
            });
          }
          return;
        case "pong":
          if (event.data.nonce === pingNonce.current) {
            pingNonce.current = null;
            lastTrafficAt.current = performance.now();
          }
          return;
        case "warning":
          dispatch({
            type: "NOTICE",
            notice: safeNotice("warning", event.data.message),
          });
          if (event.data.code === "insufficient_rate") void pauseCaptureRef.current();
          return;
        case "error":
          dispatch({
            type: "NOTICE",
            notice: safeNotice(
              "error",
              `${event.data.error.message} Support ID: ${event.data.request_id}`,
            ),
          });
          return;
        case "session.expired":
          socketReadyRef.current = false;
          stopLocalCapture();
          tokenRef.current = null;
          dispatch({ type: "TERMINAL", value: "expired" });
          dispatch({
            type: "NOTICE",
            notice: safeNotice(
              "warning",
              "The temporary server session expired. You can still copy or download the visible transcript.",
            ),
          });
          return;
        case "session.deleted":
          socketReadyRef.current = false;
          stopLocalCapture();
          tokenRef.current = null;
          dispatch({ type: "HIDE_TRANSCRIPT" });
          dispatch({ type: "TERMINAL", value: "deleted" });
          return;
      }
    },
    [applySnapshot, stopLocalCapture],
  );

  /**
   * Schedule one bounded reconnect attempt using jittered backoff within the server's reconnect
   * window.
   */
  const scheduleReconnect = useCallback(() => {
    if (
      retryTimer.current !== null ||
      !tokenRef.current ||
      !sessionRef.current ||
      sessionRef.current.status === "ended" ||
      stateRef.current.terminal
    ) {
      return;
    }
    if (
      reconnectDeadline.current === null ||
      performance.now() >= reconnectDeadline.current
    ) {
      tokenRef.current = null;
      dispatch({ type: "TERMINAL", value: "expired" });
      setNotice("warning", "The server session is no longer reachable. You can still copy or download the visible transcript.");
      return;
    }
    dispatch({ type: "CONNECTION", status: "reconnecting" });
    const attempt = retryAttempt.current++;
    const delay = Math.min(
      reconnectDeadline.current - performance.now(),
      Math.min(15_000, 1000 * 2 ** attempt) * (0.8 + Math.random() * 0.4),
    );
    const generation = controllerGeneration.current;
    /**
     * Read the latest session and reopen its socket for the same controller generation, retrying
     * recoverable connection failures.
     *
     * @returns Promise for completion of the scheduled reconnect attempt.
     */
    retryTimer.current = window.setTimeout(async () => {
      retryTimer.current = null;
      const current = sessionRef.current;
      const token = tokenRef.current;
      if (!current || !token) return;
      try {
        const latest = await api.readSession(current.session_id, token);
        if (generation !== controllerGeneration.current || tokenRef.current !== token) return;
        applySnapshot(latest);
        if (latest.status === "ended") {
          dispatch({ type: "CONNECTION", status: "offline" });
          return;
        }
        const nextSocket = connectLive(
          current.session_id,
          token,
          handleEvent,
          /**
           * Handle a replacement socket failure only if the reconnect attempt still belongs to
           * the current controller.
           *
           * @param reason - Failure reason emitted by the newly opened socket.
           */
          reason => {
            if (generation === controllerGeneration.current) loseSocketRef.current(reason);
          },
        );
        socketRef.current?.close(1000, "Replacing failed connection");
        socketRef.current = nextSocket;
        await nextSocket.ready;
        if (generation !== controllerGeneration.current || tokenRef.current !== token) return;
        socketReadyRef.current = true;
        retryAttempt.current = 0;
        reconnectDeadline.current = null;
        dispatch({ type: "CONNECTION", status: "connected" });
        setNotice("info", "Reconnected paused. Start the camera again to resume.");
      } catch (error) {
        if (generation !== controllerGeneration.current || tokenRef.current !== token) return;
        if (error instanceof ApiError && (error.status === 404 || error.status === 410)) {
          const deleted = error.code === "SESSION_DELETED";
          tokenRef.current = null;
          dispatch({ type: "TERMINAL", value: deleted ? "deleted" : "expired" });
          setNotice("warning", deleted
            ? "The server session was deleted."
            : "The server session is no longer available. You can still copy or download the visible transcript.");
          return;
        }
        dispatch({ type: "CONNECTION", status: "reconnecting" });
        scheduleReconnectRef.current();
      }
    }, delay);
  }, [applySnapshot, handleEvent, setNotice]);
  scheduleReconnectRef.current = scheduleReconnect;

  const loseSocket = useCallback(
    /**
     * Close a failed socket, stop the camera, clear pending preview, and schedule reconnect for
     * an active session.
     *
     * @param reason - Public reason code included in the connection notice.
     */
    (reason: string) => {
      const current = sessionRef.current;
      const socket = socketRef.current;
      socketRef.current = null;
      socketReadyRef.current = false;
      socket?.close(1000, "Connection lost");
      stopLocalCapture();
      dispatch({ type: "CANDIDATE", candidate: null });
      if (!current || current.status === "ended" || stateRef.current.terminal) {
        dispatch({ type: "CONNECTION", status: "offline" });
        return;
      }
      reconnectDeadline.current ??=
        performance.now() + current.reconnect_grace_seconds * 1000;
      dispatch({ type: "CONNECTION", status: "reconnecting" });
      setNotice("warning", `Connection lost (${reason}). Camera stopped; reconnecting paused.`);
      scheduleReconnectRef.current();
    },
    [setNotice, stopLocalCapture],
  );
  loseSocketRef.current = loseSocket;

  const openSocket = useCallback(
    /**
     * Replace the session's live socket and await authenticated readiness for the current
     * controller generation.
     *
     * @param sessionId - ID of the session to attach.
     * @param token - Session bearer capability.
     * @returns Promise that resolves after socket authentication.
     * @throws Error if the socket fails or the controller has been replaced.
     */
    async (sessionId: string, token: string): Promise<void> => {
      socketRef.current?.close(1000, "Opening session connection");
      const generation = controllerGeneration.current;
      dispatch({ type: "CONNECTION", status: "connecting" });
      /**
       * Report a socket failure only while the socket's controller generation is current.
       *
       * @param reason - Reason emitted by the opened socket.
       */
      const socket = connectLive(sessionId, token, handleEvent, reason => {
        if (generation === controllerGeneration.current) {
          loseSocketRef.current(reason);
        }
      });
      socketRef.current = socket;
      await socket.ready;
      if (generation !== controllerGeneration.current) {
        socket.close(1000, "Session controller was replaced");
        throw new Error("STALE_CONTROLLER");
      }
      socketReadyRef.current = true;
    },
    [handleEvent],
  );

  /**
   * Start the local camera preview without advancing server capture state, and report its
   * readiness.
   *
   * @returns Promise for completion of the camera start attempt.
   */
  const startCamera = useCallback(async () => {
    const stream = await camera.start();
    dispatch({ type: "CAMERA", status: stream ? "ready" : camera.status });
    if (!stream && camera.error) {
      setNotice("error", camera.error);
    }
  }, [camera, setNotice]);

  /**
   * Stop local camera and sampling immediately, then pause the server stream or defer the command
   * until a mutation finishes.
   *
   * @returns Promise for completion or deferral of the pause attempt.
   */
  const pauseCapture = useCallback(async () => {
    stopLocalCapture();
    dispatch({ type: "CANDIDATE", candidate: null });
    if (busyRef.current) {
      pauseRequested.current = true;
      return;
    }
    const current = sessionRef.current;
    const token = tokenRef.current;
    if (!current || !token || current.status !== "capturing") return;
    busyRef.current = true;
    dispatch({ type: "PENDING", value: "Pausing capture" });
    try {
      applySnapshot(await api.capture(current, token, "pause"));
      setNotice("success", "Recognition paused. Your confirmed text is unchanged.");
    } catch (error) {
      try {
        const latest = applySnapshot(await api.readSession(current.session_id, token));
        if (latest.status === "capturing") loseSocketRef.current("PAUSE_NOT_CONFIRMED");
      } catch {
        loseSocketRef.current("PAUSE_NOT_CONFIRMED");
      }
      if (error instanceof ApiError) setNotice("error", messageForError(error));
    } finally {
      finishCommand();
    }
  }, [applySnapshot, finishCommand, setNotice, stopLocalCapture]);
  pauseCaptureRef.current = pauseCapture;

  /**
   * Bind camera sampling to the server-issued stream and enforce its model input limits.
   *
   * @param session - Capturing session snapshot with its stream ID.
   * @param limits - Frame size, format, and rate limits advertised for the active model.
   * @throws Error if the camera, socket, stream, or sampler needed for capture is missing.
   */
  const startSampling = useCallback((session: Session, limits: InputLimits) => {
    if (pauseRequested.current) return;
    const video = camera.videoRef.current;
    const socket = socketRef.current;
    const sampler = samplerRef.current;
    if (!session.stream_id || !video?.srcObject || !socket || !sampler) {
      throw new Error("CAPTURE_STREAM_MISSING");
    }
    sampler.start(video, socket, session.stream_id, limits);
  }, [camera.videoRef]);

  /**
   * Create or resume an authorized session, authenticate the socket, start capture, and bind the
   * frame sampler.
   *
   * @returns Promise for completion of the start attempt.
   */
  const startRecognition = useCallback(async () => {
    if (busyRef.current || reconnectDeadline.current !== null || stateRef.current.terminal || stateRef.current.editing) return;
    if (camera.status !== "ready" || !camera.stream) {
      setNotice("warning", "Start the camera and wait for its preview before recognition.");
      return;
    }
    const model = stateRef.current.models[mode];
    if (
      stateRef.current.backendStatus !== "online" ||
      !model?.ready ||
      !model.input
    ) {
      setNotice("warning", "This model is currently unavailable. Camera preview remains local.");
      return;
    }
    busyRef.current = true;
    const generation = controllerGeneration.current;
    dispatch({ type: "PENDING", value: "Connecting recognition" });
    try {
      let session = sessionRef.current;
      let token = tokenRef.current;
      if (!session || !token) {
        const created = await api.createSession(mode);
        if (generation !== controllerGeneration.current) return;
        session = created.session;
        token = created.token;
        sessionRef.current = session;
        tokenRef.current = token;
        applySnapshot(session);
      }
      if (session.mode !== mode) {
        throw new Error("SESSION_MODE_MISMATCH");
      }
      if (
        !socketRef.current ||
        socketRef.current.readyState !== WebSocket.OPEN ||
        !socketReadyRef.current
      ) {
        await openSocket(session.session_id, token);
      }
      session = sessionRef.current ?? session;
      if (session.status === "capturing") {
        setNotice("info", "Recognition is already active.");
        return;
      }
      if (pauseRequested.current) return;
      const started = applySnapshot(await api.capture(session, token, "start"));
      if (generation !== controllerGeneration.current) return;
      dispatch({ type: "CONNECTION", status: "connected" });
      startSampling(started, model.input);
      setNotice("success", "Recognition is active. Confirm a stable preview to add it.");
    } catch (error) {
      if (generation !== controllerGeneration.current) return;
      if (sessionRef.current?.status === "capturing") pauseRequested.current = true;
      setNotice("error", messageForError(error));
    } finally {
      if (generation === controllerGeneration.current) finishCommand();
    }
  }, [applySnapshot, camera, finishCommand, mode, openSocket, setNotice, startSampling]);

  /**
   * Select an available model and update the session's recognition mode, replacing the frame
   * stream during active capture.
   *
   * @param targetMode - Target alphabet or word recognition mode.
   * @returns Promise for completion of the mode change attempt.
   */
  const switchMode = useCallback(async (targetMode: Mode) => {
    const currentState = stateRef.current;
    if (busyRef.current || reconnectDeadline.current !== null || currentState.editing || currentState.terminal || targetMode === currentState.mode) return;
    const model = stateRef.current.models[targetMode];
    const limits = model?.input;
    if (currentState.backendStatus !== "online" || !model?.ready || !limits) {
      setNotice("warning", "The selected recognition mode is currently unavailable.");
      return;
    }
    const current = sessionRef.current;
    const token = tokenRef.current;
    if (!current) {
      dispatch({ type: "SELECT_MODE", mode: targetMode });
      return;
    }
    if (!token || current.status === "ended" || current.status === "disconnected") return;

    /**
     * Merge the mode-change snapshot and restart frame sampling if it establishes a new active
     * stream.
     *
     * @param snapshot - Server snapshot returned by mutation or readback.
     * @returns Accepted session snapshot from the merge.
     */
    const updateCapture = (snapshot: Session) => {
      const updated = applySnapshot(snapshot);
      if (updated.mode === targetMode && updated.stream_id !== current.stream_id && updated.status === "capturing") {
        startSampling(updated, limits);
      }
      return updated;
    };

    busyRef.current = true;
    dispatch({ type: "PENDING", value: "Switching recognition mode" });
    try {
      updateCapture(await api.switchMode(current, token, targetMode));
      setNotice("success", targetMode === "alphabet" ? "Alphabet mode is active." : "Word mode is active.");
    } catch (error) {
      if (!(error instanceof ApiError && error.code === "MODEL_UNAVAILABLE")) {
        try {
          if (updateCapture(await api.readSession(current.session_id, token)).mode === targetMode) {
            setNotice("success", targetMode === "alphabet" ? "Alphabet mode is active." : "Word mode is active.");
            return;
          }
        } catch {
          loseSocketRef.current("MODE_CHANGE_UNCONFIRMED");
        }
      }
      setNotice("error", messageForError(error));
    } finally {
      finishCommand();
    }
  }, [applySnapshot, finishCommand, setNotice, startSampling]);

  /**
   * Confirm a fresh stable candidate and update the transcript from the authoritative reply.
   *
   * @returns Promise for completion of the confirmation attempt.
   */
  const confirmCandidate = useCallback(async () => {
    if (busyRef.current) return;
    const current = sessionRef.current;
    const token = tokenRef.current;
    const candidate = stateRef.current.candidate;
    if (
      !current ||
      !token ||
      !candidate ||
      !candidate.eligible ||
      !candidate.stable
    ) {
      setNotice("warning", "Wait for a stable, eligible preview.");
      return;
    }
    if (stateRef.current.candidateDeadline !== null &&
      performance.now() >= stateRef.current.candidateDeadline) {
      dispatch({ type: "CANDIDATE_CLEARED", candidateId: candidate.candidate_id });
      setNotice("warning", "That preview expired. Wait for a fresh sign.");
      return;
    }
    busyRef.current = true;
    const signType = current.mode === "alphabet" ? "Letter" : "Word";
    dispatch({ type: "PENDING", value: `Confirming ${signType.toLowerCase()}` });
    try {
      const updated = await api.confirm(
        current,
        token,
        candidate.candidate_id,
        candidate.stream_id,
      );
      applySnapshot(updated);
      dispatch({ type: "CANDIDATE_CLEARED", candidateId: candidate.candidate_id });
      setNotice("success", current.mode === "alphabet"
        ? "Letter confirmed. Sign the next letter."
        : "Word confirmed. Sign the next word.");
    } catch (error) {
      setNotice("error", messageForError(error));
      if (error instanceof ApiError && error.code === "CANDIDATE_UNAVAILABLE") {
        dispatch({ type: "CANDIDATE_CLEARED", candidateId: candidate.candidate_id });
      }
    } finally {
      finishCommand();
    }
  }, [applySnapshot, finishCommand, setNotice]);

  /**
   * Request an explicit alphabet space while capture is paused and merge the confirmed result.
   *
   * @returns Promise for completion of the space request.
   */
  const addSpace = useCallback(async () => {
    const current = sessionRef.current;
    const token = tokenRef.current;
    if (!current || !token || current.status !== "paused" || busyRef.current) {
      setNotice("warning", "Pause the camera before adding an alphabet space.");
      return;
    }
    busyRef.current = true;
    dispatch({ type: "PENDING", value: "Adding space" });
    try {
      applySnapshot(await api.addSpace(current, token));
      setNotice("success", "Space added.");
    } catch (error) {
      setNotice("error", messageForError(error));
    } finally {
      finishCommand();
    }
  }, [applySnapshot, finishCommand, setNotice]);

  /**
   * Pause capture if needed, then open a correction draft at the current transcript revision.
   *
   * @returns Promise for completion of the editor-opening attempt.
   */
  const openEditor = useCallback(async () => {
    if (busyRef.current) return;
    const current = sessionRef.current;
    if (!current || stateRef.current.terminal || current.status === "ended") return;
    if (current.status === "capturing") await pauseCapture();
    const latest = sessionRef.current;
    if (!latest || stateRef.current.terminal || latest.status !== "paused") return;
    draftRevision.current = latest.transcript.revision;
    dispatch({ type: "EDITOR_OPEN", text: latest.transcript.text });
  }, [pauseCapture]);

  /**
   * Update the correction draft in local reducer state.
   *
   * @param text - New draft text from the transcript editor.
   */
  const changeDraft = useCallback((text: string) => {
    dispatch({ type: "EDITOR_DRAFT", text });
  }, []);

  /** Discard the correction draft and clear its revision guard. */
  const closeEditor = useCallback(() => {
    draftRevision.current = null;
    dispatch({ type: "EDITOR_CLOSE" });
  }, []);

  /**
   * Validate a correction against the original revision and character limit, then save it through
   * the session API.
   *
   * @returns Promise for completion of the save attempt.
   */
  const saveEditor = useCallback(async () => {
    const current = sessionRef.current;
    const token = tokenRef.current;
    const draft = stateRef.current.draft;
    if (!current || !token || busyRef.current || current.status !== "paused") return;
    if (current.transcript.revision !== draftRevision.current) {
      setNotice("error", "The transcript changed while you were editing. Reopen the editor to use the latest text.");
      return;
    }
    const maxCharacters = Math.min(
      MAX_CORRECTION_CHARACTERS,
      stateRef.current.models[current.mode]?.transcript_limits.max_characters ?? MAX_CORRECTION_CHARACTERS,
    );
    if ([...draft].length > maxCharacters) {
      setNotice(
        "error",
        `The edit must be no more than ${maxCharacters.toLocaleString()} Unicode characters.`,
      );
      return;
    }
    busyRef.current = true;
    dispatch({ type: "PENDING", value: "Saving correction" });
    try {
      applySnapshot(await api.replaceTranscript(current, token, draft));
      closeEditor();
      setNotice("success", "Transcript correction saved.");
    } catch (error) {
      setNotice("error", messageForError(error));
    } finally {
      finishCommand();
    }
  }, [applySnapshot, closeEditor, finishCommand, setNotice]);

  /**
   * Stop the camera and hide local text while requesting a server clear, then verify ambiguous
   * outcomes by reading the session.
   *
   * @returns Promise for completion of the clear attempt and any readback.
   */
  const clearTranscript = useCallback(async () => {
    const current = sessionRef.current;
    const token = tokenRef.current;
    if (!current || !token || busyRef.current) return;
    busyRef.current = true;
    stopLocalCapture();
    dispatch({ type: "HIDE_TRANSCRIPT" });
    dispatch({ type: "PENDING", value: "Clearing transcript" });
    try {
      applySnapshot(await api.clearTranscript(current, token));
      dispatch({ type: "SHOW_TRANSCRIPT" });
      setNotice("success", "Transcript cleared. Recognition is paused.");
    } catch (error) {
      setNotice(
        "error",
        `Text is hidden on this page while server clear is checked. ${messageForError(error)}`,
      );
      try {
        const latest = await api.readSession(current.session_id, token);
        applySnapshot(latest);
        if (!latest.transcript.text) {
          dispatch({ type: "SHOW_TRANSCRIPT" });
          setNotice("success", "Transcript clear was confirmed by the server.");
        }
      } catch {
        setNotice(
          "error",
          "Text remains hidden on this page; server deletion is still unconfirmed.",
        );
      }
    } finally {
      finishCommand();
    }
  }, [applySnapshot, finishCommand, setNotice, stopLocalCapture]);

  /**
   * Stop capture and request an ended, read-only review state, closing the live socket on
   * success.
   *
   * @returns Promise resolving to true if the server confirmed the end, or false if it could not
   *   be completed.
   */
  const endSession = useCallback(async () => {
    const current = sessionRef.current;
    const token = tokenRef.current;
    if (!current || !token || busyRef.current) return false;
    busyRef.current = true;
    stopLocalCapture();
    dispatch({ type: "PENDING", value: "Ending session" });
    try {
      applySnapshot(await api.endSession(current, token));
      socketRef.current?.close(1000, "Session ended");
      socketRef.current = null;
      socketReadyRef.current = false;
      dispatch({ type: "CONNECTION", status: "offline" });
      setNotice("success", "Session ended. This transcript is now read-only.");
      return true;
    } catch (error) {
      setNotice("error", `Camera is off. ${messageForError(error)}`);
      return false;
    } finally {
      finishCommand();
    }
  }, [applySnapshot, finishCommand, setNotice, stopLocalCapture]);

  /**
   * Hide the transcript, stop video, and request deletion of the temporary server session.
   *
   * @returns Promise for completion of the delete attempt.
   */
  const deleteSession = useCallback(async () => {
    const current = sessionRef.current;
    const token = tokenRef.current;
    if (!current || !token || busyRef.current) return;
    busyRef.current = true;
    stopLocalCapture();
    dispatch({ type: "HIDE_TRANSCRIPT" });
    dispatch({ type: "PENDING", value: "Deleting session" });
    try {
      await api.deleteSession(current.session_id, token);
      tokenRef.current = null;
      sessionRef.current = null;
      socketRef.current?.close(1000, "Session deleted");
      socketRef.current = null;
      socketReadyRef.current = false;
      dispatch({ type: "TERMINAL", value: "deleted" });
      setNotice("success", "Session deleted.");
    } catch (error) {
      setNotice(
        "error",
        `Text is removed from this page; server deletion is unconfirmed. ${messageForError(error)}`,
      );
    } finally {
      finishCommand();
    }
  }, [finishCommand, setNotice, stopLocalCapture]);

  /**
   * Copy visible confirmed transcript text to the clipboard and report the result.
   *
   * @returns Promise for completion of the copy attempt.
   */
  const copyTranscript = useCallback(async () => {
    const text = stateRef.current.hiddenTranscript
      ? ""
      : sessionRef.current?.transcript.text ?? "";
    if (!text) {
      setNotice("info", "There is no confirmed transcript to copy.");
      return;
    }
    try {
      await navigator.clipboard.writeText(text);
      setNotice("success", "Confirmed transcript copied.");
    } catch {
      setNotice("error", "Copy was blocked. Select the transcript text to copy it manually.");
    }
  }, [setNotice]);

  /**
   * Download the current confirmed revision, falling back to the visible snapshot when
   * appropriate.
   *
   * @returns Promise for completion of the export attempt.
   */
  const downloadTranscript = useCallback(async () => {
    if (busyRef.current) return;
    const current = sessionRef.current;
    if (stateRef.current.hiddenTranscript || !current?.transcript.text) {
      setNotice("info", "There is no confirmed transcript to download.");
      return;
    }
    const token = tokenRef.current;
    if (!token) {
      downloadText(current.transcript.text);
      setNotice("success", "Visible transcript download requested.");
      return;
    }
    busyRef.current = true;
    dispatch({ type: "PENDING", value: "Downloading transcript" });
    try {
      const blob = await api.exportTranscript(current, token);
      if (stateRef.current.hiddenTranscript || sessionRef.current?.session_id !== current.session_id) return;
      if (blob) {
        downloadBlob(blob);
        setNotice("success", "Transcript download requested.");
      } else {
        setNotice("info", "There is no confirmed transcript to download.");
      }
    } catch (error) {
      if (error instanceof ApiError && error.code === "SESSION_DELETED") {
        tokenRef.current = null;
        dispatch({ type: "TERMINAL", value: "deleted" });
      } else if (
        !stateRef.current.hiddenTranscript &&
        sessionRef.current?.transcript === current.transcript &&
        (!(error instanceof ApiError) || error.code === "SESSION_EXPIRED")
      ) {
        downloadText(current.transcript.text);
        setNotice("success", "Visible transcript download requested.");
        return;
      }
      setNotice("error", messageForError(error));
    } finally {
      finishCommand();
    }
  }, [finishCommand, setNotice]);

  /**
   * Reload model readiness and input limits and update the backend status in reducer state.
   *
   * @returns Promise for completion of catalogue loading.
   */
  const refreshModels = useCallback(async () => {
    dispatch({ type: "CATALOGUE_LOADING" });
    try {
      const catalogue = await api.getModels();
      dispatch({ type: "CATALOGUE_READY", models: catalogue.models });
    } catch {
      dispatch({
        type: "CATALOGUE_FAILED",
        message: "Signova backend is unreachable. Retry after the service is available.",
      });
    }
  }, []);

  /** Request the model catalogue when the controller mounts or its refresh callback changes. */
  useEffect(() => {
    void refreshModels();
  }, [refreshModels]);

  /** Mirror the camera hook's current status into the translator reducer. */
  useEffect(() => {
    dispatch({ type: "CAMERA", status: camera.status });
  }, [camera.status]);

  /**
   * Watch page visibility so capture pauses when the tab is hidden.
   *
   * @returns Cleanup callback that removes the visibility listener.
   */
  useEffect(() => {
    /** Pause capture when a visibility change leaves the document hidden. */
    const pauseWhenHidden = () => {
      if (document.visibilityState === "hidden") void pauseCapture();
    };
    document.addEventListener("visibilitychange", pauseWhenHidden);
    /** Remove the page visibility listener on effect cleanup. */
    return () => document.removeEventListener("visibilitychange", pauseWhenHidden);
  }, [pauseCapture]);

  /**
   * Create the frame sampler for this controller and install its teardown.
   *
   * @returns Cleanup callback that ends local transport work as the controller unmounts.
   */
  useEffect(() => {
    /**
     * Treat frame sampling and transport failures as connection loss.
     *
     * @param reason - Reason reported by the frame sampler.
     */
    samplerRef.current = new FrameSampler(reason => {
      loseSocketRef.current(reason);
    });
    /**
     * Invalidate pending callbacks and retries, stop frame sampling, request a best-effort pause,
     * and release the socket and token.
     */
    return () => {
      controllerGeneration.current += 1;
      if (retryTimer.current !== null) window.clearTimeout(retryTimer.current);
      samplerRef.current?.stop();
      const session = sessionRef.current;
      const token = tokenRef.current;
      if (
        session?.status === "capturing" &&
        token &&
        socketReadyRef.current
      ) {
        /** Log an unconfirmed pause during navigation without blocking teardown. */
        void api.capture(session, token, "pause").catch(() => {
          console.warn("Signova could not confirm capture pause on navigation.");
        });
      }
      socketRef.current?.close(1000, "Translator page closed");
      socketRef.current = null;
      socketReadyRef.current = false;
      tokenRef.current = null;
    };
  }, []);

  /**
   * Maintain a socket heartbeat while the translator is connected.
   *
   * @returns Timer cleanup callback when connected, otherwise undefined.
   */
  useEffect(() => {
    if (state.connection !== "connected") return;
    /**
     * Send a periodic ping or treat the connection as lost after an inactivity timeout or send
     * failure.
     */
    const heartbeat = window.setInterval(() => {
      const socket = socketRef.current;
      if (!socket || socket.readyState !== WebSocket.OPEN) return;
      if (performance.now() - lastTrafficAt.current > 45_000) {
        loseSocketRef.current("HEARTBEAT_TIMEOUT");
        return;
      }
      const nonce = crypto.randomUUID();
      pingNonce.current = nonce;
      try {
        socket.send({ protocol_version: 1, type: "ping", nonce });
      } catch {
        loseSocketRef.current("PING_SEND_FAILED");
      }
    }, 15_000);
    /** Stop the heartbeat interval when leaving the connected state or unmounting. */
    return () => window.clearInterval(heartbeat);
  }, [state.connection]);

  /** Dismiss the current translator notice. */
  const clearNotice = useCallback(() => {
    dispatch({ type: "NOTICE", notice: null });
  }, []);

  /**
   * Clear a preview by ID so a stale expiration cannot discard a newer candidate.
   *
   * @param candidateId - ID of the candidate whose timer expired.
   */
  const expireCandidate = useCallback((candidateId: string) => {
    dispatch({ type: "CANDIDATE_CLEARED", candidateId });
  }, []);

  const model = state.models[mode] ?? null;
  const candidate: Candidate | null =
    state.candidateDeadline !== null &&
    performance.now() >= state.candidateDeadline
      ? null
      : state.candidate;

  return {
    state,
    model,
    camera,
    candidate,
    maxCorrectionCharacters: Math.min(
      MAX_CORRECTION_CHARACTERS,
      model?.transcript_limits.max_characters ?? MAX_CORRECTION_CHARACTERS,
    ),
    startCamera,
    stopCamera: pauseCapture,
    startRecognition,
    switchMode,
    pauseCapture,
    confirmCandidate,
    addSpace,
    openEditor,
    changeDraft,
    closeEditor,
    saveEditor,
    clearTranscript,
    endSession,
    deleteSession,
    copyTranscript,
    downloadTranscript,
    refreshModels,
    clearNotice,
    expireCandidate,
    setNotice,
  };
}
