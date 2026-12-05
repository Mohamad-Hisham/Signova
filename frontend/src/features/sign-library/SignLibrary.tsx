import { useEffect, useState } from "react";
import { motion } from "motion/react";
import { ArrowDown } from "lucide-react";
import { api } from "../../api/client";
import type { SignEntry, SignKind } from "../../api/contracts";
import SiteNavbar from "../shared/SiteNavbar";
import CategoryFilters from "./components/CategoryFilters";
import EmptySearchState from "./components/EmptySearchState";
import SignSearchBar from "./components/SignSearchBar";
import SignEntryGrid from "./components/SignEntryGrid";
import {
  filterSigns,
  getSignCategories,
  sortWordsByAccuracy,
} from "./data/signLibraryData";
import "./sign-library.css";

type Props = {
  /** Navigate from the educational collection to the homepage. */
  onHome: () => void;
  /** Open or reselect the Sign Library via the navigation component. */
  onOpenLibrary: () => void;
};

const kindOptions = [
  { value: "all", label: "All signs" },
  { value: "letter", label: "Letters" },
  { value: "word", label: "Words" },
] as const;

type CatalogueState =
  | { status: "loading" | "error" }
  | { status: "ready"; entries: SignEntry[] };

/**
 * Render the educational catalogue with loading and retry states, type and category filters, and
 * Arabic and English search.
 *
 * @param props - Home and library navigation callbacks used by the shared header.
 * @returns React page with catalogue count, filters, and sign results.
 */
export default function SignLibrary({ onHome, onOpenLibrary }: Props) {
  const [catalogue, setCatalogue] = useState<CatalogueState>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  const [query, setQuery] = useState("");
  const [kind, setKind] = useState<SignKind | "all">("all");
  const [category, setCategory] = useState<string | null>(null);
  const signEntries = catalogue.status === "ready" ? catalogue.entries : [];
  /**
   * Keep entries of the currently selected sign type before generating categories and search
   * results.
   *
   * @param entry - Educational sign record to check.
   * @returns True when the entry belongs to the selected letter or word type.
   */
  const scoped = kind === "all" ? signEntries : signEntries.filter(entry => entry.kind === kind);
  const categories = getSignCategories(scoped);
  const results = filterSigns(scoped, query, category);

  /**
   * Load the validated catalogue on mount or after a user retry.
   *
   * @returns Cleanup callback that abandons the current request.
   */
  useEffect(() => {
    const controller = new AbortController();
    api.getSignLibrary(controller.signal).then(
      /**
       * Replace the placeholder with validated catalogue entries after the active request
       * succeeds.
       *
       * @param catalogue - Validated response containing the collection's entries.
       */
      ({ entries }) => {
        if (!controller.signal.aborted) setCatalogue({ status: "ready", entries });
      },
      /** Show the retryable catalogue error after an active request fails. */
      () => {
        if (!controller.signal.aborted) setCatalogue({ status: "error" });
      },
    );
    /** Cancel the current catalogue request when retrying or leaving the page. */
    return () => controller.abort();
  }, [attempt]);

  return (
    /**
     * Render one option for narrowing the collection by sign type.
     *
     * @param option - Option with filter value and display label.
     * @returns React button showing whether the type is selected.
     */
    <div className="sign-library-shell">
      <section className="sign-library-hero">
        <div className="sign-library-hero-orb sign-library-hero-orb-one" />
        <div className="sign-library-hero-orb sign-library-hero-orb-two" />
        <SiteNavbar
          activePage="library"
          onHome={onHome}
          onOpenLibrary={onOpenLibrary}
        />
        <div className="container sign-library-hero-content">
          <motion.div
            className="sign-library-intro"
            initial={{ opacity: 0, y: 22 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.62, ease: [0.22, 1, 0.36, 1] }}
          >
            <h1>Sign Library</h1>
            <p>
              Search Arabic letters and words. Select a sign for a closer look.
            </p>
            <a className="sign-library-scroll-link" href="#sign-results">
              Browse the library
              <ArrowDown size={16} aria-hidden="true" />
            </a>
          </motion.div>
        </div>
      </section>

      <main className="container sign-library-main">
        <motion.section
          className="sign-library-explorer"
          aria-labelledby="sign-library-search-heading"
          initial={{ opacity: 0, y: 18 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.5, delay: 0.12 }}
        >
          <div className="sign-library-search-heading">
            <div>
              <h2 id="sign-library-search-heading">Find a sign</h2>
            </div>
            {catalogue.status === "ready" && (
              <span className="sign-library-entry-count">{signEntries.length} signs</span>
            )}
          </div>

          <SignSearchBar query={query} onQueryChange={setQuery} />
          <div className="sign-category-filters" role="group" aria-label="Filter by sign type">
            {kindOptions.map(option => (
              <button
                key={option.value}
                type="button"
                className={`sign-category-chip${kind === option.value ? " is-active" : ""}`}
                aria-pressed={kind === option.value}
                /** Set the sign type and reset any category filter tied to the previous type. */
                onClick={() => {
                  setKind(option.value);
                  setCategory(null);
                }}
              >
                {option.label}
              </button>
            ))}
          </div>
          {categories.length > 1 && (
            <CategoryFilters categories={categories} selected={category} onSelect={setCategory} />
          )}
        </motion.section>

        <section className="sign-library-results" id="sign-results">
          <div className="sign-library-results-heading">
            <div>
              <h2>{query.trim() ? "Search results" : "Browse the collection"}</h2>
            </div>
            {catalogue.status === "ready" && (
              <p aria-live="polite">
                Showing {results.length} {results.length === 1 ? "entry" : "entries"}
              </p>
            )}
          </div>

          {catalogue.status === "loading" ? (
            <div className="sign-empty-state" role="status">Loading signs…</div>
          ) : catalogue.status === "error" ? (
            /** Show the loading state and trigger a fresh catalogue request after an error. */
            <div className="sign-empty-state">
              <p role="alert">The Sign Library couldn’t reach the catalogue.</p>
              <button className="sign-empty-clear" type="button" onClick={() => {
                setCatalogue({ status: "loading" });
                /**
                 * Increment the attempt counter so the catalogue loading effect reruns.
                 *
                 * @param current - Current fetch attempt counter.
                 * @returns Counter incremented by one.
                 */
                setAttempt(current => current + 1);
              }}>Try again</button>
            </div>
          ) : results.length ? (
            <SignEntryGrid entries={kind === "word" ? sortWordsByAccuracy(results) : results} />
          ) : (
            /** Reset query, sign type, and category to restore the full catalogue. */
            <EmptySearchState query={query} onClear={() => {
              setQuery("");
              setKind("all");
              setCategory(null);
            }} />
          )}
        </section>
      </main>

      <footer className="sign-library-footer">
        <div className="container">
          <span>Signova · Sign Library</span>
          <span>AASL alphabet and KArSL-100 dataset examples</span>
        </div>
      </footer>
    </div>
  );
}
