import axe from "axe-core";
import { expect } from "vitest";

export async function expectNoAxeViolations(container: HTMLElement) {
  // Colour contrast cannot be computed in jsdom; tokens.test.ts checks it from the palette instead.
  const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
  const summary = results.violations.map((violation) => `${violation.id}: ${violation.help}`);
  expect(summary).toEqual([]);
}
