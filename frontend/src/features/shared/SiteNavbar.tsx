import { ArrowRight, CircleHelp, Menu } from "lucide-react";
import type { MouseEvent } from "react";
import "./SiteNavbar.css";

type Props = {
  activePage: "home" | "library";
  /** Navigate to the homepage or scroll to its start when already there. */
  onHome: () => void;
  /** Open the Sign Library from site navigation. */
  onOpenLibrary: () => void;
  /** Scroll to the recognition mode choices on pages supporting the get-started action. */
  onGetStarted?: () => void;
};

/**
 * Render shared desktop and mobile navigation with page-aware links and an optional get-started
 * action.
 *
 * @param props - Active page and supplied home, library, and optional get-started callbacks.
 * @returns React site header and navigation menus.
 */
export default function SiteNavbar({
  activePage,
  onHome,
  onOpenLibrary,
  onGetStarted,
}: Props) {
  /**
   * Use client-side library navigation when the library anchor is clicked.
   *
   * @param event - Anchor click event whose default browser navigation is suppressed.
   */
  const navigateToLibrary = (event: MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault();
    onOpenLibrary();
  };
  /**
   * Build a section link relative to the active page.
   *
   * @param section - Section ID on the homepage.
   * @returns Same-page fragment on home or a homepage link with that fragment elsewhere.
   */
  const sectionHref = (section: string) =>
    activePage === "home" ? `#${section}` : `/#${section}`;

  return (
    <header className="site-header">
      <div className="container nav-inner">
        <a
          className="brand"
          href="/"
          aria-label="Signova home"
          /**
           * Handle the brand link through the supplied home callback.
           *
           * @param event - Anchor click event to intercept.
           */
          onClick={event => {
            event.preventDefault();
            onHome();
          }}
        >
          <span className="brand-mark" aria-hidden="true">
            <span />
            <span />
            <span />
          </span>
          <span>Signova</span>
        </a>

        <nav className="nav-links" aria-label="Primary navigation">
          <a href={sectionHref("modes")}>Modes</a>
          <a href={sectionHref("how-it-works")}>
            How it works
          </a>
          <a href={sectionHref("privacy")}>Privacy</a>
          <a
            href="/sign-library"
            aria-current={activePage === "library" ? "page" : undefined}
            onClick={navigateToLibrary}
          >
            Sign Library
          </a>
        </nav>

        <details className="nav-mobile-menu">
          <summary aria-label="Open navigation menu">
            <Menu size={20} aria-hidden="true" />
          </summary>
          <div className="nav-mobile-panel">
            <a href={sectionHref("modes")}>Modes</a>
            <a href={sectionHref("how-it-works")}>How it works</a>
            <a href={sectionHref("privacy")}>Privacy</a>
            <a
              href="/sign-library"
              aria-current={activePage === "library" ? "page" : undefined}
              onClick={navigateToLibrary}
            >
              Sign Library
            </a>
          </div>
        </details>

        {onGetStarted ? (
          <button className="nav-action" type="button" onClick={onGetStarted}>
            <CircleHelp size={17} aria-hidden="true" />
            Get started
          </button>
        ) : (
          <a
            className="nav-action library-nav-action"
            href="/#modes"
            /**
             * Use the home callback for the library's Explore Signova action.
             *
             * @param event - Anchor click event to intercept.
             */
            onClick={event => {
              event.preventDefault();
              onHome();
            }}
          >
            Explore Signova
            <ArrowRight size={16} aria-hidden="true" />
          </a>
        )}
      </div>
    </header>
  );
}
