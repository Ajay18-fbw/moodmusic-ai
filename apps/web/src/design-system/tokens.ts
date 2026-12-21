/**
 * Nocturne palette as data, so tests can check contrast and keep tokens.css in sync.
 * Keys map to CSS variables: `fgMuted` -> `--color-fg-muted`.
 */
export const palette = {
  ink: "#0E0B14",
  surface: "#17131F",
  raised: "#211B2C",
  line: "#342B40",
  fg: "#F3EEF8",
  fgMuted: "#B7AEC4",
  ember: "#FF8A5B",
  tide: "#5BD1C9",
  moodAmber: "#F5B14C",
  moodRose: "#E2557F",
  moodIndigo: "#4B47B8",
  moodTeal: "#3FB8AF",
} as const;

export type PaletteKey = keyof typeof palette;

/** Every text-on-background pairing the UI uses. Each must reach 4.5:1 (WCAG 2.2 AA, body text). */
export const textPairs: ReadonlyArray<readonly [text: PaletteKey, background: PaletteKey]> = [
  ["fg", "ink"],
  ["fg", "surface"],
  ["fg", "raised"],
  ["fgMuted", "ink"],
  ["fgMuted", "surface"],
  ["fgMuted", "raised"],
  ["ember", "ink"],
  ["ember", "surface"],
  ["ember", "raised"],
  ["tide", "ink"],
  ["tide", "surface"],
  ["tide", "raised"],
  ["ink", "ember"], // text on primary buttons
  ["ink", "tide"], // text on secondary buttons
];

/** Focus indicators must reach 3:1 against adjacent colours (WCAG 2.2 non-text contrast). */
export const focusPairs: ReadonlyArray<readonly [indicator: PaletteKey, background: PaletteKey]> = [
  ["ember", "ink"],
  ["ember", "surface"],
  ["ember", "raised"],
];

export function cssVariableName(key: PaletteKey): string {
  return `--color-${key.replace(/[A-Z]/g, (letter) => `-${letter.toLowerCase()}`)}`;
}
