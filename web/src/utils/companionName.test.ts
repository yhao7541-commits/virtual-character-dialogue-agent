import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { normalizeCompanionName, validateCompanionName } from "./companionName";

type CompanionNameVector = {
  description: string;
  category: string;
  input: string;
  normalized: string;
  error: string | null;
};

const vectors = JSON.parse(
  readFileSync(
    resolve(process.cwd(), "../tests/fixtures/companion_name_vectors.json"),
    "utf8"
  )
) as CompanionNameVector[];

describe("companion name validation", () => {
  it("shares vectors covering the required Unicode categories", () => {
    const categories = new Set(vectors.map((vector) => vector.category));

    for (const category of [
      "ascii",
      "chinese",
      "emoji",
      "combining",
      "zwj",
      "full_width",
      "control",
      "invisible"
    ]) {
      expect(categories.has(category)).toBe(true);
    }
  });

  it.each(vectors)("$description", ({ input, normalized, error }) => {
    expect(normalizeCompanionName(input)).toBe(normalized);
    expect(validateCompanionName(input)).toBe(error);
  });
});
