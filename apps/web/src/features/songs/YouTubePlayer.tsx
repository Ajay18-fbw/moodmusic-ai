import { useEffect, useRef } from "react";

import { embedUrl, ENDED, loadYouTubeApi, NO_REFERRER, PLAYING, type YouTubeApi } from "./youtube";

interface YouTubePlayerProps {
  videoId: string;
  title: string;
  /** Another number plays the same video again. */
  turn: number;
  onPlaying: () => void;
  onEnded: () => void;
  onFailed: (canTryOthers: boolean) => void;
  /** The browser wants a press on the video first. */
  onBlocked: () => void;
  /** The video plays, but nobody will tell us when it ends. */
  onSilent: () => void;
}

/**
 * Plays one video after the other in the same player, because a browser that let it make sound once
 * lets it go on. YouTube's rules: a video starts by itself only while the player can be seen.
 */
export function YouTubePlayer({ videoId, title, turn, ...handlers }: YouTubePlayerProps) {
  const box = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLIFrameElement | null>(null);
  const player = useRef<InstanceType<YouTubeApi["Player"]> | null>(null);
  const isReady = useRef(false);
  const hasPlayed = useRef(false);
  const latest = useRef(handlers);
  useEffect(() => {
    latest.current = handlers;
  });

  const isGone = useRef(false);
  useEffect(() => {
    isGone.current = false;
    return () => {
      isGone.current = true;
      isReady.current = false;
      player.current = null; // React removes the frame, and the video with it.
    };
  }, []);

  useEffect(() => {
    /** YouTube's script finds the player through the frame's address, so that comes first. */
    const connect = async () => {
      let api: YouTubeApi;
      try {
        api = await loadYouTubeApi();
      } catch {
        if (!isGone.current) latest.current.onSilent();
        return;
      }
      if (isGone.current || player.current || !frame.current) return;
      player.current = new api.Player(frame.current, {
        events: {
          onReady: () => {
            isReady.current = true;
          },
          onStateChange: ({ data }) => {
            if (data === PLAYING) {
              hasPlayed.current = true;
              latest.current.onPlaying();
            } else if (data === ENDED && hasPlayed.current) {
              hasPlayed.current = false;
              latest.current.onEnded();
            }
          },
          onError: ({ data }) => latest.current.onFailed(data !== NO_REFERRER),
          onAutoplayBlocked: () => latest.current.onBlocked(),
        },
      });
    };
    const start = () => {
      box.current?.scrollIntoView({ block: "center" });
      hasPlayed.current = false;
      if (player.current && isReady.current) {
        player.current.loadVideoById(videoId);
      } else if (frame.current) {
        frame.current.src = embedUrl(videoId, { isScripted: true });
        void connect();
      }
    };
    const startWhenSeen = () => {
      if (document.hidden) return;
      document.removeEventListener("visibilitychange", startWhenSeen);
      start();
    };
    document.addEventListener("visibilitychange", startWhenSeen);
    startWhenSeen();
    return () => document.removeEventListener("visibilitychange", startWhenSeen);
  }, [videoId, turn]);

  return (
    <div ref={box}>
      <iframe
        ref={frame}
        title={`YouTube player: ${title}`}
        allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
        allowFullScreen
        // YouTube refuses to play when it cannot see which site embeds it.
        referrerPolicy="strict-origin-when-cross-origin"
        className="aspect-video min-h-[200px] w-full rounded-2xl border border-line bg-surface"
      />
    </div>
  );
}
