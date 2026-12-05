import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { mountChatbot } from "../../../Chatbot/web/widget";
import { API_BASE } from "../api/endpoints";
import HomePage from "../features/home/HomePage";

const AlphabetTranslatorPage = lazy(
  /**
   * Load the alphabet translator module when React first renders its route.
   *
   * @returns Promise for the alphabet page module.
   */
  () => import("../features/recognition/pages/AlphabetTranslatorPage"),
);
const WordTranslatorPage = lazy(
  /**
   * Load the word translator module when React first renders its route.
   *
   * @returns Promise for the word page module.
   */
  () => import("../features/recognition/pages/WordTranslatorPage"),
);
const SignLibraryPage = lazy(
  /**
   * Load the Sign Library module when React first renders its route.
   *
   * @returns Promise for the library page module.
   */
  () => import("../features/sign-library/SignLibrary"),
);

/**
 * Render the current browser route and keep client-side navigation synchronized with history.
 *
 * @returns React element for the homepage, translator, or Sign Library.
 */
function SignovaRoutes() {
  const [path, setPath] = useState(window.location.pathname);

  /**
   * Navigate to an in-app path, update React route state, and reset scroll position.
   *
   * @param nextPath - Root-relative destination path.
   */
  const navigate = useCallback((nextPath: string) => {
    if (window.location.pathname !== nextPath) {
      window.history.pushState({}, "", nextPath);
    }
    setPath(nextPath);
    window.scrollTo({ top: 0, behavior: "instant" });
  }, []);

  /**
   * Subscribe to back and forward navigation when routes mount.
   *
   * @returns Effect cleanup that removes the history listener.
   */
  useEffect(() => {
    /** Synchronize route state with the browser's current pathname after a history event. */
    const handlePopState = () => setPath(window.location.pathname);
    window.addEventListener("popstate", handlePopState);
    /** Unsubscribe the route listener when the routing component unmounts. */
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  if (path === "/translator/words") {
    return (
      /** Navigate from the word translator back to the homepage. */
      <Suspense fallback={<div className="route-loading" role="status">Loading translator…</div>}>
        <WordTranslatorPage onHome={() => navigate("/")} />
      </Suspense>
    );
  }
  if (path === "/translator/alphabet") {
    return (
      /** Navigate from the alphabet translator back to the homepage. */
      <Suspense fallback={<div className="route-loading" role="status">Loading translator…</div>}>
        <AlphabetTranslatorPage onHome={() => navigate("/")} />
      </Suspense>
    );
  }
  if (path === "/sign-library") {
    return (
      <Suspense fallback={<div className="route-loading" role="status">Loading Sign Library…</div>}>
        <SignLibraryPage
          /** Navigate from the Sign Library back to the homepage. */
          onHome={() => navigate("/")}
          /** Navigate to the Sign Library when its navigation action is invoked. */
          onOpenLibrary={() => navigate("/sign-library")}
        />
      </Suspense>
    );
  }
  return (
    <HomePage
      /**
       * Open the translator route that matches the mode selected on the homepage.
       *
       * @param mode - Selected alphabet or word mode.
       */
      onOpenMode={mode =>
        navigate(mode === "word" ? "/translator/words" : "/translator/alphabet")
      }
      /** Open the Sign Library from the homepage. */
      onOpenLibrary={() => navigate("/sign-library")}
    />
  );
}

/**
 * Render the routed application and the DOM host for Ask Signova.
 *
 * @returns React fragment containing the current route and chat host.
 */
export default function App() {
  const chatHost = useRef<HTMLDivElement>(null);

  /**
   * Mount Ask Signova in its host after React commits the app.
   *
   * @returns Widget cleanup callback when the host exists, otherwise undefined.
   */
  useEffect(() => {
    if (chatHost.current) return mountChatbot(chatHost.current, `${API_BASE}/chatbot/ask`);
  }, []);

  return (
    <>
      <SignovaRoutes />
      <div ref={chatHost} />
    </>
  );
}
