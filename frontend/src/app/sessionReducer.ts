import {
  mergeSnapshot,
  type Candidate,
  type Mode,
  type ModelEntry,
  type Session,
} from "../api/contracts";
import type { CameraStatus } from "../camera/useCamera";

export type ConnectionStatus =
  | "checking"
  | "offline"
  | "connecting"
  | "connected"
  | "reconnecting";

export type Notice = {
  tone: "info" | "success" | "warning" | "error";
  text: string;
};

export type TranslatorState = {
  mode: Mode;
  models: Partial<Record<Mode, ModelEntry>>;
  catalogueLoading: boolean;
  backendStatus: "checking" | "online" | "offline";
  connection: ConnectionStatus;
  cameraStatus: CameraStatus;
  session: Session | null;
  candidate: Candidate | null;
  candidateDeadline: number | null;
  pending: string | null;
  editing: boolean;
  draft: string;
  hiddenTranscript: boolean;
  terminal: "expired" | "deleted" | null;
  notice: Notice | null;
};

export type SessionAction =
  | { type: "CATALOGUE_LOADING" }
  | { type: "CATALOGUE_READY"; models: ModelEntry[] }
  | { type: "CATALOGUE_FAILED"; message: string }
  | { type: "CAMERA"; status: CameraStatus }
  | { type: "CONNECTION"; status: ConnectionStatus }
  | { type: "SELECT_MODE"; mode: Mode }
  | { type: "SNAPSHOT"; session: Session }
  | { type: "CANDIDATE"; candidate: Candidate | null; deadline?: number }
  | { type: "CANDIDATE_CLEARED"; candidateId: string }
  | { type: "PENDING"; value: string | null }
  | { type: "EDITOR_OPEN"; text: string }
  | { type: "EDITOR_DRAFT"; text: string }
  | { type: "EDITOR_CLOSE" }
  | { type: "HIDE_TRANSCRIPT" }
  | { type: "SHOW_TRANSCRIPT" }
  | { type: "TERMINAL"; value: "expired" | "deleted" }
  | { type: "NOTICE"; notice: Notice | null };

/**
 * Create the translator's initial reducer state before the catalogue or session is loaded.
 *
 * @param mode - Initial recognition mode chosen by the route.
 * @returns State with empty models, no camera or session, and pending readiness checks.
 */
export function initialTranslatorState(mode: Mode): TranslatorState {
  return {
    mode,
    models: {},
    catalogueLoading: true,
    backendStatus: "checking",
    connection: "checking",
    cameraStatus: "off",
    session: null,
    candidate: null,
    candidateDeadline: null,
    pending: null,
    editing: false,
    draft: "",
    hiddenTranscript: false,
    terminal: null,
    notice: null,
  };
}

/**
 * Apply catalogue, connection, camera, session, candidate, and editor changes to the translator
 * state.
 *
 * @param state - Current immutable translator state.
 * @param action - Discriminated action describing the state change.
 * @returns Updated state, or the same state when the action does not apply.
 */
export function sessionReducer(
  state: TranslatorState,
  action: SessionAction,
): TranslatorState {
  switch (action.type) {
    case "CATALOGUE_LOADING":
      return { ...state, catalogueLoading: true, backendStatus: "checking" };
    case "CATALOGUE_READY":
      return {
        ...state,
        catalogueLoading: false,
        backendStatus: "online",
        /**
         * Index each model catalogue entry by recognition mode.
         *
         * @param model - Available or unavailable model entry.
         * @returns Key-value pair of the mode and its full model entry.
         */
        models: Object.fromEntries(action.models.map(model => [model.mode, model])),
        notice: null,
      };
    case "CATALOGUE_FAILED":
      return {
        ...state,
        catalogueLoading: false,
        backendStatus: "offline",
        notice: { tone: "error", text: action.message },
      };
    case "CAMERA":
      return { ...state, cameraStatus: action.status };
    case "CONNECTION":
      return { ...state, connection: action.status };
    case "SELECT_MODE":
      return state.session ? state : { ...state, mode: action.mode };
    case "SNAPSHOT": {
      if (state.terminal) return state;
      if (state.session && state.session.session_id !== action.session.session_id) {
        return state;
      }
      const session = mergeSnapshot(state.session, action.session);
      const changedStream =
        state.session?.stream_id !== session.stream_id ||
        state.session?.state_version !== session.state_version;
      return {
        ...state,
        mode: session.mode,
        session,
        candidate:
          session.status === "capturing" && !changedStream
            ? state.candidate
            : null,
        candidateDeadline:
          session.status === "capturing" && !changedStream
            ? state.candidateDeadline
            : null,
        terminal: session.status === "ended" ? null : state.terminal,
      };
    }
    case "CANDIDATE": {
      const session = state.session;
      if (
        action.candidate &&
        (!session ||
          session.status !== "capturing" ||
          action.candidate.mode !== session.mode ||
          action.candidate.stream_id !== session.stream_id)
      ) {
        return state;
      }
      return {
        ...state,
        candidate: action.candidate,
        candidateDeadline: action.candidate
          ? action.deadline ?? null
          : null,
      };
    }
    case "CANDIDATE_CLEARED":
      return state.candidate?.candidate_id === action.candidateId
        ? { ...state, candidate: null, candidateDeadline: null }
        : state;
    case "PENDING":
      return { ...state, pending: action.value };
    case "EDITOR_OPEN":
      return { ...state, editing: true, draft: action.text };
    case "EDITOR_DRAFT":
      return { ...state, draft: action.text };
    case "EDITOR_CLOSE":
      return { ...state, editing: false, draft: "" };
    case "HIDE_TRANSCRIPT":
      return {
        ...state,
        hiddenTranscript: true,
        candidate: null,
        candidateDeadline: null,
        draft: "",
        editing: false,
      };
    case "SHOW_TRANSCRIPT":
      return { ...state, hiddenTranscript: false };
    case "TERMINAL":
      return {
        ...state,
        session: action.value === "deleted" ? null : state.session,
        terminal: action.value,
        connection: "offline",
        candidate: null,
        candidateDeadline: null,
        hiddenTranscript: action.value === "deleted" || state.hiddenTranscript,
      };
    case "NOTICE":
      return { ...state, notice: action.notice };
    default:
      return state;
  }
}
