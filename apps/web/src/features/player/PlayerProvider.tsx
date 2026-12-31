import { useQueryClient } from "@tanstack/react-query";
import { type ReactNode, useCallback, useEffect, useMemo, useReducer, useRef, useState } from "react";

import { apiGet, type Playback, type Track } from "../../api/client";
import { artistNames } from "../music/Credit";
import { type Player, PlayerContext } from "./context";
import { currentItem, initialState, playerReducer } from "./queue";
import { useMediaSession } from "./useMediaSession";
import { usePlayLog } from "./usePlayLog";
import { useShortcuts } from "./useShortcuts";

const ADVANCE_AFTER_MS = 3000; // FR-PLY-07
/** After this many failures in a row the cause is not the track, so stop skipping. */
const MAX_FAILURES_IN_A_ROW = 3;
/** Shorter than the API's own memory, so a refetch here usually gets a fresh address. */
const ADDRESS_REUSED_FOR_MS = 5 * 60_000;
const RESTART_AFTER_S = 3;

const MESSAGES = {
  source_removed: "This track is no longer available.",
  provider_down: "Jamendo is not answering right now. Press play to try again.",
  not_configured: "Playback is not set up on this server.",
  unreachable: "MoodMusic is not reachable. Press play to try again.",
  stream_failed: "This track would not play.",
  blocked: "Press play to start.",
} as const;

type Failure = Exclude<keyof typeof MESSAGES, "blocked">;
/** These are about one track. For the others the next track would fail as well. */
const SKIPPABLE: ReadonlySet<Failure> = new Set(["source_removed", "stream_failed"]);

function playbackQuery(trackId: string, refresh = false) {
  return {
    queryKey: ["playback", trackId],
    queryFn: () =>
      apiGet<Playback>(`/tracks/${encodeURIComponent(trackId)}/playback${refresh ? "?refresh=true" : ""}`),
    // Only a working address is worth reusing. A failure may be over by now.
    staleTime: ({ state }: { state: { data?: Playback | undefined } }) =>
      !refresh && state.data?.kind === "stream" ? ADDRESS_REUSED_FOR_MS : 0,
    retry: false,
  };
}

