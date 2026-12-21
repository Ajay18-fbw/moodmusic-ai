import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

import { contrastRatio } from "./contrast";
import { cssVariableName, focusPairs, palette, textPairs, type PaletteKey } from "./tokens";

// Vitest runs from apps/web. (In the jsdom environment import.meta.url is not a file: URL.)
const tokensCss = readFileSync(resolve(process.cwd(), "src/design-system/tokens.css"), "utf8");

describe("contrastRatio", () => {
  it("matches known WCAG values", () => {
    expect(contrastRatio("#000000", "#FFFFFF")).toBeCloseTo(21, 5);
    expect(contrastRatio("#777777", "#777777")).toBeCloseTo(1, 5);
    expect(contrastRatio("#767676", "#FFFFFF")).toBeCloseTo(4.54, 2);
  });

  it("is symmetric", () => {
    expect(contrastRatio(palette.fg, palette.ink)).toBeCloseTo(contrastRatio(palette.ink, palette.fg), 10);
  });

  it("rejects malformed colours", () => {
    expect(() => contrastRatio("#FFF", "#000000")).toThrow(/6-digit hex/);
  });
});

describe("Nocturne palette accessibility", () => {
  it.each(textPairs)("%s text on %s reaches 4.5:1", (text, background) => {
    expect(contrastRatio(palette[text], palette[background])).toBeGreaterThanOrEqual(4.5);
  });

  it.each(focusPairs)("%s focus ring on %s reaches 3:1", (indicator, background) => {
    expect(contrastRatio(palette[indicator], palette[background])).toBeGreaterThanOrEqual(3);
  });
});

describe("tokens.css", () => {
  const css = tokensCss.toLowerCase();

  it.each(Object.keys(palette) as PaletteKey[])("defines %s with the same value as tokens.ts", (key) => {
    expect(css).toContain(`${cssVariableName(key)}: ${palette[key].toLowerCase()};`);
  });
});
