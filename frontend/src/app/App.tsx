import { lazy, Suspense, useCallback, useEffect, useRef, useState } from "react";
import { mountChatbot } from "../../../Chatbot/web/widget";
import { API_BASE } from "../api/endpoints";
import HomePage from "../features/home/HomePage";

const AlphabetTranslatorPage = lazy(
  () => import("../features/recognition/pages/AlphabetTranslatorPage"),
);
const WordTranslatorPage = lazy(
  () => import("../features/recognition/pages/WordTranslatorPage"),
);
const SignLibraryPage = lazy(
  () => import("../features/sign-library/SignLibrary"),
);

function SignovaRoutes() {
  const [path, setPath] = useState(window.location.pathname);

  const navigate = useCallback((nextPath: string) => {
    if (window.location.pathname !== nextPath) {
      window.history.pushState({}, "", nextPath);
    }
    setPath(nextPath);
    window.scrollTo({ top: 0, behavior: "instant" });
  }, []);

  useEffect(() => {
    const handlePopState = () => setPath(window.location.pathname);
    window.addEventListener("popstate", handlePopState);
    return () => window.removeEventListener("popstate", handlePopState);
  }, []);

  if (path === "/translator/words") {
    return (
      <Suspense fallback={<div className="route-loading" role="status">Loading translator…</div>}>
        <WordTranslatorPage onHome={() => navigate("/")} />
      </Suspense>
    );
  }
  if (path === "/translator/alphabet") {
    return (
      <Suspense fallback={<div className="route-loading" role="status">Loading translator…</div>}>
        <AlphabetTranslatorPage onHome={() => navigate("/")} />
      </Suspense>
    );
  }
  if (path === "/sign-library") {
    return (
      <Suspense fallback={<div className="route-loading" role="status">Loading Sign Library…</div>}>
        <SignLibraryPage
          onHome={() => navigate("/")}
          onOpenLibrary={() => navigate("/sign-library")}
        />
      </Suspense>
    );
  }
  return (
    <HomePage
      onOpenMode={mode =>
        navigate(mode === "word" ? "/translator/words" : "/translator/alphabet")
      }
      onOpenLibrary={() => navigate("/sign-library")}
    />
  );
}

export default function App() {
  const chatHost = useRef<HTMLDivElement>(null);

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
