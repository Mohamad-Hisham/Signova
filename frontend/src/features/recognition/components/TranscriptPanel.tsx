import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import {
  Check,
  Clipboard,
  Download,
  Eraser,
  Plus,
  Save,
  SquarePen,
  Trash2,
  X,
} from "lucide-react";
import type { Mode, Session } from "../../../api/contracts";
import { api } from "../../../api/client";
import type { Notice } from "../../../app/sessionReducer";

type Props = {
  mode: Mode;
  session: Session | null;
  hidden: boolean;
  sessionUnavailable: boolean;
  editing: boolean;
  draft: string;
  maxCharacters: number;
  pending: string | null;
  notice: Notice | null;
  /** Copy the confirmed transcript visibly displayed in the panel. */
  onCopy: () => void;
  /** Request a text file for the confirmed transcript. */
  onDownload: () => void;
  /** Open the text correction editor for the current confirmed revision. */
  onEdit: () => void;
  /**
   * Update the local correction draft.
   *
   * @param text - New text from the editor.
   */
  onDraftChange: (text: string) => void;
  /** Save the current correction. */
  onSave: () => void;
  /** Close the correction editor and discard the local draft. */
  onCancelEdit: () => void;
  /** Request an explicit space in alphabet mode. */
  onAddSpace: () => void;
  /** Clear the transcript after the user confirms the action. */
  onClear: () => void;
  /** End the session after the user confirms the action. */
  onEnd: () => void;
  /** Delete the server session after the user confirms the action. */
  onDelete: () => void;
};

type DialogKind = "clear" | "end" | "delete" | null;

/**
 * Count whitespace-delimited words after trimming the input.
 *
 * @param text - Rendered transcript text.
 * @returns Number of nonempty words, or zero for whitespace-only text.
 */
function wordCount(text: string): number {
  const trimmed = text.trim();
  return trimmed ? trimmed.split(/\s+/u).length : 0;
}

/**
 * Count non-whitespace Unicode code points in alphabet text.
 *
 * @param text - Rendered transcript text.
 * @returns Number of code points other than whitespace.
 */
function characterCount(text: string): number {
  /**
   * Select one non-whitespace character for the alphabet counter.
   *
   * @param character - Unicode code point from the rendered text.
   * @returns True when the character is not whitespace.
   */
  return Array.from(text).filter(character => !/\s/u.test(character)).length;
}

/**
 * Render confirmed Arabic and English text, transcript counts, correction controls, and session
 * action dialogs.
 *
 * @param props - Recognition mode, session snapshot and visibility, editor draft and character
 *   limit, pending state and notice, and transcript action callbacks.
 * @returns React transcript section with actions gated by the current session state.
 */
