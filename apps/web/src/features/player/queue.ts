/** Player state and queue changes, as a pure reducer. */
import type { Track } from "../../api/client";

export interface QueueItem {
  /** The same track can be queued twice, so a track ID does not identify an item. */
  key: number;
  track: Track;
}

/** `loading` covers both finding the stream address and the first buffering. */
export type Phase = "idle" | "loading" | "playing" | "paused" | "failed";

export interface PlayerState {
  queue: readonly QueueItem[];
  index: number;
  phase: Phase;
  /** Shown to the listener. Set when playback failed or needs a click. */
  message: string | null;
  nextKey: number;
}

export type PlayerAction =
  | { type: "play"; tracks: readonly Track[]; index: number }
  | { type: "insert"; track: Track; where: "next" | "last" }
  | { type: "jump"; index: number }
  | { type: "move"; key: number; by: -1 | 1 }
  | { type: "remove"; key: number }
  | { type: "clearUpcoming" }
  | { type: "phase"; phase: Phase; message?: string };

export const initialState: PlayerState = { queue: [], index: -1, phase: "idle", message: null, nextKey: 1 };

export function currentItem(state: PlayerState): QueueItem | null {
  return state.queue[state.index] ?? null;
}

export function playerReducer(state: PlayerState, action: PlayerAction): PlayerState {
  const current = currentItem(state);
  switch (action.type) {
    case "play": {
      if (!action.tracks[action.index]) return state;
      return {
        queue: action.tracks.map((track, offset) => ({ key: state.nextKey + offset, track })),
        index: action.index,
        phase: "loading",
        message: null,
        nextKey: state.nextKey + action.tracks.length,
      };
    }
    case "insert": {
      const item = { key: state.nextKey, track: action.track };
      const at = action.where === "next" ? state.index + 1 : state.queue.length;
      const queue = [...state.queue.slice(0, at), item, ...state.queue.slice(at)];
      const next = { ...state, queue, nextKey: state.nextKey + 1 };
      return current ? next : { ...next, index: 0, phase: "loading", message: null };
    }
    case "jump": {
      if (!state.queue[action.index] || action.index === state.index) return state;
      return { ...state, index: action.index, phase: "loading", message: null };
    }
    case "move": {
      const from = state.queue.findIndex((item) => item.key === action.key);
      const to = from + action.by;
      const [item, other] = [state.queue[from], state.queue[to]];
      if (!item || !other) return state;
      const queue = [...state.queue];
      queue[from] = other;
      queue[to] = item;
      return { ...state, queue, index: queue.findIndex((entry) => entry.key === current?.key) };
    }
    case "remove": {
      if (action.key === current?.key) return state;
      const queue = state.queue.filter((item) => item.key !== action.key);
      return { ...state, queue, index: queue.findIndex((item) => item.key === current?.key) };
    }
    case "clearUpcoming":
      return { ...state, queue: state.queue.slice(0, state.index + 1) };
    case "phase":
      return { ...state, phase: action.phase, message: action.message ?? null };
  }
}
