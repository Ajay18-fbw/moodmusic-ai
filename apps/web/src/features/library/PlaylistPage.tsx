import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { ApiError, type Playlist, type Track } from "../../api/client";
import { ConfirmDelete, QUIET_BUTTON } from "../../components/ConfirmDelete";
import { Icon } from "../../components/Icon";
import { RowButton } from "../../components/RowButton";
import { artistNames } from "../music/Credit";
import { TrackRow } from "../music/TrackList";
import { usePlayer } from "../player/context";
import { SongProblem } from "../songs/SongProblem";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { useChangePlaylist, useDeletePlaylist, usePlaylist, useRemoveFromPlaylist, useSortPlaylist } from "./api";
import { OnlySignedIn } from "./LibraryLayout";
import { PlaylistForm } from "./PlaylistForm";
import { countTracks } from "./words";

const HEADING = "font-display text-4xl font-semibold tracking-tight break-words outline-none";

export function PlaylistPage() {
  const { id = "" } = useParams();
  return (
    <div className="flex flex-col gap-6">
      <Link to="/library/playlists" className="flex min-h-11 w-fit items-center text-sm text-tide underline">
        Playlists
      </Link>
      <OnlySignedIn>
        <LoadedPlaylist key={id} id={id} />
      </OnlySignedIn>
    </div>
  );
}

function LoadedPlaylist({ id }: { id: string }) {
  const query = usePlaylist(id);
  useDocumentTitle(query.data?.name ?? "Playlist");
  // 422 means the address does not hold a valid ID.
  if (query.error instanceof ApiError && [404, 422].includes(query.error.status)) {
    return (
      <>
        <h1 className={HEADING}>This playlist is not here</h1>
        <p className="text-fg-muted">It may have been deleted, or the address is wrong.</p>
      </>
    );
  }
  if (query.data) {
    return (
      <>
        <Details playlist={query.data} />
        <Tracks playlist={query.data} />
        <Deletion id={id} />
      </>
    );
  }
  if (query.isError) {
    return (
      <>
        <h1 className={HEADING}>Playlist</h1>
        <SongProblem error={query.error} onRetry={() => void query.refetch()} />
      </>
    );
  }
  return (
    <p role="status" className="text-fg-muted">
      Loading.
    </p>
  );
}

function Details({ playlist }: { playlist: Playlist }) {
  const { id, name, description, track_count, missing_count } = playlist;
  const [isEditing, setIsEditing] = useState<boolean | null>(null); // null: not opened yet
  const changing = useChangePlaylist(id);

  if (isEditing) {
    return (
      <>
        <h1 className={HEADING}>{name}</h1>
        <PlaylistForm
          label="Edit playlist"
          submitLabel="Save"
          initial={{ name, description: description ?? "" }}
          isBusy={changing.isPending}
          error={changing.error}
          onSubmit={(details) => changing.mutate(details, { onSuccess: () => setIsEditing(false) })}
        >
          <button
            type="button"
            onClick={() => {
              changing.reset();
              setIsEditing(false);
            }}
            className={QUIET_BUTTON}
          >
            Cancel
          </button>
        </PlaylistForm>
      </>
    );
  }
  return (
    <header className="flex flex-col gap-3">
      <h1 className={HEADING}>
        <bdi>{name}</bdi>
      </h1>
      {description && <p className="max-w-prose break-words whitespace-pre-line">{description}</p>}
      <p className="text-sm text-fg-muted">{countTracks(track_count)} · Only you can see this playlist</p>
      {missing_count > 0 && (
        <p className="text-sm text-fg-muted">
          {countTracks(missing_count)} not shown, because {missing_count === 1 ? "it has" : "they have"} left the
          catalogue.
        </p>
      )}
      <button
        type="button"
        ref={isEditing === false ? takeFocus : null}
        onClick={() => setIsEditing(true)}
        className={QUIET_BUTTON}
      >
        Rename or describe
      </button>
    </header>
  );
}

/** For a part that replaces the one that had the focus. */
function takeFocus(element: HTMLElement | null) {
  element?.focus();
}

