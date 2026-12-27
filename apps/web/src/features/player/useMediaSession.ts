import { useEffect } from "react";

import { artistNames } from "../music/Credit";
import type { Player } from "./context";

/** Media keys, lock screen and headset buttons (FR-PLY-04). */
export function useMediaSession({ current, phase, index, queue, audio, toggle, next, previous }: Player) {
  const track = current?.track;
  const hasNext = index + 1 < queue.length;

  useEffect(() => {
    if (!("mediaSession" in navigator) || !track) return;
    navigator.mediaSession.metadata = new MediaMetadata({
      title: track.title,
      artist: artistNames(track),
      album: track.album?.title ?? "",
      artwork: track.image_url ? [{ src: track.image_url }] : [],
    });
  }, [track]);

  useEffect(() => {
    if (!("mediaSession" in navigator)) return;
    const session = navigator.mediaSession;
    const isActive = track !== undefined;
    session.playbackState = !isActive ? "none" : phase === "playing" ? "playing" : "paused";
    session.setActionHandler("play", isActive ? toggle : null);
    session.setActionHandler("pause", isActive ? toggle : null);
    session.setActionHandler("previoustrack", isActive ? previous : null);
    session.setActionHandler("nexttrack", hasNext ? next : null);
    session.setActionHandler(
      "seekto",
      isActive
        ? ({ seekTime }) => {
            if (seekTime !== undefined) audio.currentTime = seekTime;
          }
        : null,
    );
  }, [audio, hasNext, next, phase, previous, toggle, track]);
}
