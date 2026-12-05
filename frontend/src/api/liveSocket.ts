import { parseLiveEvent, type LiveEvent } from "./contracts";
import { liveSessionUrl } from "./endpoints";

export type LiveSocket = {
  ready: Promise<LiveEvent>;
  /**
   * Send a JSON value through an open live connection.
   *
   * @param value - Serializable client protocol message.
   */
  send(value: unknown): void;
  /**
   * Dispose of a live connection and request socket closure.
   *
   * @param code - Optional WebSocket status code.
   * @param reason - Optional closing reason.
   */
  close(code?: number, reason?: string): void;
  /**
   * Read the transport's current WebSocket lifecycle state.
   *
   * @returns Numeric WebSocket readyState.
   */
  get readyState(): number;
  /**
   * Read the amount of queued network output.
   *
   * @returns Number of bytes pending transmission.
   */
  get bufferedAmount(): number;
};

/**
 * Open a session socket, authenticate it with the first message, and manage ready and failure
 * transitions.
 *
 * @param sessionId - ID of the session to attach.
 * @param token - Session bearer capability sent in the auth message.
 * @param onEvent - Callback receiving each validated live event.
 * @param onFailure - Callback receiving a machine-readable connection failure once.
 * @returns LiveSocket with methods, transport status, and a promise for session.ready.
 */
export function connectLive(
  sessionId: string,
  token: string,
  /**
   * Handle one validated server event on the live connection.
   *
   * @param event - Live event validated for the current session.
   */
  onEvent: (event: LiveEvent) => void,
  /**
   * Handle a failure in socket connection, authentication, or incoming event validation.
   *
   * @param reason - Public reason code describing the failure.
   */
  onFailure: (reason: string) => void,
): LiveSocket {
  const socket = new WebSocket(liveSessionUrl(sessionId));
  let disposed = false;
  let failed = false;
  /**
   * Resolve the ready promise when the server sends session.ready.
   *
   * @param event - Validated readiness event returned to the caller.
   */
  /** Provide a harmless initial resolver until the ready promise installs its resolver. */
  let readyResolve: (event: LiveEvent) => void = () => undefined;
  /**
   * Reject the ready promise if the socket fails or is disposed.
   *
   * @param cause - Error describing why readiness could not be reached.
   */
  /** Provide a harmless initial rejecter until the ready promise installs its callback. */
  let readyReject: (cause: Error) => void = () => undefined;
  let readyTimer = 0;

  /**
   * Capture the ready promise callbacks for use by socket event handlers.
   *
   * @param resolve - Callback that resolves the promise with readiness.
   * @param reject - Callback that rejects the promise with a connection error.
   */
  const ready = new Promise<LiveEvent>((resolve, reject) => {
    readyResolve = resolve;
    readyReject = reject;
  });

  /**
   * Report the first failure, stop the readiness timer, and reject pending readiness.
   *
   * @param reason - Machine-readable failure reason.
   */
  const fail = (reason: string) => {
    if (disposed || failed) return;
    failed = true;
    window.clearTimeout(readyTimer);
    readyReject(new Error(reason));
    onFailure(reason);
  };

  /** Send session authentication on transport open and set the authentication deadline. */
  const handleOpen = () => {
    if (disposed) return;
    window.clearTimeout(readyTimer);
    /**
     * Fail authentication and close the transport if the server does not confirm readiness in
     * time.
     */
    readyTimer = window.setTimeout(() => {
      fail("SOCKET_AUTH_TIMEOUT");
      socket.close(1000, "Authentication timeout");
    }, 5000);
    try {
      socket.send(
        JSON.stringify({
          protocol_version: 1,
          type: "auth",
          session_token: token,
        }),
      );
    } catch {
      fail("SOCKET_AUTH_SEND_FAILED");
    }
  };

  /**
   * Parse the incoming JSON envelope, resolve readiness when applicable, and dispatch the event.
   *
   * @param message - Browser MessageEvent containing the raw socket data.
   */
  const handleMessage = (message: MessageEvent<unknown>) => {
    if (disposed) return;
    try {
      if (typeof message.data !== "string") {
        throw new Error("BINARY_EVENT");
      }
      const event = parseLiveEvent(JSON.parse(message.data), sessionId);
      if (event.type === "session.ready") {
        window.clearTimeout(readyTimer);
        readyResolve(event);
      }
      onEvent(event);
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "";
      const reason = /^[A-Z0-9_]+$/.test(message)
        ? message
        : "INVALID_LIVE_EVENT";
      fail(reason);
      socket.close(1000, "Invalid live event");
    }
  };

  /** Report an unexpected transport close unless the client already disposed of the connection. */
  const handleClose = () => {
    if (!disposed) fail("SOCKET_CLOSED");
  };

  /** Report a browser WebSocket error unless the client already disposed of the connection. */
  const handleError = () => {
    if (!disposed) fail("SOCKET_ERROR");
  };

  socket.addEventListener("open", handleOpen);
  socket.addEventListener("message", handleMessage);
  socket.addEventListener("close", handleClose);
  socket.addEventListener("error", handleError);
  /** Fail readiness if the socket does not open within the connection deadline. */
  readyTimer = window.setTimeout(() => fail("SOCKET_CONNECTION_TIMEOUT"), 5000);

  return {
    ready,
    /**
     * Serialize a message and send it on the open WebSocket.
     *
     * @param value - JSON-compatible value to transmit.
     * @throws Error when the socket is not open.
     */
    send(value) {
      if (socket.readyState !== WebSocket.OPEN) {
        throw new Error("SOCKET_NOT_OPEN");
      }
      socket.send(JSON.stringify(value));
    },
    /**
     * Clear the readiness timer, remove event listeners, and close the transport if still active.
     *
     * @param code - Optional socket close code, defaulting to normal closure.
     * @param reason - Optional close reason shown by the transport.
     */
    close(code = 1000, reason = "Client closed session") {
      if (disposed) return;
      disposed = true;
      window.clearTimeout(readyTimer);
      readyReject(new Error("SOCKET_CLOSED"));
      socket.removeEventListener("open", handleOpen);
      socket.removeEventListener("message", handleMessage);
      socket.removeEventListener("close", handleClose);
      socket.removeEventListener("error", handleError);
      if (
        socket.readyState === WebSocket.CONNECTING ||
        socket.readyState === WebSocket.OPEN
      ) {
        socket.close(code, reason);
      }
    },
    /**
     * Read the underlying browser WebSocket state.
     *
     * @returns Numeric readyState of the transport.
     */
    get readyState() {
      return socket.readyState;
    },
    /**
     * Read the underlying WebSocket send-buffer size.
     *
     * @returns Number of queued bytes awaiting transmission.
     */
    get bufferedAmount() {
      return socket.bufferedAmount;
    },
  };
}
