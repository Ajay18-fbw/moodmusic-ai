import { useEffect, useRef, useState } from "react";

import { apiPost, type LibraryItem } from "../../api/client";
import { QUIET_BUTTON } from "../../components/ConfirmDelete";
import { useSongVideos } from "../songs/useSongVideos";
import { External, YouTubeNotice } from "../songs/YouTubeNotice";
import { YouTubePlayer } from "../songs/YouTubePlayer";
import type { PlaylistRun } from "./usePlaylistRun";

/** What plays now, and the buttons to move through the playlist. */
export function PlaylistPlayer({ run }: { run: PlaylistRun }) {
  const { turn, message } = run;
  return (
    <div className="flex flex-col gap-3">
      <p role="status" className="text-sm text-ember empty:hidden">
        {message}
      </p>
      {turn && (
        <section
          aria-label="Playlist player"
          className="flex max-w-3xl flex-col gap-3 rounded-2xl border border-line bg-surface p-4"
        >
          {turn.song ? (
            <SongTurn song={turn.song} number={turn.number} run={run} />
          ) : (
            <p className="text-sm text-fg-muted">This part of the playlist plays in the player at the bottom.</p>
          )}
          <div className="flex flex-wrap gap-2">
            <button type="button" onClick={run.previous} className={QUIET_BUTTON}>
              Previous
            </button>
            <button type="button" onClick={run.next} className={QUIET_BUTTON}>
              Next
            </button>
            <button type="button" onClick={run.stop} className={QUIET_BUTTON}>
              {turn.song ? "Stop" : "Close"}
            </button>
          </div>
        </section>
      )}
      <YouTubeNotice>YouTube&rsquo;s songs stop when you leave this page.</YouTubeNotice>
    </div>
  );
}

interface SongTurnProps {
  song: NonNullable<LibraryItem["song"]>;
  number: number;
  run: PlaylistRun;
}

function SongTurn({ song, number, run }: SongTurnProps) {
  // The last video stays until the next one is known, so that the player is not replaced.
  const videos = useSongVideos(song.mbid, { keepsPrevious: true });
  const [attempt, setAttempt] = useState({ number, index: 0 });
  const [hint, setHint] = useState<{ number: number; text: string } | null>(null);
  const isCurrent = !videos.isPlaceholderData && !videos.isFetching;
  const index = attempt.number === number ? attempt.index : 0;
  const found = videos.data?.kind === "videos" ? videos.data.items : [];
  const video = isCurrent ? found[index] : undefined;
  const [shown, setShown] = useState(video && { video, number });
  if (video && (video !== shown?.video || number !== shown.number)) setShown({ video, number });

  const latest = useRef(run);
  useEffect(() => {
    latest.current = run;
  });
  const hasNoVideo = isCurrent && !video;
  useEffect(() => {
    if (hasNoVideo) latest.current.onSongFailed(song.title);
  }, [hasNoVideo, number, song.title]);

  const loggedTurn = useRef(0);
  function onPlaying() {
    run.onSongPlaying();
    setHint(null);
    if (loggedTurn.current === number) return;
    loggedTurn.current = number;
    // Not being remembered must not stop the song.
    apiPost("/plays", { song_mbid: song.mbid }).catch(() => undefined);
  }

  return (
    <>
      <p className="break-words">
        <bdi className="font-medium">{song.title}</bdi> · <bdi className="text-fg-muted">{song.artist}</bdi>
      </p>
      {shown && (
        <>
          <YouTubePlayer
            videoId={shown.video.video_id}
            title={shown.video.title}
            turn={shown.number}
            onPlaying={onPlaying}
            onEnded={run.next}
            onFailed={(canTryOthers) => setAttempt({ number, index: canTryOthers ? index + 1 : found.length })}
            onBlocked={() => setHint({ number, text: "Your browser wants a press first: press play in the video." })}
            onSilent={() =>
              setHint({ number, text: "YouTube cannot tell us when this song ends. Press Next to go on." })
            }
          />
          <p className="text-sm break-words text-fg-muted">
            <bdi>{shown.video.title}</bdi> · <bdi>{shown.video.channel}</bdi> ·{" "}
            <External href={`https://www.youtube.com/watch?v=${encodeURIComponent(shown.video.video_id)}`}>
              Watch on YouTube
            </External>
          </p>
        </>
      )}
      <p role="status" className="text-sm empty:hidden">
        {!isCurrent ? "Looking for the song on YouTube." : hint?.number === number && hint.text}
      </p>
    </>
  );
}
