import { type ReactNode, useState } from "react";
import { Link } from "react-router";

import type { Track } from "../../api/client";
import { Icon } from "../../components/Icon";
import { RowButton } from "../../components/RowButton";
import { LikeButton, SaveButton } from "../library/TrackActions";
import { PlaylistPicker } from "../library/PlaylistPicker";
import { useSession } from "../account/session";
import { usePlayer } from "../player/context";
import { formatDuration } from "../songs/format";
import { SongProblem } from "../songs/SongProblem";
import type { useTracks } from "./api";
import { Artwork } from "./Artwork";
import { ArtistLinks, artistNames, Credit } from "./Credit";

interface TrackRowProps {
  track: Track;
  onPlay: () => void;
  /** In place of the usual buttons. */
  actions?: ReactNode;
}

export function TrackRow({ track, onPlay, actions }: TrackRowProps) {
  const player = usePlayer();
  const isCurrent = player.current?.track.id === track.id;
  const isPlaying = isCurrent && player.phase === "playing";
  const name = `${track.title} by ${artistNames(track)}`;
  return (
    <li className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1 py-3">
      <div className="flex min-w-0 basis-60 grow items-center gap-3">
      <button
        type="button"
        onClick={isCurrent ? player.toggle : onPlay}
        disabled={!track.playable}
        aria-label={`${isPlaying ? "Pause" : "Play"} ${name}`}
        className={[
          "grid size-11 shrink-0 place-items-center rounded-full border transition-colors disabled:opacity-40",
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
        {!track.playable && <span className="text-sm text-fg-muted">Can no longer be played here</span>}
      </div>
      <span className="hidden font-mono text-sm text-fg-muted sm:block">{formatDuration(track.duration_ms)}</span>
      </div>
      {actions ?? <UsualActions track={track} name={name} />}
    </li>
  );
}

function UsualActions({ track, name }: { track: Track; name: string }) {
  const player = usePlayer();
  const isSignedIn = useSession().status === "signed-in";
  const [isPicking, setIsPicking] = useState(false);
  return (
    <>
      <div className="flex">
        <LikeButton track={track} />
        <SaveButton track={track} />
        {isSignedIn && (
          <RowButton
            icon="playlist"
            label={`Add ${name} to a playlist`}
            aria-expanded={isPicking}
            onClick={() => setIsPicking(!isPicking)}
          />
        )}
        <RowButton
          icon="add"
          label={`Add ${name} to the queue`}
          disabled={!track.playable}
          onClick={() => player.add(track)}
        />
      </div>
      {isPicking && isSignedIn && <PlaylistPicker track={track} />}
    </>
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

  const playable = tracks.filter((track) => track.playable);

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
  if (tracks.length === 0 && !query.hasNextPage) return <div role="status">{empty}</div>;

  return (
    <section aria-label={label} className="flex flex-col gap-3">
      <button
        type="button"
        onClick={() => player.play(playable)}
        disabled={playable.length === 0}
        className="flex min-h-11 w-fit items-center gap-2 rounded-xl bg-ember px-4 font-medium text-ink transition-opacity hover:opacity-90 disabled:opacity-40"
      >
        <Icon name="play" />
        Play all
      </button>
      <ul className="divide-y divide-line border-y border-line">
        {tracks.map((track) => (
          <TrackRow key={track.id} track={track} onPlay={() => player.play(playable, playable.indexOf(track))} />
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
