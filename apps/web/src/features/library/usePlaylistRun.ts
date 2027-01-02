import { useCallback, useEffect, useRef, useState } from "react";

import type { LibraryItem, Track } from "../../api/client";
import { usePlayer } from "../player/context";
import { itemPath, libraryItem } from "./item";

/** After this many failures in a row the cause is not the songs, so stop skipping. */
const MAX_FAILURES_IN_A_ROW = 3;
const READ_MESSAGE_MS = 3000; // FR-PLY-07

type Song = NonNullable<LibraryItem["song"]>;

interface Turn {
  path: string;
  index: number;
  /** Null while tracks play in the player bar. */
  song: Song | null;
  number: number;
}

const pathOf = (item: LibraryItem | undefined) => {
  const kept = item && libraryItem(item);
  return kept ? itemPath(kept) : null;
};

/**
 * Plays tracks and songs in playlist order. Tracks go to our own player, several at once if they
 * follow each other. Songs need YouTube's player on the page, so the run ends with the page.
 */
export function usePlaylistRun(items: readonly LibraryItem[]) {
  const player = usePlayer();
  const [turn, setTurn] = useState<Turn | null>(null);
  const [message, setMessage] = useState("");
  const trackIds = useRef<ReadonlySet<string>>(new Set());
  const failures = useRef(0);

  const isMusicOn = player.phase === "playing" || player.phase === "loading";
  const currentPath =
    turn && !turn.song && player.current ? `track/${player.current.track.id}` : (turn?.path ?? null);

  const go = useCallback(
    (from: number, by: -1 | 1) => {
      for (let index = from; ; index += by) {
        const item = items[index];
        if (!item) break;
        const { track, song } = item;
        const path = pathOf(item) ?? "";
        if (song) {
          if (isMusicOn) player.toggle();
          setTurn((last) => ({ path, index, song, number: (last?.number ?? 0) + 1 }));
          return;
        }
        if (track?.playable) {
          const group: Track[] = [];
          for (const next of items.slice(index)) {
            if (next.song) break;
            if (next.track?.playable) group.push(next.track);
          }
          trackIds.current = new Set(group.map(({ id }) => id));
          player.play(group);
          setTurn((last) => ({ path, index, song: null, number: (last?.number ?? 0) + 1 }));
          return;
        }
      }
      setTurn(null);
    },
    [isMusicOn, items, player],
  );

  const step = (by: -1 | 1) => {
    if (!turn) return;
    const found = items.findIndex((item) => pathOf(item) === currentPath);
    // If the current one was removed, another one has taken its place.
    const next = found >= 0 ? found + by : by === 1 ? turn.index : turn.index - 1;
    go(next, by);
  };

  const fail = (title: string) => {
    failures.current += 1;
    if (failures.current >= MAX_FAILURES_IN_A_ROW) {
      setMessage(`${title} would not play either, so the playlist stopped. Try again later.`);
      setTurn(null);
    } else {
      setMessage(`${title} would not play, so it was skipped.`);
      step(1);
    }
  };

  // Events and timers read the newest state through this ref.
  const latest = useRef({ turn, step, fail, hasNext: false, title: "" });
  useEffect(() => {
    latest.current = {
      turn,
      step,
      fail,
      hasNext: player.index + 1 < player.queue.length,
      title: player.current?.track.title ?? "A track",
    };
  });

  const { audio, phase, queue } = player;
  useEffect(() => {
    const onEnded = () => {
      const { turn: now, hasNext, step: move } = latest.current;
      if (now && !now.song && !hasNext) move(1);
    };
    audio.addEventListener("ended", onEnded);
    return () => audio.removeEventListener("ended", onEnded);
  }, [audio]);

  const isOnTracks = turn !== null && turn.song === null;
  useEffect(() => {
    if (!isOnTracks) return undefined;
    if (phase === "playing") failures.current = 0;
    // The player skips failed tracks itself, except the last one.
    if (phase !== "failed" || latest.current.hasNext) return undefined;
    const timer = window.setTimeout(() => latest.current.fail(latest.current.title), READ_MESSAGE_MS);
    return () => window.clearTimeout(timer);
  }, [isOnTracks, phase]);

  // Something else was started: in the player bar during a song, or with a new queue.
  const wasMusicOn = useRef(isMusicOn);
  useEffect(() => {
    const hasStarted = isMusicOn && !wasMusicOn.current;
    wasMusicOn.current = isMusicOn;
    const now = latest.current.turn;
    if (now?.song ? hasStarted : now && !queue.some(({ track }) => trackIds.current.has(track.id))) setTurn(null);
  }, [isMusicOn, queue]);

  return {
    turn,
    currentPath,
    message,
    start: (index: number) => {
      failures.current = 0;
      setMessage("");
      go(index, 1);
    },
    next: () => step(1),
    previous: () => step(-1),
    /** Ends the run. A track in the player bar plays on. */
    stop: () => setTurn(null),
    onSongPlaying: () => {
      failures.current = 0;
    },
    onSongFailed: fail,
  };
}

export type PlaylistRun = ReturnType<typeof usePlaylistRun>;
