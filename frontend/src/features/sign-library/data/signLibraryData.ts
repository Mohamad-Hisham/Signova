import type { SignEntry } from "../../../api/contracts";

// Held-out signer results from the 30-sign experiment in
// ml/words/reports/karsl_vocab_v1.ipynb. Ties follow the notebook's order.
const wordAccuracyRank = new Map([
  169, 149, 167, 97, 141, 100, 134, 163, 143, 154, 152, 151, 155, 106, 122, // 100.0%
  170, 112, 153, 144, 92, 123, 156, 162, // 95.8%
  95, 137, 145, 127, // 91.7%
  135, 111, 164, // 87.5%, 83.3%, 66.7%
].map((id, index) => [`karsl-${id}`, index]));

export function sortWordsByAccuracy(entries: SignEntry[]): SignEntry[] {
  const unranked = wordAccuracyRank.size;
  return [...entries].sort((first, second) =>
    (wordAccuracyRank.get(first.id) ?? unranked) -
    (wordAccuracyRank.get(second.id) ?? unranked),
  );
}

function normalizeSearch(value: string): string {
  return value
    .normalize("NFC")
    .replace(/[\u0640\u064b-\u0652\u0670]/g, "")
    .trim()
    .replace(/\s+/g, " ")
    .toLowerCase();
}

export function filterSigns(
  entries: SignEntry[],
  query: string,
  category: string | null,
): SignEntry[] {
  const normalizedQuery = normalizeSearch(query);

  return entries.filter(entry => {
    if (category !== null && entry.category !== category) return false;
    if (!normalizedQuery) return true;

    return [
      entry.arabic,
      entry.english ?? "",
      entry.category,
      ...(entry.aliases ?? []),
    ].some(value => normalizeSearch(value).includes(normalizedQuery));
  });
}

export function getSignCategories(entries: SignEntry[]): string[] {
  return [...new Set(entries.map(entry => entry.category))].sort((a, b) =>
    a.localeCompare(b, "en"),
  );
}
