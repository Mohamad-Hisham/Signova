import { describe, expect, it } from "vitest";
import library from "../../../backend/app/resources/sign_library.json";
import recipe from "../../../ml/words/configs/karsl_vocab_v1.json";
import { SignLibrarySchema } from "../api/contracts";
import {
  filterSigns,
  getSignCategories,
  sortWordsByAccuracy,
} from "../features/sign-library/data/signLibraryData";

const signEntries = SignLibrarySchema.parse(library).entries;
/**
 * Select alphabet entries from the full catalogue fixture.
 *
 * @param entry - Educational catalogue entry.
 * @returns True for entries whose kind is letter.
 */
const letters = signEntries.filter(entry => entry.kind === "letter");
/**
 * Select word entries from the full catalogue fixture.
 *
 * @param entry - Educational catalogue entry.
 * @returns True for entries whose kind is word.
 */
const words = signEntries.filter(entry => entry.kind === "word");

/** Group catalogue integrity, search, ranking, and filtering tests. */
describe("Sign Library catalogue and search", () => {
  /**
   * Verify the full educational collection has 100 KArSL words and 31 distinct licensed alphabet
   * photos.
   */
  it("includes all 100 KArSL IDs and 31 distinct alphabet photos", () => {
    expect(letters).toHaveLength(31);
    /**
     * Extract every public ID for the uniqueness assertion.
     *
     * @param entry - Catalogue entry.
     * @returns ID used to count distinct signs.
     */
    expect(new Set(signEntries.map(entry => entry.id)).size).toBe(131);
    /**
     * Collect public IDs of the word entries in catalogue order.
     *
     * @param entry - Word entry under test.
     * @returns The entry's public KArSL ID.
     */
    expect(words.map(entry => entry.id)).toEqual(
      /**
       * Generate the expected consecutive KArSL public IDs for the fixture.
       *
       * @param _ - Unused array slot allowing access to the index.
       * @param index - Zero-based index in the 100-sign range.
       * @returns Expected ID from karsl-71 through karsl-170.
       */
      Array.from({ length: 100 }, (_, index) => `karsl-${index + 71}`),
    );
    /**
     * Check that each alphabet entry has image media and a license.
     *
     * @param entry - Alphabet entry from the catalogue.
     * @returns Truthy license value when image media and a license are both present.
     */
    expect(letters.every(entry => entry.media?.type === "image" && entry.source?.license)).toBe(true);
    /**
     * Check that each word entry has video media and a source video reference.
     *
     * @param entry - Word entry from the catalogue.
     * @returns Truthy source link when video media and a source sample URL are both present.
     */
    expect(words.every(entry => entry.media?.type === "video" && entry.source?.sampleUrl)).toBe(true);
  });

  /** Verify that search finds normalized Arabic, English names, and alphabet aliases. */
  it("finds Arabic labels and aliases as well as English words and names", () => {
    /**
     * Extract public IDs from matches for the Arabic hospital label.
     *
     * @param entry - Matched word entry.
     * @returns ID used by the test to verify the hospital entry is present.
     */
    expect(filterSigns(words, "مُسْتَشْفَى", null).map(entry => entry.id)).toContain("karsl-92");
    /**
     * Extract public IDs from matches for the case-insensitive English hospital label.
     *
     * @param entry - Matched word entry.
     * @returns ID used by the test to verify the hospital entry is present.
     */
    expect(filterSigns(words, "  HOSPITAL ", null).map(entry => entry.id)).toContain("karsl-92");
    /**
     * Extract public letter IDs from matches for the Arabic Alef name.
     *
     * @param entry - Matched alphabet entry.
     * @returns ID used by the Alef match assertion.
     */
    expect(filterSigns(letters, "ألف", null).map(entry => entry.id)).toContain("Alef");
    /**
     * Extract public letter IDs from matches for the Baa alias.
     *
     * @param entry - Matched alphabet entry.
     * @returns ID used to verify that Beh is the sole match.
     */
    expect(filterSigns(letters, "Baa", null).map(entry => entry.id)).toEqual(["Beh"]);
  });

  /**
   * Verify that the measured vocabulary appears first in accuracy order with other words
   * retained.
   */
  it("puts the evaluated vocabulary first in accuracy order and keeps the other words", () => {
    const sorted = sortWordsByAccuracy(words);
    /**
     * Convert the evaluation recipe's numeric IDs to public IDs used by the catalogue.
     *
     * @param id - Evaluated KArSL ID from the recipe.
     * @returns Public string prefixed with karsl-.
     */
    const evaluatedIds = recipe.sign_ids.map(id => `karsl-${id}`);
    /**
     * Read the IDs of the thirty highest-priority words after ranking.
     *
     * @param entry - Ranked word entry.
     * @returns Public ID of the ranked word.
     */
    const firstThirty = sorted.slice(0, 30).map(entry => entry.id);
    expect([...firstThirty].sort()).toEqual([...evaluatedIds].sort());
    expect([firstThirty[0], firstThirty[15], firstThirty[23], firstThirty[29]])
      .toEqual(["karsl-169", "karsl-170", "karsl-95", "karsl-164"]);
    /**
     * Identify catalogue words outside the evaluated vocabulary to check their preserved order.
     *
     * @param entry - Word entry from the input catalogue.
     * @returns True for entries with no evaluated sign ID.
     */
    expect(sorted.slice(30)).toEqual(words.filter(entry => !evaluatedIds.includes(entry.id)));
  });

  /** Verify category filters respect the selected catalogue subset and search constraints. */
  it("keeps filters within the selected category or kind", () => {
    expect(getSignCategories(letters)).toEqual(["Alphabet"]);
    expect(filterSigns(words, "hospital", "Medical care")).toHaveLength(1);
    expect(filterSigns(words, "hospital", "Anatomy")).toHaveLength(0);
    expect(filterSigns(letters, "hospital", null)).toHaveLength(0);
  });
});
