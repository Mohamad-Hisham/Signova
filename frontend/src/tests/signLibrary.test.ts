import { describe, expect, it } from "vitest";
import library from "../../../backend/app/resources/sign_library.json";
import { SignLibrarySchema } from "../api/contracts";
import {
  filterSigns,
  getSignCategories,
} from "../features/sign-library/data/signLibraryData";

const signEntries = SignLibrarySchema.parse(library).entries;
const letters = signEntries.filter(entry => entry.kind === "letter");
const words = signEntries.filter(entry => entry.kind === "word");

describe("Sign Library catalogue and search", () => {
  it("includes all 100 KArSL IDs and 31 distinct alphabet photos", () => {
    expect(letters).toHaveLength(31);
    expect(new Set(signEntries.map(entry => entry.id)).size).toBe(131);
    expect(words.map(entry => entry.id)).toEqual(
      Array.from({ length: 100 }, (_, index) => `karsl-${index + 71}`),
    );
    expect(letters.every(entry => entry.media?.type === "image" && entry.source?.license)).toBe(true);
    expect(words.every(entry => entry.media?.type === "video" && entry.source?.sampleUrl)).toBe(true);
  });

  it("finds Arabic labels and aliases as well as English words and names", () => {
    expect(filterSigns(words, "مُسْتَشْفَى", null).map(entry => entry.id)).toContain("karsl-92");
    expect(filterSigns(words, "  HOSPITAL ", null).map(entry => entry.id)).toContain("karsl-92");
    expect(filterSigns(letters, "ألف", null).map(entry => entry.id)).toContain("Alef");
    expect(filterSigns(letters, "Baa", null).map(entry => entry.id)).toEqual(["Beh"]);
  });

  it("keeps filters within the selected category or kind", () => {
    expect(getSignCategories(letters)).toEqual(["Alphabet"]);
    expect(filterSigns(words, "hospital", "Medical care")).toHaveLength(1);
    expect(filterSigns(words, "hospital", "Anatomy")).toHaveLength(0);
    expect(filterSigns(letters, "hospital", null)).toHaveLength(0);
  });
});
