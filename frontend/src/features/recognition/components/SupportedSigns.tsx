import { useEffect, useState } from "react";
import { api } from "../../../api/client";
import type { Mode, Vocabulary } from "../../../api/contracts";

/**
 * Fetch and render the public labels for a selected recognition mode.
 *
 * @param props - Mode whose supported labels should be displayed.
 * @returns React loading message, unavailable message, or Arabic vocabulary list.
 */
function VocabularyList({ mode }: { mode: Mode }) {
  const [vocabulary, setVocabulary] = useState<Vocabulary | null>();

  /**
   * Load the mode's vocabulary while the expanded list is mounted.
   *
   * @returns Cleanup callback that abandons the request when the list closes or mode changes.
   */
  useEffect(() => {
    const controller = new AbortController();
    void api.getVocabulary(mode, controller.signal).then(
      /**
       * Store the validated vocabulary while its fetch is still active.
       *
       * @param result - Response containing ordered labels and model version.
       */
      result => {
        if (!controller.signal.aborted) setVocabulary(result);
      },
      /** Display the vocabulary-unavailable state after an active request fails. */
      () => {
        if (!controller.signal.aborted) setVocabulary(null);
      },
    );
    /** Abort the vocabulary fetch when the list is replaced or removed. */
    return () => controller.abort();
  }, [mode]);

  if (vocabulary === undefined) return <p role="status">Loading supported signs…</p>;
  if (vocabulary === null) return <p role="status">Supported signs are unavailable. Close and reopen to retry.</p>;

  return (
    /**
     * Render the Arabic text of one supported sign in the expanded list.
     *
     * @param label - Label record containing public ID and Arabic text.
     * @returns React list item keyed by the public label ID.
     */
    <>
      <p>{vocabulary.labels.length} supported signs</p>
      <ul className="supported-signs" lang="ar" dir="rtl" aria-label="Supported signs">
        {vocabulary.labels.map(label => <li key={label.label_id}>{label.text}</li>)}
      </ul>
    </>
  );
}

/**
 * Show an expandable vocabulary disclosure that fetches labels when opened.
 *
 * @param props - Recognition mode for the disclosure and its versioned label list.
 * @returns React details element with a lazily mounted vocabulary list.
 */
export default function SupportedSigns({ mode }: { mode: Mode }) {
  const [expanded, setExpanded] = useState(false);

  return (
    /**
     * Mount or unmount vocabulary content when the browser toggles the disclosure.
     *
     * @param event - Toggle event identifying whether the details element is open.
     */
    <details className="help-scope" onToggle={event => setExpanded(event.currentTarget.open)}>
      <summary>Supported signs</summary>
      {expanded && <VocabularyList key={mode} mode={mode} />}
    </details>
  );
}
