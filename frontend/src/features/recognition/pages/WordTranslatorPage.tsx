import RecognitionWorkspace from "../RecognitionWorkspace";

/** Navigate home from the word translator page when the workspace completes its leave flow. */
type Props = { onHome: () => void };

/**
 * Open the shared recognition workspace with word as its initial mode.
 *
 * @param props - Callback for returning to the homepage.
 * @returns React workspace configured for word recognition.
 */
export default function WordTranslatorPage({ onHome }: Props) {
  return <RecognitionWorkspace mode="word" onHome={onHome} />;
}
