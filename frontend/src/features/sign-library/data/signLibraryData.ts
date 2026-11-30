import type { SignEntry } from "../../../api/contracts";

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
