import type { Checkin } from "../../api/client";

/** A place on the Mood Field. Both run from -1 to 1. */
export interface Point {
  /** Unpleasant to pleasant. */
  valence: number;
  /** Calm to full of energy. */
  arousal: number;
}

export type MoodLabel = Checkin["labels"][number];
export type Goal = NonNullable<Checkin["desired"]["goal"]>;
export type Activity = NonNullable<Checkin["activity"]>;

export interface Choice<T> {
  value: T;
  label: string;
}

export const MOOD_LABELS: readonly Choice<MoodLabel>[] = [
  { value: "calm", label: "Calm" },
  { value: "content", label: "Content" },
  { value: "happy", label: "Happy" },
  { value: "excited", label: "Excited" },
  { value: "focused", label: "Focused" },
  { value: "neutral", label: "Neutral" },
  { value: "restless", label: "Restless" },
  { value: "tense", label: "Tense" },
  { value: "stressed", label: "Stressed" },
  { value: "bored", label: "Bored" },
  { value: "tired", label: "Tired" },
  { value: "sad", label: "Sad" },
];

export const GOALS: readonly Choice<Goal>[] = [
  { value: "focus", label: "Focus" },
  { value: "relax", label: "Relax" },
  { value: "energise", label: "Get energy" },
  { value: "uplift", label: "Feel brighter" },
  { value: "wind_down", label: "Wind down" },
  { value: "match_mood", label: "Match my mood" },
  { value: "explore", label: "Find something new" },
];

export const ACTIVITIES: readonly Choice<Activity>[] = [
  { value: "working", label: "Working" },
  { value: "studying", label: "Studying" },
  { value: "commuting", label: "Travelling" },
  { value: "exercising", label: "Exercising" },
  { value: "relaxing", label: "Relaxing" },
  { value: "socialising", label: "With people" },
  { value: "other", label: "Something else" },
];

export function labelOf<T>(choices: readonly Choice<T>[], value: T): string {
  return choices.find((choice) => choice.value === value)?.label ?? String(value);
}

function strength(value: number, below: string, above: string): string | null {
  const size = Math.abs(value);
  if (size < 0.15) return null;
  const degree = size < 0.4 ? "a little " : size < 0.75 ? "" : "very ";
  return degree + (value < 0 ? below : above);
}

export function describePleasantness({ valence }: Point): string {
  return strength(valence, "unpleasant", "pleasant") ?? "neither pleasant nor unpleasant";
}

export function describeEnergy({ arousal }: Point): string {
  return strength(arousal, "calm", "energetic") ?? "medium energy";
}

/** The place in words, such as "Pleasant, a little calm". */
export function describePoint(point: Point): string {
  const text = `${describePleasantness(point)}, ${describeEnergy(point)}`;
  return text.charAt(0).toUpperCase() + text.slice(1);
}
