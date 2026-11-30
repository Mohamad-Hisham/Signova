import { ArrowUpLeft, MoveUpRight } from "lucide-react";
import type { SignEntry } from "../../../api/contracts";
import SignMediaViewer from "./SignMediaViewer";

type Props = {
  entry: SignEntry;
  onSelect: (entry: SignEntry, trigger: HTMLButtonElement) => void;
};

export default function SignEntryCard({ entry, onSelect }: Props) {
  return (
    <article className="sign-word-card">
      <button
        className="sign-word-card-open"
        type="button"
        onClick={event => onSelect(entry, event.currentTarget)}
        aria-label={`View details for ${entry.arabic}${entry.english ? `, ${entry.english}` : ""}`}
      >
        <SignMediaViewer entry={entry} />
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
            View details <MoveUpRight size={15} aria-hidden="true" />
          </span>
        </div>
      </button>
    </article>
  );
}
