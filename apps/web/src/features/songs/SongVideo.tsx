import { useQuery } from "@tanstack/react-query";
import { type ReactNode, useEffect, useRef, useState } from "react";

import { apiGet, apiPost, type SongVideosResponse } from "../../api/client";
import { Icon } from "../../components/Icon";
import { useSession } from "../account/session";
import { usePlayer } from "../player/context";
import { formatDuration } from "./format";

type Unavailable = Extract<SongVideosResponse, { kind: "unavailable" }>["reason"];

const MESSAGES: Record<Unavailable, string> = {
  not_found: "We found no video of this song on YouTube.",
  quota_used_up: "All of today’s YouTube searches are used up. Songs that were played before still work.",
  provider_down: "YouTube is not answering right now. Try again in a moment.",
  not_configured: "Playing songs from YouTube is not set up on this server.",
};

function embedUrl(videoId: string): string {
  const params = new URLSearchParams({ autoplay: "1", playsinline: "1", rel: "0" });
  return `https://www.youtube-nocookie.com/embed/${encodeURIComponent(videoId)}?${params}`;
}

function External({ href, children }: { href: string; children: ReactNode }) {
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="text-tide underline">
      {children}
    </a>
  );
}

/**
 * Plays a song in YouTube's own player (ADR-012). YouTube's rules: the player stays visible and
 * unchanged, so it lives on this page only and never in our player bar. Nothing is loaded from
 * YouTube before the button is pressed.
 */
export function SongVideo({ mbid, title }: { mbid: string; title: string }) {
  const [isOpen, setIsOpen] = useState(false);
  const [chosenId, setChosenId] = useState<string | null>(null);
  const [loadedId, setLoadedId] = useState<string | null>(null);
  const player = usePlayer();
  const isMusicOn = player.phase === "playing" || player.phase === "loading";
  const videos = useQuery({
    queryKey: ["songs", "videos", mbid],
    queryFn: ({ signal }) =>
      apiGet<SongVideosResponse>(`/songs/${encodeURIComponent(mbid)}/videos`, { signal }),
    enabled: isOpen,
    retry: false,
    staleTime: ({ state }) => (state.data?.kind === "videos" ? Infinity : 0),
  });

  // One sound at a time: starting a track in the player bar closes the video.
  const wasMusicOn = useRef(isMusicOn);
  useEffect(() => {
    if (isMusicOn && !wasMusicOn.current) setIsOpen(false);
    wasMusicOn.current = isMusicOn;
  }, [isMusicOn]);

  const frame = useRef<HTMLIFrameElement>(null);
  const items = videos.data?.kind === "videos" ? videos.data.items : [];
  const current = isOpen ? (items.find((item) => item.video_id === chosenId) ?? items[0]) : undefined;
  const currentId = current?.video_id;
  useEffect(() => {
    // YouTube allows autoplay only while most of the player is on screen.
    if (currentId) frame.current?.scrollIntoView({ block: "center" });
  }, [currentId]);

  const session = useSession();
  const isListening = currentId !== undefined && session.status === "signed-in";
  useEffect(() => {
    // Once per opening, whichever video is chosen. Not being remembered must not stop the song.
    if (isListening) apiPost("/plays", { song_mbid: mbid }).catch(() => undefined);
  }, [isListening, mbid]);

  function open() {
    if (isMusicOn) player.toggle();
    if (isOpen) void videos.refetch();
    setLoadedId(null);
    setIsOpen(true);
  }

  let problem: string | null = null;
  if (isOpen && !videos.isFetching) {
    if (videos.data?.kind === "unavailable") problem = MESSAGES[videos.data.reason];
    else if (videos.error) problem = "MoodMusic could not look for this song. Try again in a moment.";
  }

  return (
    <section aria-labelledby="listen-heading" className="flex flex-col gap-3">
      <h2 id="listen-heading" className="font-display text-2xl font-semibold">
        Listen
      </h2>
      {current ? (
        <>
          <iframe
            ref={frame}
            key={current.video_id}
            src={embedUrl(current.video_id)}
            title={`YouTube player: ${current.title}`}
            onLoad={() => setLoadedId(current.video_id)}
            allow="autoplay; encrypted-media; fullscreen; picture-in-picture"
            allowFullScreen
            // YouTube refuses to play when it cannot see which site embeds it.
            referrerPolicy="strict-origin-when-cross-origin"
            className="aspect-video min-h-[200px] w-full rounded-2xl border border-line bg-surface"
          />
          <p className="text-sm break-words text-fg-muted">
            <bdi>{current.title}</bdi> · <bdi>{current.channel}</bdi> ·{" "}
            <External href={`https://www.youtube.com/watch?v=${encodeURIComponent(current.video_id)}`}>
              Watch on YouTube
            </External>
          </p>
          {items.length > 1 && (
            <details>
              <summary className="flex min-h-11 w-fit cursor-pointer items-center text-sm text-tide underline">
                Not the right song? Other videos from YouTube
              </summary>
              <ul className="flex flex-col">
                {items
                  .filter((item) => item !== current)
                  .map((item) => (
                    <li key={item.video_id} className="border-t border-line">
                      <button
                        type="button"
                        onClick={() => setChosenId(item.video_id)}
                        className="flex min-h-11 w-full items-center gap-3 py-2 text-left transition-colors hover:bg-surface"
                      >
                        <Icon name="play" className="size-4 shrink-0" />
                        <span className="min-w-0 flex-1 break-words">
                          <bdi>{item.title}</bdi>
                          <span className="block text-sm text-fg-muted">
                            <bdi>{item.channel}</bdi>
                          </span>
                        </span>
                        {item.duration_ms !== null && (
                          <span className="font-mono text-sm text-fg-muted">{formatDuration(item.duration_ms)}</span>
                        )}
                      </button>
                    </li>
                  ))}
              </ul>
            </details>
          )}
        </>
      ) : (
        <button
          type="button"
          onClick={open}
          disabled={isOpen && videos.isFetching}
          className="flex min-h-11 w-fit items-center gap-2 rounded-xl bg-ember px-5 font-medium text-ink transition-opacity hover:opacity-90 disabled:opacity-60"
        >
          <Icon name="play" className="size-5" />
          Play {title} with YouTube
        </button>
      )}
      <p role="status" className="text-sm text-fg-muted empty:hidden">
        {isOpen && videos.isFetching && "Looking for the song on YouTube."}
        {/* Next to the player, because YouTube allows nothing in front of it. */}
        {currentId && loadedId !== currentId && "YouTube’s player is loading. This can take a few seconds."}
      </p>
      {problem && (
        <p role="alert" className="text-ember">
          {problem}
        </p>
      )}
      <p className="max-w-prose text-sm text-fg-muted">
        This loads YouTube&rsquo;s own player, which can show ads. YouTube then sees your IP address. The{" "}
        <External href="https://www.youtube.com/t/terms">YouTube Terms of Service</External> and{" "}
        <External href="https://policies.google.com/privacy">Google Privacy Policy</External> apply. The song
        stops when you leave this page.
      </p>
    </section>
  );
}
