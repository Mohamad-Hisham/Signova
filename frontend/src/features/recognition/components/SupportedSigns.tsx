import { useEffect, useState } from "react";
import { api } from "../../../api/client";
import type { Mode, Vocabulary } from "../../../api/contracts";

function VocabularyList({ mode }: { mode: Mode }) {
  const [vocabulary, setVocabulary] = useState<Vocabulary | null>();

  useEffect(() => {
    const controller = new AbortController();
    void api.getVocabulary(mode, controller.signal).then(
      result => {
        if (!controller.signal.aborted) setVocabulary(result);
      },
      () => {
        if (!controller.signal.aborted) setVocabulary(null);
      },
    );
    return () => controller.abort();
  }, [mode]);

  if (vocabulary === undefined) return <p role="status">Loading supported signs…</p>;
  if (vocabulary === null) return <p role="status">Supported signs are unavailable. Close and reopen to retry.</p>;

  return (
    <>
      <p>{vocabulary.labels.length} supported signs</p>
      <ul className="supported-signs" lang="ar" dir="rtl" aria-label="Supported signs">
        {vocabulary.labels.map(label => <li key={label.label_id}>{label.text}</li>)}
      </ul>
    </>
  );
}

export default function SupportedSigns({ mode }: { mode: Mode }) {
  const [expanded, setExpanded] = useState(false);

  return (
    <details className="help-scope" onToggle={event => setExpanded(event.currentTarget.open)}>
      <summary>Supported signs</summary>
      {expanded && <VocabularyList key={mode} mode={mode} />}
    </details>
  );
}
