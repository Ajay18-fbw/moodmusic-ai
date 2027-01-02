import { type ReactNode, useState } from "react";
import { Link } from "react-router";

import type { LibraryItem, Track } from "../../api/client";
import { Icon } from "../../components/Icon";
import { RowButton } from "../../components/RowButton";
import { LikeButton, SaveButton } from "../library/KeepActions";
import { itemName, type Keepable, songItem, trackItem } from "../library/item";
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
  actions: ReactNode;
}

function TrackRow({ track, onPlay, actions }: TrackRowProps) {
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
      {actions}
    </li>
  );
}

interface SongRowProps {
  song: NonNullable<LibraryItem["song"]>;
  actions: ReactNode;
  /** Only where YouTube's player can open on the same page (ADR-013). */
  onPlay: (() => void) | undefined;
  isCurrent: boolean;
}

function SongRow({ song, actions, onPlay, isCurrent }: SongRowProps) {
  return (
    <li
      aria-current={isCurrent ? "true" : undefined}
      className="flex flex-wrap items-center justify-end gap-x-3 gap-y-1 py-3"
    >
      <div className="flex min-w-0 basis-60 grow items-center gap-3">
        {onPlay ? (
          <button
            type="button"
            onClick={onPlay}
            aria-label={`Play ${itemName(songItem(song))} with YouTube`}
            className={[
              "grid size-11 shrink-0 place-items-center rounded-full border transition-colors",
              isCurrent ? "border-ember bg-ember text-ink" : "border-fg-muted/60 hover:bg-raised",
            ].join(" ")}
          >
            <Icon name="play" />
          </button>
        ) : (
          // Where tracks have their play button.
          <span aria-hidden="true" className="size-11 shrink-0" />
        )}
        <Artwork url={null} className="size-12" />
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          <Link to={`/songs/${song.mbid}`} className="font-medium break-words hover:underline">
            <bdi>{song.title}</bdi>
          </Link>
          <span className="text-sm break-words text-fg-muted">
            <bdi>{song.artist}</bdi>
          </span>
          <span className="text-xs text-fg-muted">
            {onPlay ? "Plays with YouTube" : "Plays with YouTube on its own page"}
          </span>
        </div>
      </div>
      {actions}
    </li>
  );
}

function UsualActions({ item, track }: { item: Keepable; track: Track | null }) {
  const player = usePlayer();
  const isSignedIn = useSession().status === "signed-in";
  const [isPicking, setIsPicking] = useState(false);
  return (
    <>
      <div className="flex">
        <LikeButton item={item} />
        <SaveButton item={item} />
        {isSignedIn && (
          <RowButton
            icon="playlist"
            label={`Add ${itemName(item)} to a playlist`}
            aria-expanded={isPicking}
            onClick={() => setIsPicking(!isPicking)}
          />
        )}
        {track && (
          <RowButton
            icon="add"
            label={`Add ${itemName(item)} to the queue`}
            disabled={!track.playable}
            onClick={() => player.add(track)}
          />
        )}
      </div>
      {isPicking && isSignedIn && <PlaylistPicker item={item} />}
    </>
  );
}

interface ItemRowsProps {
  items: readonly LibraryItem[];
  isOrdered?: boolean;
  /** In place of the usual buttons. */
  actions?: (item: Keepable, index: number) => ReactNode;
  /** Plays everything from this place on, songs too. Without it, songs are left out. */
  onPlayFrom?: ((index: number) => void) | undefined;
  currentSong?: string | undefined;
}

/** Tracks and songs, with a button that plays them. */
export function ItemRows({ items, isOrdered = false, actions, onPlayFrom, currentSong }: ItemRowsProps) {
  const player = usePlayer();
  const playable = items.flatMap(({ track }) => (track?.playable ? [track] : []));
  const hasSongs = items.some(({ song }) => song);
  const List = isOrdered ? "ol" : "ul";
  return (
    <>
      {(playable.length > 0 || !hasSongs || onPlayFrom) && (
        <div className="flex flex-wrap items-center gap-3">
          <button
            type="button"
            onClick={() => (onPlayFrom ? onPlayFrom(0) : player.play(playable))}
            disabled={playable.length === 0 && !onPlayFrom}
            className="flex min-h-11 w-fit items-center gap-2 rounded-xl bg-ember px-4 font-medium text-ink transition-opacity hover:opacity-90 disabled:opacity-40"
          >
            <Icon name="play" />
            Play all
          </button>
          {hasSongs && !onPlayFrom && <span className="text-sm text-fg-muted">Leaves out the songs that need YouTube</span>}
        </div>
      )}
      <List className="divide-y divide-line border-y border-line">
        {items.map(({ track, song }, index) => {
          if (track) {
            const item = trackItem(track);
            return (
              <TrackRow
                key={track.id}
                track={track}
                onPlay={() => (onPlayFrom ? onPlayFrom(index) : player.play(playable, playable.indexOf(track)))}
                actions={actions?.(item, index) ?? <UsualActions item={item} track={track} />}
              />
            );
          }
          if (!song) return null;
          const item = songItem(song);
          return (
            <SongRow
              key={song.mbid}
              song={song}
              onPlay={onPlayFrom && (() => onPlayFrom(index))}
              isCurrent={song.mbid === currentSong}
              actions={actions?.(item, index) ?? <UsualActions item={item} track={null} />}
            />
          );
        })}
      </List>
    </>
  );
}

/** What the list needs of an infinite query, whatever its pages hold. */
interface PagedQuery {
  isPending: boolean;
  error: Error | null;
  refetch: () => unknown;
  hasNextPage: boolean;
  fetchNextPage: () => unknown;
  isFetchingNextPage: boolean;
  isFetchNextPageError: boolean;
}

interface ItemListProps {
  label: string;
  query: PagedQuery;
  items: readonly LibraryItem[];
  empty: ReactNode;
}

/** A list that grows page by page. */
export function ItemList({ label, query, items, empty }: ItemListProps) {
  if (query.isPending) {
    return (
      <p role="status" className="text-fg-muted">
        Loading tracks.
      </p>
    );
  }
  if (query.error && items.length === 0) {
    return <SongProblem error={query.error} onRetry={() => void query.refetch()} />;
  }
  if (items.length === 0 && !query.hasNextPage) return <div role="status">{empty}</div>;

  return (
    <section aria-label={label} className="flex flex-col gap-3">
      <ItemRows items={items} />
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

interface TrackListProps {
  label: string;
  query: ReturnType<typeof useTracks>;
  empty: ReactNode;
}

export function TrackList({ query, ...list }: TrackListProps) {
  const tracks = query.data?.pages.flatMap((page) => page.items) ?? [];
  return <ItemList {...list} query={query} items={tracks.map((track) => ({ track, song: null }))} />;
}
