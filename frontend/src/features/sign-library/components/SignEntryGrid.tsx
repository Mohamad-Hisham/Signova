import type { SignEntry } from "../../../api/contracts";
import SignEntryCard from "./SignEntryCard";

type Props = {
  entries: SignEntry[];
  onSelect: (entry: SignEntry, trigger: HTMLButtonElement) => void;
};

export default function SignEntryGrid({ entries, onSelect }: Props) {
  return (
    <div className="sign-word-grid">
      {entries.map(entry => (
        <SignEntryCard key={entry.id} entry={entry} onSelect={onSelect} />
      ))}
    </div>
  );
}
