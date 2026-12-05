import type { SignEntry } from "../../../api/contracts";

// Held-out signer results from the 30-sign experiment in
// ml/words/reports/karsl_vocab_v1.ipynb. Ties follow the notebook's order.
const wordAccuracyRank = new Map([
  169, 149, 167, 97, 141, 100, 134, 163, 143, 154, 152, 151, 155, 106, 122, // 100.0%
  170, 112, 153, 144, 92, 123, 156, 162, // 95.8%
  95, 137, 145, 127, // 91.7%
  135, 111, 164, // 87.5%, 83.3%, 66.7%
/**
 * Index each measured word ID by its position in the held-out signer results.
 *
 * @param id - Numeric KArSL sign ID.
 * @param index - Position in the experiment's descending accuracy order.
 * @returns Pair of public sign ID and accuracy rank.
 */
].map((id, index) => [`karsl-${id}`, index]));

/**
 * Sort a copied list of signs by the recorded word accuracy rank while leaving unranked entries
 * at the end.
 *
 * @param entries - Sign entries to order for display.
 * @returns New sorted array, retaining input order for ties.
 */
export function sortWordsByAccuracy(entries: SignEntry[]): SignEntry[] {
  const unranked = wordAccuracyRank.size;
  /**
   * Compare the recorded ranking of two entries and place unranked ones after ranked entries.
   *
   * @param first - First sign in the comparison.
   * @param second - Second sign in the comparison.
   * @returns Difference of rank values used by Array.sort.
   */
  return [...entries].sort((first, second) =>
    (wordAccuracyRank.get(first.id) ?? unranked) -
    (wordAccuracyRank.get(second.id) ?? unranked),
  );
}

/**
 * Normalize Arabic and English search text for case, spacing, accents used by the Arabic form,
 * and elongation marks.
 *
 * @param value - Raw query or searchable entry field.
 * @returns Lowercase NFC string with Arabic marks removed and repeated whitespace collapsed.
 */
function normalizeSearch(value: string): string {
  return value
    .normalize("NFC")
    .replace(/[\u0640\u064b-\u0652\u0670]/g, "")
    .trim()
    .replace(/\s+/g, " ")
    .toLowerCase();
}

/**
 * Apply the selected category and normalized substring search to the available signs.
 *
 * @param entries - Catalogue entries within the selected sign type.
 * @param query - Raw Arabic or English search text.
 * @param category - Required category, or null to include any category.
 * @returns Entries matching the category and query, in their original order.
 */
export function filterSigns(
  entries: SignEntry[],
  query: string,
  category: string | null,
): SignEntry[] {
  const normalizedQuery = normalizeSearch(query);

  /**
   * Check the category and searchable fields of one sign against the active filters.
   *
   * @param entry - Sign entry to test.
   * @returns True when the entry satisfies both filters.
   */
  return entries.filter(entry => {
    if (category !== null && entry.category !== category) return false;
    if (!normalizedQuery) return true;

    return [
      entry.arabic,
      entry.english ?? "",
      entry.category,
      ...(entry.aliases ?? []),
    /**
     * Check one sign's text or metadata for the normalized search query.
     *
     * @param value - Searchable label, category, or alias.
     * @returns True when its normalized form contains the query.
     */
    ].some(value => normalizeSearch(value).includes(normalizedQuery));
  });
}

/**
 * List categories available in the supplied catalogue subset.
 *
 * @param entries - Sign entries from which categories are derived.
 * @returns Unique category strings in English locale sort order.
 */
export function getSignCategories(entries: SignEntry[]): string[] {
  /**
   * Extract the category from one sign for filter generation.
   *
   * @param entry - Sign record.
   * @returns Its category string.
   */
  /**
   * Order two category labels using English locale comparison.
   *
   * @param a - First category label.
   * @param b - Second category label.
   * @returns Comparison result used for ascending sorting.
   */
  return [...new Set(entries.map(entry => entry.category))].sort((a, b) =>
    a.localeCompare(b, "en"),
  );
}
