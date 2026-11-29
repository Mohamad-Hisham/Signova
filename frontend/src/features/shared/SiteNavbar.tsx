import { ArrowRight, CircleHelp, Menu } from "lucide-react";
import type { MouseEvent } from "react";
import "./SiteNavbar.css";

type Props = {
  activePage: "home" | "library";
  onHome: () => void;
  onOpenLibrary: () => void;
  onGetStarted?: () => void;
};

export default function SiteNavbar({
  activePage,
  onHome,
  onOpenLibrary,
  onGetStarted,
}: Props) {
  const navigateToLibrary = (event: MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault();
    onOpenLibrary();
  };
  const sectionHref = (section: string) =>
    activePage === "home" ? `#${section}` : `/#${section}`;

  return (
    <header className="site-header">
      <div className="container nav-inner">
        <a
          className="brand"
          href="/"
          aria-label="Signova home"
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
