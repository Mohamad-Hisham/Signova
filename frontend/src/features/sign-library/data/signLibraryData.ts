import { sampleSigns } from "./sampleSigns";
import type { SignWord } from "../types/signLibrary.types";

export function getSignLibraryWords(): SignWord[] {
  return sampleSigns;
}

export function filterSignWords(
  words: SignWord[],
  query: string,
  category: string,
): SignWord[] {
  const normalizedQuery = query.trim().normalize("NFC").toLocaleLowerCase();

  return words.filter(word => {
    const matchesCategory = category === "All Words" || word.category === category;
    if (!matchesCategory) return false;
    if (!normalizedQuery) return true;

    return [
      word.arabicWord,
      word.englishWord ?? "",
      word.category,
      ...word.tags,
    ].some(value =>
      value.normalize("NFC").toLocaleLowerCase().includes(normalizedQuery),
    );
  });
}

export function getSignCategories(words: SignWord[]): string[] {
  return [...new Set(words.map(word => word.category))].sort((a, b) =>
    a.localeCompare(b),
  );
}
