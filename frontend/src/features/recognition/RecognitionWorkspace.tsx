import { useEffect } from "react";
import { motion } from "motion/react";
import type { Mode } from "../../api/contracts";
import { useSessionController } from "../../app/sessionController";
import CameraPanel from "./components/CameraPanel";
import RecognitionPanel from "./components/RecognitionPanel";
import SupportedSigns from "./components/SupportedSigns";
import TranscriptPanel from "./components/TranscriptPanel";
import TranslatorHeader from "./components/TranslatorHeader";
import "./translator.css";

type Props = {
  mode: Mode;
  /** Return to the homepage once the translator has finished its leave flow. */
  onHome: () => void;
};

/**
 * Render the translator workspace and connect its panels to session, camera, candidate, and
 * transcript controls.
 *
 * @param props - Initial recognition mode and callback used to return home.
 * @returns React element containing model readiness, live controls, transcript, and signing help.
 */
export default function RecognitionWorkspace({ mode: initialMode, onHome }: Props) {
  const controller = useSessionController(initialMode);
  const { state, candidate } = controller;
  const { mode, session } = state;
  const alternateMode = mode === "alphabet" ? "word" : "alphabet";

  /**
   * Schedule expiry for the currently displayed candidate using its monotonic deadline.
   *
   * @returns Timer cleanup callback if a candidate is active, otherwise undefined.
   */
  useEffect(() => {
    if (!state.candidate || state.candidateDeadline === null) return;
    const candidateId = state.candidate.candidate_id;
    const remaining = Math.max(0, state.candidateDeadline - performance.now());
    const timer = window.setTimeout(
      /** Clear the candidate associated with this timer when its deadline is reached. */
      () => controller.expireCandidate(candidateId),
      remaining,
    );
    /** Cancel the pending expiry timer when the preview changes or the workspace unmounts. */
    return () => window.clearTimeout(timer);
  }, [
    controller.expireCandidate,
    state.candidate,
    state.candidateDeadline,
  ]);

  /**
   * Ask to end an open session before leaving and go home after a successful end.
   *
   * @returns Promise for completion of the leave attempt.
   */
  const handleHome = async () => {
    if (session && session.status !== "ended" && !state.terminal) {
      const shouldEnd = window.confirm(
        "End this temporary session before leaving? Its transcript will remain available for brief read-only review.",
      );
      if (!shouldEnd) return;
      const ended = await controller.endSession();
      if (!ended) return;
    }
    onHome();
  };

  const isAlphabet = mode === "alphabet";
  const modelReady = controller.model?.ready === true;

  return (
    <div className="translator-page">
      <div className="translator-page-glow" aria-hidden="true" />
      <div className="translator-container">
        <TranslatorHeader
          mode={mode}
          model={controller.model}
          backendStatus={state.backendStatus}
          connection={state.connection}
          cameraStatus={state.cameraStatus}
          switchModeDisabled={
            state.pending !== null ||
            state.editing ||
            state.terminal !== null ||
            state.connection === "reconnecting" ||
            state.backendStatus !== "online" ||
            !state.models[alternateMode]?.ready ||
            session?.status === "ended" ||
            session?.status === "disconnected"
          }
          /** Start the workspace's guarded return to the homepage. */
          onHome={() => void handleHome()}
          /** Refresh backend status and recognition model readiness from the translator header. */
          onRefresh={() => void controller.refreshModels()}
          /** Switch to the other recognition mode through the session controller. */
          onSwitchMode={() => void controller.switchMode(alternateMode)}
        />

        {state.catalogueLoading && (
          <div className="catalogue-loading" role="status">
            <span className="loading-spinner" />
            Checking backend and model availability…
          </div>
        )}

        {session?.status === "ended" && (
          <div className="terminal-banner terminal-ended" role="status">
            <strong>Session ended · read-only review</strong>
            <span>Copy or download the temporary transcript before you leave.</span>
          </div>
        )}
        {state.terminal === "expired" && (
          <div className="terminal-banner terminal-expired" role="status">
            <strong>Server session expired</strong>
            <span>The text below is only the copy still visible in this page.</span>
          </div>
        )}
        {state.terminal === "deleted" && (
          <div className="terminal-banner terminal-ended" role="status">
            <strong>Session deleted</strong>
            <span>The transcript has been removed from the server and this page.</span>
          </div>
        )}

        <motion.main
          className="translator-main"
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
        >
          <div className="translator-grid">
            <CameraPanel
              mode={mode}
              model={controller.model}
              backendStatus={state.backendStatus}
              videoRef={controller.camera.videoRef}
              cameraStatus={controller.camera.status}
              cameraError={controller.camera.error}
              session={session}
              sessionClosed={state.terminal !== null || session?.status === "ended"}
              reconnecting={state.connection === "reconnecting"}
              pending={state.pending}
              /** Request the local camera preview from the camera panel. */
              onStartCamera={() => void controller.startCamera()}
              /** Stop the camera and pause recognition through the controller. */
              onStopCamera={() => void controller.stopCamera()}
              /** Start recognition using the current local camera and active model. */
              onStartRecognition={() => void controller.startRecognition()}
              /** Pause recognition through the capture controls. */
              onPause={() => void controller.pauseCapture()}
            />
            <RecognitionPanel
              mode={mode}
              model={controller.model}
              candidate={candidate}
              capturing={!state.terminal && session?.status === "capturing"}
              pending={state.pending}
              /** Confirm the current stable candidate through the controller. */
              onConfirm={() => void controller.confirmCandidate()}
            />
          </div>

          {!modelReady && state.backendStatus === "online" && (
            /**
             * Recheck the model catalogue when the backend is online but the active model is
             * unavailable.
             */
            <div className="readiness-explanation">
              <span className="readiness-mark">!</span>
              <div>
                <strong>
                  {isAlphabet
                    ? "Alphabet model is not ready on this backend."
                    : "Word recognition is not available yet."}
                </strong>
                <p>
                  Readiness comes from the live model catalogue. The page will not send camera frames
                  or display simulated results while this mode is unavailable.
                </p>
              </div>
              <button type="button" className="text-action" onClick={() => void controller.refreshModels()}>
                Check again
              </button>
            </div>
          )}

          {state.backendStatus === "offline" && (
            /** Retry loading the model catalogue after the backend connection fails. */
            <div className="readiness-explanation readiness-offline" role="alert">
              <span className="readiness-mark">!</span>
              <div>
                <strong>Backend connection unavailable.</strong>
                <p>
                  A local camera preview can be opened, but no recognition session can be created.
                  Start the FastAPI service, then retry.
                </p>
              </div>
              <button type="button" className="text-action" onClick={() => void controller.refreshModels()}>
                Retry
              </button>
            </div>
          )}

          <TranscriptPanel
            mode={mode}
            session={session}
            hidden={state.hiddenTranscript}
            sessionUnavailable={state.terminal !== null}
            editing={state.editing}
            draft={state.draft}
            maxCharacters={controller.maxCorrectionCharacters}
            pending={state.pending}
            notice={state.notice}
            /** Copy the confirmed transcript displayed by the workspace. */
            onCopy={() => void controller.copyTranscript()}
            /** Request a TXT download of the confirmed transcript. */
            onDownload={() => void controller.downloadTranscript()}
            /** Open the transcript editor, pausing capture if the controller requires it. */
            onEdit={() => void controller.openEditor()}
            onDraftChange={controller.changeDraft}
            /** Submit the current transcript correction draft to the controller. */
            onSave={() => void controller.saveEditor()}
            onCancelEdit={controller.closeEditor}
            /** Ask the controller to insert an explicit alphabet space. */
            onAddSpace={() => void controller.addSpace()}
            /**
             * Clear confirmed items and active recognition after the transcript panel confirms
             * the request.
             */
            onClear={() => void controller.clearTranscript()}
            /** End the live session and enter read-only transcript review. */
            onEnd={() => void controller.endSession()}
            /**
             * Delete the temporary server session after the transcript panel confirms the
             * request.
             */
            onDelete={() => void controller.deleteSession()}
          />
        </motion.main>

        <section className="translator-help" id="translator-help">
          <div className="help-mark">?</div>
          <div>
            <h2>Signing tips</h2>
            <p>
              {isAlphabet
                ? "Hold each letter steady before confirming it. To repeat a letter, move your hand out of view briefly before signing it again."
                : "Keep your shoulders and hands in view. Sign one word, then lower your hands to see a preview."}
            </p>
          </div>
          {modelReady && <SupportedSigns mode={mode} />}
        </section>

        <footer className="translator-footer">
          <span>Signova · Temporary Arabic sign recognition</span>
          <span>Camera samples are not recorded.</span>
        </footer>
      </div>
    </div>
  );
}
