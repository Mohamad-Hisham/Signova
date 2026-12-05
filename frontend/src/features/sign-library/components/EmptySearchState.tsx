import { SearchX } from "lucide-react";

type Props = {
  query: string;
  /** Reset the current search through the library's supplied clear action. */
  onClear: () => void;
};

/**
 * Show guidance when the current library search or filter matches no signs.
 *
 * @param props - Current search text and callback to clear the search.
 * @returns React empty-state section with query-specific guidance.
 */
export default function EmptySearchState({ query, onClear }: Props) {
  return (
    <section className="sign-empty-state">
      <span className="sign-empty-icon">
        <SearchX size={25} aria-hidden="true" />
      </span>
      <h2>No matching signs</h2>
      <p>
        {query
          ? `We couldn’t find “${query}” in this view. Try another spelling or filter.`
          : "Choose another filter to browse the collection."}
      </p>
      {query && (
        <button className="sign-empty-clear" type="button" onClick={onClear}>
          Clear search
        </button>
      )}
    </section>
  );
}
