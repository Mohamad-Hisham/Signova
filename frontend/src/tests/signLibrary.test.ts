import { describe, expect, it } from "vitest";
import {
  filterSignWords,
  getSignCategories,
  getSignLibraryWords,
} from "../features/sign-library/data/signLibraryData";

const words = getSignLibraryWords();

describe("Sign Library data and search", () => {
  it("keeps the sample explicitly illustrative and reports only represented categories", () => {
    expect(words).toHaveLength(1);
    expect(words[0].isApproved).toBe(false);
    expect(words[0].gestureInstructions).toBeUndefined();
    expect(getSignCategories(words)).toEqual(["Food & Drinks"]);
  });

  it("searches Arabic, English, and tags without changing category scope", () => {
    expect(filterSignWords(words, "ماء", "All Words")).toHaveLength(1);
    expect(filterSignWords(words, "water", "All Words")).toHaveLength(1);
    expect(filterSignWords(words, "drink", "All Words")).toHaveLength(1);
    expect(filterSignWords(words, "water", "Food & Drinks")).toHaveLength(1);
    expect(filterSignWords(words, "water", "People")).toHaveLength(0);
  });

  it("returns no match for words outside the current sample collection", () => {
    expect(filterSignWords(words, "hello", "All Words")).toHaveLength(0);
  });
});
