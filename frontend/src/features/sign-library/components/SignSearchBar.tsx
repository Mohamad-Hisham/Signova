import { Search, X } from "lucide-react";

type Props = {
  query: string;
  onQueryChange: (value: string) => void;
};

export default function SignSearchBar({ query, onQueryChange }: Props) {
  return (
    <form
      className="sign-search"
      role="search"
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
        onChange={event => onQueryChange(event.target.value)}
        placeholder="Search a letter or word…"
        autoComplete="off"
        dir="auto"
      />
      {query && (
        <button
          className="sign-search-clear"
          type="button"
          onClick={() => onQueryChange("")}
          aria-label="Clear search"
        >
          <X size={17} aria-hidden="true" />
        </button>
      )}
    </form>
  );
}
