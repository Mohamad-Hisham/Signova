import { useEffect, useRef } from "react";
import { motion } from "motion/react";
import { BadgeCheck, BookOpen, X } from "lucide-react";
import type { SignWord } from "../types/signLibrary.types";
import SignMediaViewer from "./SignMediaViewer";

type Props = {
  word: SignWord;
  onClose: () => void;
};

export default function SignWordDetails({ word, onClose }: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    dialog.showModal();
    const handleCancel = (event: Event) => {
      event.preventDefault();
      dialog.close();
      onCloseRef.current();
    };
    dialog.addEventListener("cancel", handleCancel);
    return () => {
      dialog.removeEventListener("cancel", handleCancel);
      if (dialog.open) dialog.close();
    };
  }, []);

  const closeDetails = () => {
    dialogRef.current?.close();
    onCloseRef.current();
  };

  return (
    <dialog
      ref={dialogRef}
      className="sign-details-dialog"
      aria-labelledby="sign-details-title"
      onClick={event => {
        if (event.target === event.currentTarget) closeDetails();
      }}
      onKeyDown={event => {
        if (event.key === "Escape") {
          event.preventDefault();
          closeDetails();
        }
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
            Sign Library entry
          </span>
          <button
            className="sign-details-close"
            type="button"
            onClick={closeDetails}
            aria-label="Close word details"
            autoFocus
          >
            <X size={19} aria-hidden="true" />
          </button>
        </div>

        <div className="sign-details-layout">
          <div className="sign-details-media">
            <SignMediaViewer word={word} size="detail" />
          </div>
          <div className="sign-details-info">
            <div className="sign-details-badges">
              <span className="sign-word-category">{word.category}</span>
              {word.isApproved ? (
                <span className="sign-approved-tag">
                  <BadgeCheck size={14} aria-hidden="true" />
                  Approved
                </span>
              ) : (
                <span className="sign-sample-tag">Illustrative sample</span>
              )}
            </div>
            <h2 id="sign-details-title" lang="ar" dir="rtl">
              {word.arabicWord}
            </h2>
            {word.englishWord && (
              <p className="sign-details-english" lang="en" dir="ltr">
                {word.englishWord}
              </p>
            )}
            {word.description && (
              <p className="sign-details-description">{word.description}</p>
            )}

            {word.gestureInstructions?.length ? (
              <section className="sign-learning-notes">
                <h3>Gesture notes</h3>
                <ul>
                  {word.gestureInstructions.map(instruction => (
                    <li key={instruction}>{instruction}</li>
                  ))}
                </ul>
              </section>
            ) : (
              <div className="sign-learning-unavailable">
                <span className="learning-unavailable-mark">i</span>
                <p>
                  Gesture positioning and movement notes are not available for
                  this illustrative sample.
                </p>
              </div>
            )}
          </div>
        </div>
        {!word.isApproved && (
          <p className="sign-details-disclaimer">
            Sample content is for demonstrating this interface only. It is not
            an approved Arabic sign-language reference or a model support claim.
          </p>
        )}
      </motion.div>
    </dialog>
  );
}
