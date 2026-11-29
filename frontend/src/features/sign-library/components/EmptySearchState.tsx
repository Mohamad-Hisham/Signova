import { SearchX } from "lucide-react";

type Props = {
  query: string;
  onClear: () => void;
};

export default function EmptySearchState({ query, onClear }: Props) {
  return (
    <section className="sign-empty-state" aria-live="polite">
      <span className="sign-empty-icon">
        <SearchX size={25} aria-hidden="true" />
      </span>
      <h2>{query ? "No matching sample words" : "No words in this category yet"}</h2>
      <p>
        {query
          ? `We couldn't find “${query}” in the sample library. This doesn't confirm whether the word is supported by a Signova recognition model.`
          : "Try another category or return to all words."}
      </p>
      {query && (
        <button className="sign-empty-clear" type="button" onClick={onClear}>
          Clear search
        </button>
      )}
    </section>
  );
}