export function PlayerProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [audio] = useState(() => new Audio());
  const [state, dispatch] = useReducer(playerReducer, initialState);
  const { queue, index, phase, message } = state;
  const current = currentItem(state);
  const upcoming = queue[index + 1] ?? null;
  usePlayLog(audio, current, phase);

  // Event handlers and timers read the newest state through this ref.
  const latest = useRef({ index, phase, current, hasNext: upcoming !== null });
  useEffect(() => {
    latest.current = { index, phase, current, hasNext: upcoming !== null };
  });

  /** Changes with every request to load, so an answer for an earlier one is ignored. */
  const loadId = useRef(0);
  const wantsToPlay = useRef(false);
  const hasRefreshed = useRef(false);
  const failuresInARow = useRef(0);
  const advanceTimer = useRef<number | undefined>(undefined);

  const startAudio = useCallback(() => {
    audio.play().catch((error: unknown) => {
      // Browsers can refuse sound that did not follow a click closely enough. Other failures
      // arrive as an `error` event, and an aborted play() means something newer took over.
      if (error instanceof DOMException && error.name === "NotAllowedError") {
        dispatch({ type: "phase", phase: "paused", message: MESSAGES.blocked });
      }
    });
  }, [audio]);

  const fail = useCallback((failure: Failure) => {
    failuresInARow.current += 1;
    const skips =
      SKIPPABLE.has(failure) && latest.current.hasNext && failuresInARow.current < MAX_FAILURES_IN_A_ROW;
    const text = MESSAGES[failure];
    dispatch({ type: "phase", phase: "failed", message: skips ? `${text} Playing the next one.` : text });
    if (skips) {
      advanceTimer.current = window.setTimeout(() => {
        wantsToPlay.current = true;
        dispatch({ type: "jump", index: latest.current.index + 1 });
      }, ADVANCE_AFTER_MS);
    }
  }, []);

  const load = useCallback(
    async (trackId: string, { refresh = false, resumeAt = 0 } = {}) => {
      const id = ++loadId.current;
      window.clearTimeout(advanceTimer.current);
      hasRefreshed.current = refresh;

      let failure: Failure;
      try {
        const playback = await queryClient.fetchQuery(playbackQuery(trackId, refresh));
        if (id !== loadId.current) return;
        if (playback.kind === "stream") {
          audio.src = playback.url;
          if (resumeAt > 0) audio.currentTime = resumeAt;
          if (wantsToPlay.current) startAudio();
          return;
        }
        failure = playback.reason;
      } catch {
        if (id !== loadId.current) return;
        failure = "unreachable";
      }
      queryClient.removeQueries({ queryKey: ["playback", trackId] });
      fail(failure);
    },
    [audio, fail, queryClient, startAudio],
  );

  // Load whenever another queue item becomes the current one.
  const currentKey = current?.key;
  useEffect(() => {
    const item = latest.current.current;
    if (currentKey === undefined || !item) return;
    // Drop the old track at once, so that Play cannot bring it back while the new one loads.
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
    void load(item.track.id);
    return () => {
      loadId.current += 1;
      window.clearTimeout(advanceTimer.current);
    };
  }, [audio, currentKey, load]);

  // Look up the next address early, so there is little silence between tracks.
  const upcomingId = upcoming?.track.id;
  useEffect(() => {
    if (phase === "playing" && upcomingId) void queryClient.prefetchQuery(playbackQuery(upcomingId));
  }, [phase, queryClient, upcomingId]);

  useEffect(() => {
    const onPlaying = () => {
      failuresInARow.current = 0;
      dispatch({ type: "phase", phase: "playing" });
    };
    const onPause = () => {
      // Also fires while switching tracks and at the end, which are handled elsewhere.
      if (latest.current.phase !== "playing" || audio.ended) return;
      wantsToPlay.current = false;
      dispatch({ type: "phase", phase: "paused" });
    };
    const onEnded = () => {
      if (latest.current.hasNext) {
        wantsToPlay.current = true;
        dispatch({ type: "jump", index: latest.current.index + 1 });
      } else {
        wantsToPlay.current = false;
        dispatch({ type: "phase", phase: "paused" });
      }
    };
    const onError = () => {
      const { current: item } = latest.current;
      if (!item) return;
      queryClient.removeQueries({ queryKey: ["playback", item.track.id] });
      if (hasRefreshed.current) {
        fail("stream_failed");
      } else {
        // The address may have expired. Ask for a new one once and carry on from the same place.
        if (wantsToPlay.current) dispatch({ type: "phase", phase: "loading" });
        void load(item.track.id, { refresh: true, resumeAt: audio.currentTime });
      }
    };
    audio.addEventListener("playing", onPlaying);
    audio.addEventListener("pause", onPause);
    audio.addEventListener("ended", onEnded);
    audio.addEventListener("error", onError);
    return () => {
      audio.removeEventListener("playing", onPlaying);
      audio.removeEventListener("pause", onPause);
      audio.removeEventListener("ended", onEnded);
      audio.removeEventListener("error", onError);
      audio.pause();
    };
  }, [audio, fail, load, queryClient]);

  const [shortcutsOn, setShortcutsOn] = useState(true);

  const actions = useMemo(() => {
    const goTo = (target: number) => {
      wantsToPlay.current = true;
      dispatch({ type: "jump", index: target });
    };
    return {
      play: (tracks: readonly Track[], start = 0) => {
        wantsToPlay.current = true;
        failuresInARow.current = 0;
        dispatch({ type: "play", tracks, index: start });
      },
      insert: (track: Track, where: "next" | "last") => {
        if (!latest.current.current) wantsToPlay.current = true;
        dispatch({ type: "insert", track, where });
      },
      toggle: () => {
        const { phase: now, current: item } = latest.current;
        if (!item) return;
        if (now === "playing" || (now === "loading" && wantsToPlay.current)) {
          wantsToPlay.current = false;
          audio.pause();
          dispatch({ type: "phase", phase: "paused" });
        } else {
          wantsToPlay.current = true;
          dispatch({ type: "phase", phase: "loading" });
          if (now === "failed") {
            failuresInARow.current = 0;
            void load(item.track.id, { refresh: true });
          } else if (audio.hasAttribute("src")) {
            startAudio();
          }
        }
      },
      next: () => goTo(latest.current.index + 1),
      previous: () => {
        if (audio.currentTime > RESTART_AFTER_S || latest.current.index === 0) audio.currentTime = 0;
        else goTo(latest.current.index - 1);
      },
      jump: goTo,
      seekBy: (seconds: number) => {
        if (!Number.isFinite(audio.duration)) return;
        audio.currentTime = Math.min(audio.duration, Math.max(0, audio.currentTime + seconds));
      },
    };
  }, [audio, load, startAudio]);

  const player = useMemo<Player>(
    () => ({
      queue,
      index,
      phase,
      message,
      current,
      audio,
      play: actions.play,
      playNext: (track) => actions.insert(track, "next"),
      add: (track) => actions.insert(track, "last"),
      toggle: actions.toggle,
      next: actions.next,
      previous: actions.previous,
      jump: actions.jump,
      move: (key, by) => dispatch({ type: "move", key, by }),
      remove: (key) => dispatch({ type: "remove", key }),
      clearUpcoming: () => dispatch({ type: "clearUpcoming" }),
      seekBy: actions.seekBy,
      shortcutsOn,
      setShortcutsOn,
    }),
    [actions, audio, current, index, message, phase, queue, shortcutsOn],
  );

  useMediaSession(player);
  useShortcuts(player);

  return (
    <PlayerContext.Provider value={player}>
      {children}
      <p role="status" className="sr-only">
        {phase === "playing" && current && `Now playing ${current.track.title} by ${artistNames(current.track)}`}
      </p>
    </PlayerContext.Provider>
  );
}
