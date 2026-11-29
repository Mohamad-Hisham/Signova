import { motion } from "motion/react";
import { ArrowUpLeft, MoveUpRight } from "lucide-react";
import type { SignWord } from "../types/signLibrary.types";
import SignMediaViewer from "./SignMediaViewer";

type Props = {
  word: SignWord;
  index: number;
  onSelect: (word: SignWord, trigger: HTMLButtonElement) => void;
};

export default function SignWordCard({ word, index, onSelect }: Props) {
  return (
    <motion.article
      className="sign-word-card"
      layout
      initial={{ opacity: 0, y: 18 }}
      animate={{ opacity: 1, y: 0 }}
      exit={{ opacity: 0, y: -10 }}
      transition={{ duration: 0.32, delay: Math.min(index * 0.055, 0.22) }}
    >
      <button
        className="sign-word-card-open"
        type="button"
        onClick={event => onSelect(word, event.currentTarget)}
        aria-label={`View details for ${word.arabicWord}${word.englishWord ? `, ${word.englishWord}` : ""}`}
      >
        <SignMediaViewer word={word} />
        <div className="sign-word-card-body">
          <div className="sign-word-card-heading">
            <div className="sign-word-card-title">
              <span className="sign-word-arabic" lang="ar" dir="rtl">
                {word.arabicWord}
              </span>
              {word.englishWord && (
                <span className="sign-word-english" lang="en" dir="ltr">
                  {word.englishWord}
                </span>
              )}
            </div>
            <span className="sign-word-open-icon" aria-hidden="true">
              <ArrowUpLeft size={17} />
            </span>
          </div>
          <div className="sign-word-card-footer">
            <span className="sign-word-category">{word.category}</span>
            {!word.isApproved && (
              <span className="sign-sample-tag">Sample</span>
            )}
          </div>
          <span className="sign-word-details-link">
            View details <MoveUpRight size={15} aria-hidden="true" />
          </span>
        </div>
      </button>
    </motion.article>
  );
}