export default function TranscriptPanel({
  mode,
  session,
  hidden,
  sessionUnavailable,
  editing,
  draft,
  maxCharacters,
  pending,
  notice,
  onCopy,
  onDownload,
  onEdit,
  onDraftChange,
  onSave,
  onCancelEdit,
  onAddSpace,
  onClear,
  onEnd,
  onDelete,
}: Props) {
  const [dialog, setDialog] = useState<DialogKind>(null);
  const [englishByLabel, setEnglishByLabel] = useState<Record<string, string>>({});
  const cancelRef = useRef<HTMLButtonElement>(null);
  const priorFocus = useRef<HTMLElement | null>(null);
  const text = hidden ? "" : session?.transcript.text ?? "";
  const items = hidden ? [] : session?.transcript.items ?? [];
  const terminal = sessionUnavailable || session?.status === "ended" || session?.status === "disconnected";
  const isAlphabet = mode === "alphabet";
  /**
   * Detect an item from the other recognition mode for mixed-transcript counting.
   *
   * @param item - Confirmed transcript item.
   * @returns True for a word in alphabet mode or a letter in word mode.
   */
  const hasOtherMode = items.some(item => item.kind === (isAlphabet ? "word" : "letter"));
  const count = hasOtherMode ? items.length : isAlphabet ? characterCount(text) : wordCount(text);
  const draftLength = Array.from(draft).length;

  /**
   * Load educational English glosses as a fallback for items without translated text.
   *
   * @returns Cleanup callback that abandons the catalogue request on unmount.
   */
  useEffect(() => {
    const controller = new AbortController();
    void api.getSignLibrary(controller.signal).then(
      /**
       * Index English catalogue text by the public sign ID while the request is current.
       *
       * @param catalogue - Validated educational catalogue response.
       */
      catalogue => {
        if (controller.signal.aborted) return;
        setEnglishByLabel(Object.fromEntries(
          /**
           * Convert a Sign Library entry to an English lookup pair.
           *
           * @param entry - Catalogue entry with its public ID and English gloss.
           * @returns Pair containing the sign ID and English text.
           */
          catalogue.entries.map(entry => [entry.id, entry.english]),
        ));
      },
      /**
       * Keep the current fallback mapping when the educational catalogue cannot be loaded.
       *
       * @returns Undefined.
       */
      () => undefined,
    );
    /** Cancel the English catalogue fetch when the transcript panel unmounts. */
    return () => controller.abort();
  }, []);

  /**
   * Resolve an item's English display text using its confirmed gloss or a catalogue lookup.
   *
   * @param item - Confirmed transcript item, possibly missing English text.
   * @returns Item copy with the display gloss filled in when available.
   */
  const resolvedItems = items.map(item => ({
    ...item,
    english: item.english ?? (
      item.label_id ? englishByLabel[item.label_id] : undefined
    ),
  }));
  const englishText = resolvedItems
    /**
     * Keep only items with English text for the combined gloss display.
     *
     * @param item - Resolved bilingual transcript item.
     * @returns Truthy English text when the item contributes to the display.
     */
    .filter(item => item.english)
    /**
     * Extract the resolved English gloss for joining into a display string.
     *
     * @param item - Transcript item that passed the English-text filter.
     * @returns English gloss stored on the resolved item.
     */
    .map(item => item.english)
    .join(" ");

  /**
   * Focus the cancel control when opening a dialog or editor and restore the previous focus when
   * it closes.
   */
  useEffect(() => {
    if (dialog || editing) {
      priorFocus.current = document.activeElement as HTMLElement | null;
      cancelRef.current?.focus();
    } else {
      priorFocus.current?.focus();
    }
  }, [dialog, editing]);

  /** Dismiss the current confirmation dialog. */
  const closeDialog = () => setDialog(null);
  /** Run the action for the active clear, end, or delete dialog and then close it. */
  const confirmDialog = () => {
    if (dialog === "clear") onClear();
    if (dialog === "end") onEnd();
    if (dialog === "delete") onDelete();
    setDialog(null);
  };
  /**
   * Dismiss the confirmation or editing state when Escape is pressed.
   *
   * @param event - Keyboard event from the panel's interactive area.
   */
  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    if (event.key === "Escape") {
      closeDialog();
      onCancelEdit();
    }
  };

  return (
    /** Open the confirmation dialog for clearing the transcript. */
    <section className="translator-card transcript-panel" aria-labelledby="transcript-heading">
      <div className="panel-heading transcript-heading">
        <div>
          <span className="panel-kicker">03 · Transcript</span>
          <h2 id="transcript-heading">Confirmed {hasOtherMode ? "transcript" : isAlphabet ? "letters" : "words"}</h2>
        </div>
        <span className="transcript-count-badge">
          {count} {hasOtherMode ? (count === 1 ? "item" : "items") : isAlphabet ? "letters" : count === 1 ? "word" : "words"}
        </span>
      </div>

      <div className={`transcript-content ${text ? "transcript-content-filled" : ""}`}>
        {hidden ? (
          <div className="transcript-empty transcript-hidden" role="status">
            <Eraser size={21} aria-hidden="true" />
            <p>{sessionUnavailable && !session
              ? "The transcript was deleted."
              : "Transcript hidden while server removal is being confirmed."}</p>
          </div>
        ) : text ? (
          /**
           * Render one confirmed transcript item with right-to-left Arabic and optional English.
           *
           * @param item - Resolved confirmed item with stable ID and display text.
           * @returns React span for the bilingual or Arabic-only item.
           */
          <>
            <p className="transcript-text" lang="ar" dir="rtl">{text}</p>
            {englishText && (
              <p className="transcript-english" lang="en">
                {englishText}
              </p>
            )}
            <div className="transcript-items" aria-label="Confirmed transcript items">
              {resolvedItems.map(item => (
                <span
                  className={item.english ? "transcript-item transcript-item-bilingual" : "transcript-item"}
                  key={item.item_id}
                >
                  <bdi lang="ar" dir="rtl">{item.text}</bdi>
                  {item.english && <small lang="en">{item.english}</small>}
                </span>
              ))}
            </div>
          </>
        ) : (
          <div className="transcript-empty">
            <div className="transcript-empty-icon"><Clipboard size={22} /></div>
            <p>Confirmed {isAlphabet ? "letters" : "words"} will appear here.</p>
            <span>Candidate previews are temporary and do not enter this transcript.</span>
          </div>
        )}
      </div>

      {notice && (
        <div className={`transcript-notice notice-${notice.tone}`} role="status">
          {notice.text}
        </div>
      )}

      {editing && !terminal && (
        <div className="dialog-backdrop" onKeyDown={handleKeyDown}>
          <div
            className="transcript-dialog editor-dialog"
            role="dialog"
            aria-modal="true"
            aria-labelledby="edit-transcript-title"
          >
            <div className="dialog-title-row">
              <div>
                <span className="panel-kicker">Edit transcript</span>
                <h3 id="edit-transcript-title">Make a correction</h3>
              </div>
              <button
                type="button"
                className="translator-icon-button"
                onClick={onCancelEdit}
                aria-label="Cancel editing"
                disabled={pending !== null}
              >
                <X size={18} />
              </button>
            </div>
            <p className="dialog-description">
              The saved text becomes a user correction. Recognition stays paused until you start it again.
            </p>
            <label className="sr-only" htmlFor="transcript-draft">Transcript text</label>
            <textarea
              id="transcript-draft"
              className="transcript-editor"
              lang="ar"
              dir="rtl"
              value={draft}
              /**
               * Forward changed text from the transcript editor to the parent draft state.
               *
               * @param event - Textarea change event containing the new draft.
               */
              onChange={event => onDraftChange(event.target.value)}
              autoFocus
            />
            <div className="editor-footer">
              <span>{draftLength} / {maxCharacters.toLocaleString()} characters</span>
              <div className="dialog-actions">
                <button className="button button-outline" type="button" onClick={onCancelEdit} disabled={pending !== null}>
                  Cancel
                </button>
                <button className="button button-primary" type="button" onClick={onSave} disabled={pending !== null || draftLength > maxCharacters}>
                  <Save size={16} />
                  {pending ?? "Save correction"}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {dialog && (
        <div className="dialog-backdrop" onKeyDown={handleKeyDown}>
          <div
            className="transcript-dialog confirm-dialog"
            role="alertdialog"
            aria-modal="true"
            aria-labelledby="confirm-title"
            aria-describedby="confirm-description"
          >
            <div className="confirm-dialog-icon">
              {dialog === "delete" ? <Trash2 size={22} /> : dialog === "clear" ? <Eraser size={22} /> : <Check size={22} />}
            </div>
            <h3 id="confirm-title">
              {dialog === "clear" ? "Clear this transcript?" : dialog === "end" ? "End this session?" : "Delete this session?"}
            </h3>
            <p id="confirm-description">
              {dialog === "clear"
                ? "Confirmed text will be removed from the server session. This cannot be undone."
                : dialog === "end"
                  ? "The session becomes read-only. You can still copy or download its temporary transcript."
                  : "The server session and its transcript will be deleted. Download a copy first if you need one."}
            </p>
            <div className="dialog-actions">
              <button
                ref={cancelRef}
                className="button button-outline"
                type="button"
                onClick={closeDialog}
              >
                Cancel
              </button>
              <button
                className={`button ${dialog === "delete" ? "button-danger" : "button-primary"}`}
                type="button"
                onClick={confirmDialog}
                disabled={pending !== null}
              >
                {dialog === "clear" ? "Clear transcript" : dialog === "end" ? "End session" : "Delete session"}
              </button>
            </div>
          </div>
        </div>
      )}

      <div className="transcript-actions">
        <div className="transcript-actions-primary">
          <button className="button button-outline" type="button" onClick={onEdit} disabled={!session || Boolean(terminal) || pending !== null}>
            <SquarePen size={16} />
            Edit
          </button>
          {isAlphabet && !terminal && session?.status === "paused" && (
            <button className="button button-outline" type="button" onClick={onAddSpace} disabled={pending !== null || !text || text.endsWith(" ")}>
              <Plus size={16} />
              Add space
            </button>
          )}
        </div>
        <div className="transcript-actions-secondary">
          <button className="button button-outline" type="button" onClick={onCopy} disabled={!text}>
            <Clipboard size={16} />
            Copy
          </button>
          <button className="button button-outline" type="button" onClick={onDownload} disabled={!text || pending !== null}>
            <Download size={16} />
            Download TXT
          </button>
          <button className="button button-danger-soft" type="button" onClick={() => setDialog("clear")} disabled={!session || terminal || pending !== null || (!text && !hidden)}>
            <Eraser size={16} />
            Clear
          </button>
        </div>
      </div>

      {session && !sessionUnavailable && (
        /** Open the confirmation dialog for deleting the session. */
        <div className="session-actions">
          <span>
            Temporary session · revision {session.transcript.revision}
          </span>
          <div>
            {session.status !== "ended" && (
              /** Open the confirmation dialog for ending the session. */
              <button className="text-action" type="button" onClick={() => setDialog("end")} disabled={pending !== null}>
                End session
              </button>
            )}
            <button className="text-action text-action-danger" type="button" onClick={() => setDialog("delete")} disabled={pending !== null}>
              Delete session
            </button>
          </div>
        </div>
      )}
    </section>
  );
}