function Tracks({ playlist: { id, tracks, missing_count } }: { playlist: Playlist }) {
  const player = usePlayer();
  const sorting = useSortPlaylist(id);
  const removing = useRemoveFromPlaylist(id);
  const [news, setNews] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const moved = useRef<{ id: string; by: -1 | 1 } | null>(null);
  const playable = tracks.filter((track) => track.playable);

  // A moved row loses the focus, and at the end of the list its button is switched off.
  useEffect(() => {
    if (!moved.current) return;
    const { id: trackId, by } = moved.current;
    moved.current = null;
    const button = (direction: -1 | 1) =>
      list.current?.querySelector<HTMLButtonElement>(`[data-move="${trackId}/${direction}"]:enabled`);
    (button(by) ?? button(by === 1 ? -1 : 1))?.focus();
  }, [tracks]);

  function move(track: Track, from: number, by: -1 | 1) {
    const sorted = tracks.toSpliced(from, 1).toSpliced(from + by, 0, track);
    moved.current = { id: track.id, by };
    setNews(`${track.title} is now number ${from + by + 1} of ${tracks.length}.`);
    removing.reset();
    sorting.mutate({ tracks: sorted });
  }

  function remove(track: Track) {
    setNews(`${track.title} was removed.`);
    sorting.reset();
    removing.mutate({ trackId: track.id, tracks: tracks.filter((other) => other !== track) });
    list.current?.focus();
  }

  const hasFailed = sorting.isError || removing.isError;
  return (
    <section aria-label="Tracks" className="flex flex-col gap-3">
      <p role="status" className="sr-only">
        {hasFailed ? "" : news}
      </p>
      {hasFailed && (
        <p role="alert" className="text-sm text-ember">
          That change was not saved. The list shows what is stored. Try again.
        </p>
      )}
      <div ref={list} tabIndex={-1} className="flex flex-col gap-3 outline-none">
        {tracks.length === 0 ? (
          missing_count === 0 && (
            <p>
              This playlist is empty.{" "}
              <Link to="/discover/music" className="text-tide underline">
                Find music to play
              </Link>{" "}
              and add it from there.
            </p>
          )
        ) : (
          <>
            <button
              type="button"
              onClick={() => player.play(playable)}
              disabled={playable.length === 0}
              className="flex min-h-11 w-fit items-center gap-2 rounded-xl bg-ember px-4 font-medium text-ink transition-opacity hover:opacity-90 disabled:opacity-40"
            >
              <Icon name="play" />
              Play all
            </button>
            <ol className="divide-y divide-line border-y border-line">
              {tracks.map((track, index) => {
                const name = `${track.title} by ${artistNames(track)}`;
                return (
                  <TrackRow
                    key={track.id}
                    track={track}
                    onPlay={() => player.play(playable, playable.indexOf(track))}
                    actions={
                      <div className="flex">
                        <RowButton
                          icon="up"
                          label={`Move ${name} up`}
                          data-move={`${track.id}/-1`}
                          disabled={index === 0}
                          onClick={() => move(track, index, -1)}
                        />
                        <RowButton
                          icon="down"
                          label={`Move ${name} down`}
                          data-move={`${track.id}/1`}
                          disabled={index === tracks.length - 1}
                          onClick={() => move(track, index, 1)}
                        />
                        <RowButton
                          icon="remove"
                          label={`Remove ${name} from the playlist`}
                          onClick={() => remove(track)}
                        />
                      </div>
                    }
                  />
                );
              })}
            </ol>
          </>
        )}
      </div>
    </section>
  );
}

function Deletion({ id }: { id: string }) {
  const navigate = useNavigate();
  const deletion = useDeletePlaylist(id);
  useEffect(() => {
    if (deletion.isSuccess) void navigate("/library/playlists", { replace: true });
  }, [deletion.isSuccess, navigate]);
  return (
    <ConfirmDelete
      label="Delete playlist"
      confirm="Delete it"
      warning="This deletes the playlist for good. The tracks stay in the catalogue."
      failure="The playlist was not deleted. Try again."
      deletion={deletion}
    />
  );
}
