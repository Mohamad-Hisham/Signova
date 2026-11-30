import { useState } from "react";
import type { SignEntry } from "../../../api/contracts";
import SignEntryCard from "./SignEntryCard";

export default function SignEntryGrid({ entries }: { entries: SignEntry[] }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);

  return (
    <div className="sign-word-grid">
      {entries.map(entry => (
        <SignEntryCard
          key={entry.id}
          entry={entry}
          selectedId={selectedId}
          onSelect={setSelectedId}
        />
      ))}
    </div>
  );
}
