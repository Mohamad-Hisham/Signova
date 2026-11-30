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
  onSelect: (id: string | null) => void;
};

export default function SignEntryCard({ entry, selectedId, onSelect }: Props) {
  const trigger = useRef<HTMLButtonElement>(null);
  const previewSlot = useRef<HTMLDivElement>(null);
  const enlargedSlot = useRef<HTMLDivElement>(null);
  const [videoHost] = useState(() => entry.media?.type === "video"
    ? document.createElement("div")
    : null);
  const visible = useInView(previewSlot);
  const expanded = selectedId === entry.id;
  const destination = expanded ? enlargedSlot : previewSlot;
  const action = videoHost ? "Enlarge video" : "View details";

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
