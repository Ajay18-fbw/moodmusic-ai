import axe from "axe-core";
import { expect } from "vitest";

export async function expectNoAxeViolations(container: HTMLElement) {
  // Colour contrast cannot be computed in jsdom; tokens.test.ts checks it from the palette instead.
  // jsdom loads no frames, so axe cannot look inside them.
  const results = await axe.run(container, {
    iframes: false,
    rules: { "color-contrast": { enabled: false } },
  });
  const summary = results.violations.map((violation) => `${violation.id}: ${violation.help}`);
  expect(summary).toEqual([]);
}
