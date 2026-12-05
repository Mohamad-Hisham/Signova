import RecognitionWorkspace from "../RecognitionWorkspace";

/** Navigate home from the alphabet translator page when the workspace completes its leave flow. */
type Props = { onHome: () => void };

/**
 * Open the shared recognition workspace with alphabet as its initial mode.
 *
 * @param props - Callback for returning to the homepage.
 * @returns React workspace configured for alphabet recognition.
 */
export default function AlphabetTranslatorPage({ onHome }: Props) {
  return <RecognitionWorkspace mode="alphabet" onHome={onHome} />;
}
