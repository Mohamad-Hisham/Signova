import { useLayoutEffect, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { useInView } from "motion/react";
import { ArrowUpLeft, MoveUpRight } from "lucide-react";
import type { SignEntry } from "../../../api/contracts";
import SignEntryDetails from "./SignEntryDetails";
import SignMediaViewer from "./SignMediaViewer";

type Props = {
  entry: SignEntry;
  selectedId: string | null;
  /**
   * Change which card is enlarged in the grid.
   *
   * @param id - ID of the card to open, or null to close the active card.
   */
  onSelect: (id: string | null) => void;
};

/**
 * Render a sign preview and reuse its video player across card and enlarged views.
 *
 * @param props - Sign entry, currently selected card ID, and selection callback.
 * @returns React card with optional details dialog and media portal.
 */
export default function SignEntryCard({ entry, selectedId, onSelect }: Props) {
  const trigger = useRef<HTMLButtonElement>(null);
  const previewSlot = useRef<HTMLDivElement>(null);
  const enlargedSlot = useRef<HTMLDivElement>(null);
  /**
   * Allocate a persistent portal container only for video entries.
   *
   * @returns DOM div for the video portal, or null for an image entry.
   */
  const [videoHost] = useState(() => entry.media?.type === "video"
    ? document.createElement("div")
    : null);
  const visible = useInView(previewSlot);
  const expanded = selectedId === entry.id;
  const destination = expanded ? enlargedSlot : previewSlot;
  const action = videoHost ? "Enlarge video" : "View details";

  /**
   * Move the existing video portal to the preview or detail slot while retaining its playback
   * state.
   */
  useLayoutEffect(() => {
    // Moving the portal container preserves the same video element and its playback position.
    if (videoHost) destination.current?.appendChild(videoHost);
  }, [destination, videoHost]);

  return (
    <>
      <article className="sign-word-card">
        <button
          ref={trigger}
          className="sign-word-card-open"
          type="button"
          /** Select this sign to open its enlarged video or details dialog. */
          onClick={() => onSelect(entry.id)}
          aria-haspopup="dialog"
          aria-label={`${action} for ${entry.arabic}${entry.english ? `, ${entry.english}` : ""}`}
        >
          {videoHost ? <div className="sign-video-slot" ref={previewSlot} /> : <SignMediaViewer entry={entry} />}
          <div className="sign-word-card-body">
            <div className="sign-word-card-heading">
              <div className="sign-word-card-title">
                <span className="sign-word-arabic" lang="ar" dir="rtl">
                  {entry.arabic}
                </span>
                {entry.english && (
                  <span className="sign-word-english" lang="en" dir="ltr">
                    {entry.english}
                  </span>
                )}
              </div>
              <span className="sign-word-open-icon" aria-hidden="true">
                <ArrowUpLeft size={17} />
              </span>
            </div>
            <div className="sign-word-card-footer">
              <span className="sign-word-category">{entry.category}</span>
            </div>
            <span className="sign-word-details-link">
              {action} <MoveUpRight size={15} aria-hidden="true" />
            </span>
          </div>
        </button>
      </article>

      {expanded && (
        <SignEntryDetails
          entry={entry}
          videoSlot={videoHost ? enlargedSlot : undefined}
          /** Close the selected details view and return keyboard focus to this card's trigger. */
          onClose={() => {
            onSelect(null);
            trigger.current?.focus();
          }}
        />
      )}
      {videoHost && createPortal(
        <SignMediaViewer
          entry={entry}
          size={expanded ? "detail" : "card"}
          playing={expanded || (selectedId === null && visible)}
        />,
        videoHost,
      )}
    </>
  );
}
