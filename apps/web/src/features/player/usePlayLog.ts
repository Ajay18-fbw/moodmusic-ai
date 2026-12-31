import { useEffect, useRef } from "react";

import { apiPost, apiSend, type PlayReport, type PlayResponse } from "../../api/client";
import { onUserChange, useSession } from "../account/session";
import type { Phase, QueueItem } from "./queue";

const REPORT_EVERY_MS = 30_000;

type EndReason = NonNullable<PlayReport["end_reason"]>;

interface OpenPlay {
  /** Null if the start could not be saved. Then the rest is not reported either. */
  id: Promise<number | null>;
  heardMs: number;
  reportedMs: number;
}

function startPlay(trackId: string): OpenPlay {
  const id = apiPost<PlayResponse>("/plays", { track_id: trackId }).then(
    (play) => play.id,
    () => null,
  );
  return { id, heardMs: 0, reportedMs: 0 };
}

/** History is a convenience, so a failure here never disturbs the music. */
async function report(play: OpenPlay, endReason?: EndReason) {
  const body: PlayReport = { ms_played: Math.round(play.heardMs) };
  if (endReason) body.end_reason = endReason;
  play.reportedMs = play.heardMs;
  const id = await play.id;
  // `keepalive` lets the last report leave while the page closes.
  if (id !== null) await apiSend("PATCH", `/plays/${id}`, body, { keepalive: true }).catch(() => undefined);
}

/** Tells the API what a signed-in user plays, how much of it was heard, and how it ended. */
export function usePlayLog(audio: HTMLAudioElement, current: QueueItem | null, phase: Phase) {
  const isSignedIn = useSession().status === "signed-in";
  const open = useRef<OpenPlay | null>(null);
  const latest = useRef({ current, isSignedIn });
  useEffect(() => {
    latest.current = { current, isSignedIn };
  });

  useEffect(() => {
    /** Where the last counted moment was. Null while jumping, which is not listening. */
    let position: number | null = null;

    const count = () => {
      const play = open.current;
      if (!play || position === null) return;
      play.heardMs += Math.max(0, audio.currentTime - position) * 1000;
      position = audio.currentTime;
      if (play.heardMs - play.reportedMs >= REPORT_EVERY_MS) void report(play);
    };
    const onPlaying = () => {
      position = audio.currentTime;
      const { current: item, isSignedIn: known } = latest.current;
      if (item && known) open.current ??= startPlay(item.track.id);
    };
    const onJump = () => {
      position = null;
    };
    const onSeeked = () => {
      position = audio.currentTime;
    };
    const onEnded = () => {
      count();
      if (open.current) void report(open.current, "completed");
      open.current = null; // Playing it again is another play.
    };
    const onLeave = () => {
      count();
      if (open.current) void report(open.current, "stopped");
    };
    const events = {
      playing: onPlaying,
      timeupdate: count,
      seeking: onJump,
      emptied: onJump,
      seeked: onSeeked,
      ended: onEnded,
    };
    for (const [name, listener] of Object.entries(events)) audio.addEventListener(name, listener);
    window.addEventListener("pagehide", onLeave);
    const stopWatchingUser = onUserChange(() => {
      open.current = null; // The play belongs to the one who left.
    });
    return () => {
      for (const [name, listener] of Object.entries(events)) audio.removeEventListener(name, listener);
      window.removeEventListener("pagehide", onLeave);
      stopWatchingUser();
    };
  }, [audio]);

  // Another item took over before this one ended.
  const currentKey = current?.key;
  useEffect(
    () => () => {
      if (open.current) void report(open.current, "skipped");
      open.current = null;
    },
    [currentKey],
  );

  useEffect(() => {
    const { current: item, isSignedIn: known } = latest.current;
    if (phase !== "failed" || !item || !known) return;
    void report(open.current ?? startPlay(item.track.id), "error");
    open.current = null;
  }, [phase, currentKey]);
}
