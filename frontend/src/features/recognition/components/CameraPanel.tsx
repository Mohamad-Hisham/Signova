import {
  Camera,
  CameraOff,
  CircleStop,
  Play,
  Video,
} from "lucide-react";
import type { RefObject } from "react";
import type { CameraStatus } from "../../../camera/useCamera";
import type { Mode, ModelEntry, Session } from "../../../api/contracts";

type Props = {
  mode: Mode;
  model: ModelEntry | null;
  backendStatus: "checking" | "online" | "offline";
  videoRef: RefObject<HTMLVideoElement | null>;
  cameraStatus: CameraStatus;
  cameraError: string | null;
  session: Session | null;
  sessionClosed: boolean;
  reconnecting: boolean;
  pending: string | null;
  /** Request access to a local camera and start its preview. */
  onStartCamera: () => void;
  /** Stop the local camera and end any active capture. */
  onStopCamera: () => void;
  /** Start frame sampling for recognition using the ready camera and model. */
  onStartRecognition: () => void;
  /** Pause active recognition through the workspace controller. */
  onPause: () => void;
};

/**
 * Render the local video preview and enable capture controls according to camera, model, and
 * session readiness.
 *
 * @param props - Mode, model and backend availability, video ref and camera state, session and
 *   connection guards, pending operation, and camera and recognition handlers.
 * @returns React section with the preview, status, and allowed camera actions.
 */
export default function CameraPanel({
  mode,
  model,
  backendStatus,
  videoRef,
  cameraStatus,
  cameraError,
  session,
  sessionClosed,
  reconnecting,
  pending,
  onStartCamera,
  onStopCamera,
  onStartRecognition,
  onPause,
}: Props) {
  const capturing = !sessionClosed && !reconnecting && session?.status === "capturing";
  const cameraReady = cameraStatus === "ready";
  const modelReady =
    model?.ready === true &&
    model.input !== null &&
    backendStatus === "online";

  return (
    <section className="translator-card camera-panel" aria-labelledby="camera-heading">
      <div className="panel-heading">
        <div>
          <span className="panel-kicker">01 · Camera</span>
          <h2 id="camera-heading">Camera preview</h2>
        </div>
        <span className={`camera-state ${cameraReady ? "camera-state-on" : ""}`}>
          <span className="status-dot" />
          {cameraReady ? "Preview active" : cameraStatus === "requesting" ? "Requesting…" : "Preview off"}
        </span>
      </div>

      <div className={`camera-stage ${cameraReady ? "camera-stage-live" : ""}`}>
        <video
          ref={videoRef}
          className="camera-video"
          autoPlay
          muted
          playsInline
          aria-label="Live camera preview"
          hidden={!cameraReady}
        />
        {!cameraReady && (
          <div className="camera-placeholder">
            <div className="camera-placeholder-icon">
              {cameraStatus === "error" ? (
                <CameraOff size={28} aria-hidden="true" />
              ) : (
                <Camera size={28} aria-hidden="true" />
              )}
            </div>
            <h3>{cameraStatus === "error" ? "Camera needs attention" : "Your camera preview will appear here"}</h3>
            <p>
              {cameraError ??
                "Camera access starts only after you choose Start camera. No video is recorded."}
            </p>
          </div>
        )}
        {cameraReady && (
          <>
            <div className="framing-guide" aria-hidden="true">
              <i className="guide-corner guide-tl" />
              <i className="guide-corner guide-tr" />
              <i className="guide-corner guide-bl" />
              <i className="guide-corner guide-br" />
            </div>
            <span className="camera-live-badge"><span /> CAMERA PREVIEW</span>
          </>
        )}
        {capturing && <span className="capture-badge"><span /> RECOGNITION ON</span>}
      </div>

      <div className="camera-controls">
        <button
          className="button button-outline"
          type="button"
          disabled={sessionClosed || pending !== null || cameraStatus === "requesting"}
          onClick={cameraReady ? onStopCamera : onStartCamera}
        >
          {cameraReady ? <CameraOff size={17} /> : <Video size={17} />}
          {cameraReady ? "Stop camera" : cameraStatus === "requesting" ? "Requesting camera…" : "Start camera"}
        </button>
        <button
          className={`button ${capturing ? "button-stop" : "button-primary"}`}
          type="button"
          disabled={
            pending !== null ||
            !cameraReady ||
            (!capturing && !modelReady) ||
            sessionClosed ||
            reconnecting ||
            session?.status === "disconnected"
          }
          onClick={capturing ? onPause : onStartRecognition}
          title={!modelReady && !capturing ? "This model is not currently available" : undefined}
        >
          {capturing ? <CircleStop size={17} /> : <Play size={17} />}
          {capturing ? "Pause recognition" : "Start recognition"}
        </button>
      </div>
      {!modelReady && (
        <div className="model-unavailable-note" role="status">
          <span className="unavailable-indicator" />
          <span>
            {mode === "word"
              ? "Word recognition is not available yet. You can check your camera preview, but no frames will be sent."
              : model
                ? "Alphabet recognition is currently unavailable. No frames will be sent."
                : "Waiting for model availability from the backend. No frames will be sent."}
          </span>
        </div>
      )}
    </section>
  );
}
