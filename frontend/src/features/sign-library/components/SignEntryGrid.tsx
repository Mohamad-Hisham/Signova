import { useState } from "react";
import type { SignEntry } from "../../../api/contracts";
import SignEntryCard from "./SignEntryCard";

/**
 * Render the supplied sign cards with one shared active selection.
 *
 * @param props - Array of filtered sign entries to display.
 * @returns React collection of cards with coordinated details and playback.
 */
export default function SignEntryGrid({ entries }: { entries: SignEntry[] }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);

  return (
    /**
     * Render one entry card connected to the grid's selection state.
     *
     * @param entry - Sign record containing its labels and media.
     * @returns React SignEntryCard keyed by the public sign ID.
     */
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
