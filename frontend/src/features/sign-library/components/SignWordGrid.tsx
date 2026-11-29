import { AnimatePresence, motion } from "motion/react";
import type { SignWord } from "../types/signLibrary.types";
import SignWordCard from "./SignWordCard";

type Props = {
  words: SignWord[];
  onSelect: (word: SignWord, trigger: HTMLButtonElement) => void;
};

export default function SignWordGrid({ words, onSelect }: Props) {
  return (
    <motion.div
      className="sign-word-grid"
      layout
      aria-live="polite"
      aria-relevant="additions removals"
    >
      <AnimatePresence mode="popLayout">
        {words.map((word, index) => (
          <SignWordCard
            key={word.id}
            word={word}
            index={index}
            onSelect={onSelect}
          />
        ))}
      </AnimatePresence>
    </motion.div>
  );
}
