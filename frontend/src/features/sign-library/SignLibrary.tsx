import { useMemo, useRef, useState } from "react";
import { motion } from "motion/react";
import { ArrowDown, BookOpenCheck, Sparkles } from "lucide-react";
import SiteNavbar from "../shared/SiteNavbar";
import CategoryFilters from "./components/CategoryFilters";
import EmptySearchState from "./components/EmptySearchState";
import SignSearchBar from "./components/SignSearchBar";
import SignWordDetails from "./components/SignWordDetails";
import SignWordGrid from "./components/SignWordGrid";
import {
  filterSignWords,
  getSignCategories,
  getSignLibraryWords,
} from "./data/signLibraryData";
import type { SignWord } from "./types/signLibrary.types";
import "./sign-library.css";

type Props = {
  onHome: () => void;
  onOpenLibrary: () => void;
};

export default function SignLibrary({ onHome, onOpenLibrary }: Props) {
  const words = getSignLibraryWords();
  const categories = useMemo(() => getSignCategories(words), [words]);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("All Words");
  const [selectedWord, setSelectedWord] = useState<SignWord | null>(null);
  const activeCard = useRef<HTMLButtonElement | null>(null);
  const results = useMemo(
    () => filterSignWords(words, query, category),
    [words, query, category],
  );

  const openDetails = (word: SignWord, trigger: HTMLButtonElement) => {
    activeCard.current = trigger;
    setSelectedWord(word);
  };

  const closeDetails = () => {
    setSelectedWord(null);
    window.requestAnimationFrame(() => activeCard.current?.focus());
  };

  return (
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
            <span className="sign-library-eyebrow">
              <Sparkles size={15} aria-hidden="true" />
              A visual Arabic sign dictionary
            </span>
            <h1>Sign Library</h1>
            <p>
              Explore Arabic words and discover how to express them using sign
              language.
            </p>
            <a className="sign-library-scroll-link" href="#sign-results">
              Browse the library
              <ArrowDown size={16} aria-hidden="true" />
            </a>
          </motion.div>

          <motion.div
            className="sign-library-hero-stamp"
            initial={{ opacity: 0, scale: 0.9, rotate: 5 }}
            animate={{ opacity: 1, scale: 1, rotate: 0 }}
            transition={{ duration: 0.7, delay: 0.12, ease: [0.22, 1, 0.36, 1] }}
            aria-hidden="true"
          >
            <BookOpenCheck size={33} strokeWidth={1.4} />
            <span>Learn at<br />your pace</span>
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
              <span className="sign-library-section-kicker">Find a sign</span>
              <h2 id="sign-library-search-heading">
                What would you like to say?
              </h2>
            </div>
            <span className="sign-library-entry-count">
              {words.length} {words.length === 1 ? "sample entry" : "entries"}
            </span>
          </div>

          <SignSearchBar query={query} onQueryChange={setQuery} />
          <CategoryFilters
            categories={categories}
            selected={category}
            onSelect={setCategory}
          />
        </motion.section>

        <section className="sign-library-results" id="sign-results">
          <div className="sign-library-results-heading">
            <div>
              <span className="sign-library-section-kicker">Explore words</span>
              <h2>{query ? "Search results" : "Browse the collection"}</h2>
            </div>
            <p aria-live="polite">
              Showing {results.length} {results.length === 1 ? "entry" : "entries"}
            </p>
          </div>

          <div className="sign-library-sample-notice" role="note">
            <span className="sample-notice-icon">
              <Sparkles size={16} aria-hidden="true" />
            </span>
            <p>
              <strong>Illustrative sample content.</strong> The sign visual and
              word entry are for previewing this page, not an approved sign
              reference or a complete supported vocabulary.
            </p>
          </div>

          {results.length ? (
            <SignWordGrid words={results} onSelect={openDetails} />
          ) : (
            <EmptySearchState query={query} onClear={() => setQuery("")} />
          )}
        </section>
      </main>

      <footer className="sign-library-footer">
        <div className="container">
          <span>Signova · Sign Library</span>
          <span>Illustrative content is clearly marked and not an official sign guide.</span>
        </div>
      </footer>

      {selectedWord && (
        <SignWordDetails word={selectedWord} onClose={closeDetails} />
      )}
    </div>
  );
}
