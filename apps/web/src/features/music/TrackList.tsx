import type { ReactNode } from "react";
import { Link } from "react-router";

import type { Track } from "../../api/client";
import { Icon } from "../../components/Icon";
import { usePlayer } from "../player/context";
import { formatDuration } from "../songs/format";
import { SongProblem } from "../songs/SongProblem";
import type { useTracks } from "./api";
import { Artwork } from "./Artwork";
import { ArtistLinks, artistNames, Credit } from "./Credit";

function TrackRow({ track, onPlay }: { track: Track; onPlay: () => void }) {
  const player = usePlayer();
  const isCurrent = player.current?.track.id === track.id;
  const isPlaying = isCurrent && player.phase === "playing";
  const name = `${track.title} by ${artistNames(track)}`;
  return (
    <li className="flex items-center gap-3 py-3">
      <button
        type="button"
        onClick={isCurrent ? player.toggle : onPlay}
        aria-label={`${isPlaying ? "Pause" : "Play"} ${name}`}
        className={[
          "grid size-11 shrink-0 place-items-center rounded-full border transition-colors",
          isCurrent ? "border-ember bg-ember text-ink" : "border-fg-muted/60 hover:bg-raised",
        ].join(" ")}
      >
        <Icon name={isPlaying ? "pause" : "play"} />
      </button>
      <Artwork url={track.image_url} className="size-12" />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <Link to={`/tracks/${track.id}`} className="font-medium break-words hover:underline">
          <bdi>{track.title}</bdi>
        </Link>
        <span className="text-sm break-words text-fg-muted">
          <ArtistLinks artists={track.artists} />
        </span>
        <Credit attribution={track.attribution} title={track.title} />
      </div>
      <span className="hidden font-mono text-sm text-fg-muted sm:block">{formatDuration(track.duration_ms)}</span>
      <button
        type="button"
        onClick={() => player.add(track)}
        aria-label={`Add ${name} to the queue`}
        className="grid size-11 shrink-0 place-items-center rounded-full text-fg-muted transition-colors hover:bg-raised hover:text-fg"
      >
        <Icon name="add" />
      </button>
    </li>
  );
}

interface TrackListProps {
  label: string;
  query: ReturnType<typeof useTracks>;
  empty: ReactNode;
}

export function TrackList({ label, query, empty }: TrackListProps) {
  const player = usePlayer();
  const tracks = query.data?.pages.flatMap((page) => page.items) ?? [];

  if (query.isPending) {
    return (
      <p role="status" className="text-fg-muted">
        Loading tracks.
      </p>
    );
  }
  if (query.isError && tracks.length === 0) {
    return <SongProblem error={query.error} onRetry={() => void query.refetch()} />;
  }
  if (tracks.length === 0) return <div role="status">{empty}</div>;

  return (
    <section aria-label={label} className="flex flex-col gap-3">
      <button
        type="button"
        onClick={() => player.play(tracks)}
        className="flex min-h-11 w-fit items-center gap-2 rounded-xl bg-ember px-4 font-medium text-ink transition-opacity hover:opacity-90"
      >
        <Icon name="play" />
        Play all
      </button>
      <ul className="divide-y divide-line border-y border-line">
        {tracks.map((track, index) => (
          <TrackRow key={track.id} track={track} onPlay={() => player.play(tracks, index)} />
        ))}
      </ul>
      {query.isFetchNextPageError && (
        <p role="alert" className="text-sm text-ember">
          The next tracks did not load. Try again.
        </p>
      )}
      {query.hasNextPage && (
        <button
          type="button"
          onClick={() => void query.fetchNextPage()}
          disabled={query.isFetchingNextPage}
          className="min-h-11 w-fit rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised disabled:opacity-60"
        >
          {query.isFetchingNextPage ? "Loading" : "Show more"}
        </button>
      )}
    </section>
  );
}
