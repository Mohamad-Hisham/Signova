import { useEffect, useRef, type RefObject } from "react";
import { motion } from "motion/react";
import { ArrowUpRight, BookOpen, X } from "lucide-react";
import type { SignEntry } from "../../../api/contracts";
import SignMediaViewer from "./SignMediaViewer";

type Props = {
  entry: SignEntry;
  videoSlot?: RefObject<HTMLDivElement | null>;
  /** Notify the parent card that its details dialog has closed. */
  onClose: () => void;
};

/**
 * Show a modal with sign media, localized labels, and attribution links.
 *
 * @param props - Sign entry, optional ref for hosting the shared video player, and close
 *   callback.
 * @returns React dialog containing its media and source details.
 */
export default function SignEntryDetails({ entry, videoSlot, onClose }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);

  /**
   * Show the dialog modally when its DOM node mounts.
   *
   * @returns Cleanup callback for closing the dialog if present, otherwise undefined.
   */
  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    dialog.showModal();
    /** Close the native dialog during unmount if it is still open. */
    return () => {
      if (dialog.open) dialog.close();
    };
  }, []);

  /** Close the dialog and notify its owning card. */
  const closeDetails = () => {
    dialogRef.current?.close();
    onClose();
  };

  return (
    <dialog
      ref={dialogRef}
      className={videoSlot ? "sign-details-dialog sign-video-dialog" : "sign-details-dialog"}
      aria-labelledby="sign-details-title"
      /**
       * Dismiss details when the user clicks the dialog backdrop.
       *
       * @param event - React mouse event used to distinguish the dialog from its contents.
       */
      onClick={event => {
        if (event.target === event.currentTarget) closeDetails();
      }}
      /**
       * Route a native dialog cancel event through the component's close flow.
       *
       * @param event - Cancelable dialog event, usually from pressing Escape.
       */
      onCancel={event => {
        event.preventDefault();
        closeDetails();
      }}
    >
      <motion.div
        className="sign-details-content"
        initial={{ opacity: 0, y: 14, scale: 0.985 }}
        animate={{ opacity: 1, y: 0, scale: 1 }}
        transition={{ duration: 0.24, ease: [0.22, 1, 0.36, 1] }}
      >
        <div className="sign-details-topline">
          <span className="sign-details-eyebrow">
            <BookOpen size={15} aria-hidden="true" />
            {entry.kind === "letter" ? "Letter" : "Word"}
          </span>
          <button
            className="sign-details-close"
            type="button"
            onClick={closeDetails}
            aria-label="Close sign details"
            autoFocus
          >
            <X size={19} aria-hidden="true" />
          </button>
        </div>

        <div className="sign-details-layout">
          <div className="sign-details-media" ref={videoSlot}>
            {!videoSlot && <SignMediaViewer entry={entry} size="detail" />}
          </div>
          <div className="sign-details-info">
            <div className="sign-details-badges">
              <span className="sign-word-category">{entry.category}</span>
            </div>
            <h2 id="sign-details-title" lang="ar" dir="rtl">
              {entry.arabic}
            </h2>
            {entry.english && (
              <p className="sign-details-english" lang="en" dir="ltr">
                {entry.english}
              </p>
            )}
            {entry.source && (
              <div className="sign-details-source">
                <a href={entry.source.url} target="_blank" rel="noopener noreferrer">
                  {entry.source.name} <ArrowUpRight size={14} aria-hidden="true" />
                </a>
                {entry.source.credit && <p>{entry.source.credit}</p>}
                {entry.source.sample && <p>{entry.source.sample}</p>}
                {entry.source.sampleUrl && (
                  <a href={entry.source.sampleUrl} target="_blank" rel="noopener noreferrer">
                    Open source video <ArrowUpRight size={14} aria-hidden="true" />
                  </a>
                )}
                {entry.source.licenseUrl ? (
                  <a href={entry.source.licenseUrl} target="_blank" rel="noopener noreferrer">
                    {entry.source.license ?? "Source license"}
                  </a>
                ) : entry.source.license && <p>{entry.source.license}</p>}
              </div>
            )}
          </div>
        </div>
      </motion.div>
    </dialog>
  );
}
