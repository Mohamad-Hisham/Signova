import { Search, X } from "lucide-react";

type Props = {
  query: string;
  /**
   * Update the Sign Library search query.
   *
   * @param value - New text from the search input.
   */
  onQueryChange: (value: string) => void;
};

/**
 * Render a controlled multilingual search field with a clear button when text is present.
 *
 * @param props - Current query and callback accepting its next value.
 * @returns React search form that filters in place.
 */
export default function SignSearchBar({ query, onQueryChange }: Props) {
  return (
    <form
      className="sign-search"
      role="search"
      /**
       * Prevent native submission because results update as the query changes.
       *
       * @param event - Form submit event.
       */
      onSubmit={event => event.preventDefault()}
    >
      <label className="sr-only" htmlFor="sign-library-search">
        Search signs in Arabic or English
      </label>
      <Search className="sign-search-icon" size={21} aria-hidden="true" />
      <input
        id="sign-library-search"
        type="search"
        value={query}
        /**
         * Forward the search input's current text to the parent library.
         *
         * @param event - Input change event with the new value.
         */
        onChange={event => onQueryChange(event.target.value)}
        placeholder="Search a letter or word…"
        autoComplete="off"
        dir="auto"
      />
      {query && (
        <button
          className="sign-search-clear"
          type="button"
          /** Clear the controlled search field by sending an empty query. */
          onClick={() => onQueryChange("")}
          aria-label="Clear search"
        >
          <X size={17} aria-hidden="true" />
        </button>
      )}
    </form>
  );
}
