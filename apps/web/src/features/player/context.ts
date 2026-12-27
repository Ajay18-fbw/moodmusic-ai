import { createContext, useContext } from "react";

import type { Track } from "../../api/client";
import type { PlayerState, QueueItem } from "./queue";

export interface Player extends Pick<PlayerState, "queue" | "index" | "phase" | "message"> {
  current: QueueItem | null;
  /** The element that makes the sound. Its time and volume change too often to be React state here. */
  audio: HTMLAudioElement;
  play: (tracks: readonly Track[], index?: number) => void;
  playNext: (track: Track) => void;
  add: (track: Track) => void;
  toggle: () => void;
  next: () => void;
  previous: () => void;
  jump: (index: number) => void;
  move: (key: number, by: -1 | 1) => void;
  remove: (key: number) => void;
  clearUpcoming: () => void;
  seekBy: (seconds: number) => void;
  shortcutsOn: boolean;
  setShortcutsOn: (on: boolean) => void;
}

export const PlayerContext = createContext<Player | null>(null);

export function usePlayer(): Player {
  const player = useContext(PlayerContext);
  if (!player) throw new Error("usePlayer needs a PlayerProvider");
  return player;
}
