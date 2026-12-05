import {
  ModelCatalogueSchema,
  SessionSchema,
  SignLibrarySchema,
  VocabularySchema,
  type Mode,
  type ModelCatalogue,
  type Session,
  type SignLibraryCatalogue,
  type Vocabulary,
} from "./contracts";
import { API_BASE } from "./endpoints";

export class ApiError extends Error {
  /**
   * Construct an HTTP API error with public diagnostics.
   *
   * @param status - HTTP response status.
   * @param code - Machine-readable code from the API or a status fallback.
   * @param message - Public error message, defaulting to the error code.
   * @param requestId - Optional server correlation identifier.
   */
  constructor(
    readonly status: number,
    readonly code: string,
    message = code,
    readonly requestId: string | null = null,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

/**
 * Generate a browser UUID for a single mutation command.
 *
 * @returns Fresh idempotency key.
 */
function commandId(): string {
  return crypto.randomUUID();
}

/**
 * Send an API request with optional bearer credentials and a deadline, and decode failed replies
 * into public errors.
 *
 * @param path - Path relative to the configured API base.
 * @param token - Optional session bearer capability.
 * @param init - Fetch options, including an optional cancellation signal.
 * @returns Successful Fetch response.
 * @throws ApiError when the HTTP response reports a failure.
 */
async function request(
  path: string,
  token?: string,
  init: RequestInit = {},
): Promise<Response> {
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const abort = new AbortController();
  /** Abort the request when the ten-second response deadline elapses. */
  const timer = window.setTimeout(() => abort.abort(), 10_000);

  try {
    const { signal, ...options } = init;
    const response = await fetch(`${API_BASE}${path}`, {
      cache: "no-store",
      ...options,
      headers,
      signal: signal ? AbortSignal.any([signal, abort.signal]) : abort.signal,
    });

    if (!response.ok && response.status !== 204) {
      let code = `HTTP_${response.status}`;
      let message = "The request could not be completed.";
      let requestId: string | null = null;
      try {
        const body: unknown = await response.json();
        if (typeof body === "object" && body !== null && "error" in body) {
          const error = body.error;
          if (typeof error === "object" && error !== null && "code" in error) {
            if (typeof error.code === "string") code = error.code;
            if ("message" in error && typeof error.message === "string") {
              message = error.message;
            }
          }
          if ("request_id" in body && typeof body.request_id === "string") {
            requestId = body.request_id;
          }
        }
      } catch {
        // A non-JSON error still has a useful HTTP status for the caller.
      }
      throw new ApiError(response.status, code, message, requestId);
    }

    return response;
  } finally {
    window.clearTimeout(timer);
  }
}

/**
 * Request JSON and verify it with the supplied schema parser.
 *
 * @param path - Path relative to the configured API base.
 * @param schema - Parser for the expected JSON response type.
 * @param token - Optional session bearer capability.
 * @param init - Optional fetch options.
 * @returns Promise for the parsed and validated response data.
 * @throws ApiError when the server returns an empty response where JSON is required.
 */
async function json<T>(
  path: string,
  /**
   * Validate an untrusted JSON value against the requested response type.
   *
   * @param value - Decoded data to validate.
   * @returns Parsed value of the schema's response type.
   */
  schema: { parse(value: unknown): T },
  token?: string,
  init?: RequestInit,
): Promise<T> {
  const response = await request(path, token, init);
  if (response.status === 204) {
    throw new ApiError(204, "UNEXPECTED_EMPTY_RESPONSE");
  }
  return schema.parse(await response.json());
}

/**
 * Submit an authenticated JSON mutation with a fresh idempotency key and parse the resulting
 * session.
 *
 * @param path - Mutation endpoint relative to the API base.
 * @param token - Session bearer capability.
 * @param body - Request data to serialize to JSON.
 * @param method - POST or PATCH method for the operation.
 * @returns Promise for the validated session snapshot after mutation.
 */
async function mutate(
  path: string,
  token: string,
  body: unknown,
  method: "POST" | "PATCH" = "POST",
): Promise<Session> {
  const response = await json(
    path,
    {
      /**
       * Validate the session-bearing envelope for a mutation response.
       *
       * @param value - Untrusted decoded mutation response.
       * @returns Validated session snapshot.
       */
      parse(value: unknown) {
        if (
          typeof value !== "object" ||
          value === null ||
          !("session" in value)
        ) {
          throw new Error("INVALID_SESSION_RESPONSE");
        }
        return SessionSchema.parse(value.session);
      },
    },
    token,
    {
      method,
      headers: {
        "Content-Type": "application/json",
        "Idempotency-Key": commandId(),
      },
      body: JSON.stringify(body),
    },
  );
  return response;
}

export const api = {
  /**
   * Load model availability and browser capture limits.
   *
   * @param signal - Optional abort signal for the request.
   * @returns Promise for the validated model catalogue.
   */
  getModels(signal?: AbortSignal): Promise<ModelCatalogue> {
    return json("/models", ModelCatalogueSchema, undefined, { signal });
  },

  /**
   * Load the supported recognition labels for the requested mode.
   *
   * @param mode - Requested recognition mode.
   * @param signal - Optional abort signal.
   * @returns Promise for the validated mode and model-version label catalogue.
   */
  getVocabulary(mode: Mode, signal?: AbortSignal): Promise<Vocabulary> {
    return json(`/vocabulary?mode=${encodeURIComponent(mode)}`, VocabularySchema, undefined, { signal });
  },

  /**
   * Load and validate the educational sign catalogue with normal browser caching.
   *
   * @param signal - Optional abort signal.
   * @returns Promise for the validated catalogue of teaching entries.
   */
  getSignLibrary(signal?: AbortSignal): Promise<SignLibraryCatalogue> {
    return json("/sign-library", SignLibrarySchema, undefined, {
      signal,
      cache: "default",
    });
  },

  /**
   * Create a new session for the selected mode with recovery disabled.
   *
   * @param mode - Recognition mode chosen by the user.
   * @returns Promise for the initial session snapshot and separate bearer capability.
   */
  createSession(mode: Mode): Promise<{ session: Session; token: string }> {
    return json(
      "/sessions",
      {
        /**
         * Check the creation envelope and extract its validated session and token.
         *
         * @param value - Decoded session creation response.
         * @returns Object containing a validated session and its bearer token.
         */
        parse(value: unknown) {
          if (typeof value !== "object" || value === null) {
            throw new Error("INVALID_CREATE_SESSION_RESPONSE");
          }
          const result = value as Record<string, unknown>;
          if (typeof result.session_token !== "string") {
            throw new Error("INVALID_SESSION_TOKEN");
          }
          return {
            session: SessionSchema.parse(result.session),
            token: result.session_token,
          };
        },
      },
      undefined,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ mode, recovery_enabled: false }),
      },
    );
  },

  /**
   * Fetch the latest authorized snapshot of a session.
   *
   * @param sessionId - ID of the session to read.
   * @param token - Session bearer capability.
   * @returns Promise for the validated current session.
   */
  readSession(sessionId: string, token: string): Promise<Session> {
    return json(
      `/sessions/${encodeURIComponent(sessionId)}`,
      {
        /**
         * Parse a snapshot returned by the session read route.
         *
         * @param value - Decoded JSON from the server.
         * @returns Validated session extracted from the envelope.
         */
        parse(value: unknown) {
          if (typeof value !== "object" || value === null || !("session" in value)) {
            throw new Error("INVALID_SESSION_RESPONSE");
          }
          return SessionSchema.parse(value.session);
        },
      },
      token,
    );
  },

  /**
   * Start or pause capture using the supplied session's state and transcript versions.
   *
   * @param session - Latest session snapshot used to build revision guards.
   * @param token - Session bearer capability.
   * @param action - Capture action to send.
   * @returns Promise for the authoritative updated session snapshot.
   */
  capture(session: Session, token: string, action: "start" | "pause") {
    return mutate(`/sessions/${session.session_id}/capture`, token, {
      expected_revision: session.transcript.revision,
      expected_state_version: session.state_version,
      action,
    });
  },

  /**
   * Switch the recognition mode using both versions from the current session.
   *
   * @param session - Latest session snapshot.
   * @param token - Session bearer capability.
   * @param mode - Target recognition mode.
   * @returns Promise for the updated session including the selected model and stream.
   */
  switchMode(session: Session, token: string, mode: Mode) {
    return mutate(`/sessions/${session.session_id}/mode`, token, {
      mode,
      expected_revision: session.transcript.revision,
      expected_state_version: session.state_version,
    });
  },

  /**
   * Request manual confirmation of the referenced candidate against the current transcript
   * revision.
   *
   * @param session - Session snapshot containing the expected revision.
   * @param token - Session bearer capability.
   * @param candidateId - ID of the candidate selected for confirmation.
   * @param streamId - ID of the active capture stream that owns the candidate.
   * @returns Promise for the updated session containing the committed transcript.
   */
  confirm(session: Session, token: string, candidateId: string, streamId: string) {
    return mutate(`/sessions/${session.session_id}/confirm`, token, {
      expected_revision: session.transcript.revision,
      candidate_id: candidateId,
      stream_id: streamId,
    });
  },

  /**
   * Request an explicit alphabet space at the current transcript revision.
   *
   * @param session - Latest session snapshot.
   * @param token - Session bearer capability.
   * @returns Promise for the updated session containing the amended transcript.
   */
  addSpace(session: Session, token: string) {
    return mutate(`/sessions/${session.session_id}/space`, token, {
      expected_revision: session.transcript.revision,
    });
  },

  /**
   * Replace the confirmed transcript with one editable item or an empty list.
   *
   * @param session - Session snapshot containing the expected revision.
   * @param token - Session bearer capability.
   * @param text - Replacement text, or an empty string to remove all items.
   * @returns Promise for the session containing the server-validated replacement.
   */
  replaceTranscript(session: Session, token: string, text: string) {
    return mutate(
      `/sessions/${session.session_id}/transcript`,
      token,
      {
        expected_revision: session.transcript.revision,
        items: text ? [{ text }] : [],
      },
      "PATCH",
    );
  },

  /**
   * Clear the transcript at the current revision through the server's clear command.
   *
   * @param session - Latest session snapshot.
   * @param token - Session bearer capability.
   * @returns Promise for the cleared session snapshot.
   */
  clearTranscript(session: Session, token: string) {
    return mutate(`/sessions/${session.session_id}/transcript/clear`, token, {
      expected_revision: session.transcript.revision,
    });
  },

  /**
   * End capture and begin review at the current transcript revision.
   *
   * @param session - Latest session snapshot.
   * @param token - Session bearer capability.
   * @returns Promise for the ended session snapshot.
   */
  endSession(session: Session, token: string) {
    return mutate(`/sessions/${session.session_id}/end`, token, {
      expected_revision: session.transcript.revision,
    });
  },

  /**
   * Delete the session using its authorized resource path.
   *
   * @param sessionId - Session ID to delete.
   * @param token - Session bearer capability.
   * @returns Promise that resolves after successful deletion.
   */
  async deleteSession(sessionId: string, token: string): Promise<void> {
    await request(`/sessions/${encodeURIComponent(sessionId)}`, token, {
      method: "DELETE",
    });
  },

  /**
   * Fetch the confirmed TXT export for the exact displayed transcript revision.
   *
   * @param session - Latest session snapshot containing the requested revision.
   * @param token - Session bearer capability.
   * @returns Promise resolving to a Blob, or null if the transcript is empty.
   */
  async exportTranscript(
    session: Session,
    token: string,
  ): Promise<Blob | null> {
    const response = await request(
      `/sessions/${session.session_id}/export?format=txt&revision=${session.transcript.revision}`,
      token,
    );
    if (response.status === 204) return null;
    return response.blob();
  },
};

/**
 * Resolve a packaged Sign Library media URL against the configured API base.
 *
 * @param url - URL from a validated educational catalogue entry.
 * @returns API-adjusted URL for packaged photos, or the original external URL.
 */
export function signLibraryMediaUrl(url: string): string {
  const prefix = "/api/v1/sign-library/media/";
  return url.startsWith(prefix)
    ? `${API_BASE}/sign-library/media/${url.slice(prefix.length)}`
    : url;
}

/**
 * Download nonempty transcript text as UTF-8 with a byte order mark.
 *
 * @param text - Confirmed transcript text to save.
 */
export function downloadText(text: string): void {
  if (!text) return;
  downloadBlob(new Blob(["\uFEFF", text], {
    type: "text/plain;charset=utf-8",
  }));
}

/**
 * Ask the browser to download a transcript blob and schedule cleanup of its object URL.
 *
 * @param blob - File contents for signova-transcript.txt.
 */
export function downloadBlob(blob: Blob): void {
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = "signova-transcript.txt";
  document.body.append(anchor);
  anchor.click();
  anchor.remove();
  /** Revoke the temporary object URL after the download has been triggered. */
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}
