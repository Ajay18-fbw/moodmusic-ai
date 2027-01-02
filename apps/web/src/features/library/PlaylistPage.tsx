import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";

import { ApiError, type LibraryItem, type Playlist } from "../../api/client";
import { ConfirmDelete, QUIET_BUTTON } from "../../components/ConfirmDelete";
import { RowButton } from "../../components/RowButton";
import { ItemRows } from "../music/TrackList";
import { SongProblem } from "../songs/SongProblem";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { useChangePlaylist, useDeletePlaylist, useForgetPlaylistOnLeave, usePlaylist, useRemoveFromPlaylist, useSortPlaylist } from "./api";
import { itemName, itemPath, type Keepable } from "./item";
import { OnlySignedIn } from "./LibraryLayout";
import { PlaylistForm } from "./PlaylistForm";
import { PlaylistPlayer } from "./PlaylistPlayer";
import { usePlaylistRun } from "./usePlaylistRun";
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
  const { id, name, description, item_count, missing_count } = playlist;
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
      <p className="text-sm text-fg-muted">{countTracks(item_count)} · Only you can see this playlist</p>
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

function Tracks({ playlist: { id, items, missing_count } }: { playlist: Playlist }) {
  const sorting = useSortPlaylist(id);
  const removing = useRemoveFromPlaylist(id);
  const [news, setNews] = useState("");
  const list = useRef<HTMLDivElement>(null);
  const moved = useRef<{ path: string; by: -1 | 1 } | null>(null);

  // A moved row loses the focus, and at the end of the list its button is switched off.
  useEffect(() => {
    if (!moved.current) return;
    const { path, by } = moved.current;
    moved.current = null;
    const button = (direction: -1 | 1) =>
      list.current?.querySelector<HTMLButtonElement>(`[data-move="${path}/${direction}"]:enabled`);
    (button(by) ?? button(by === 1 ? -1 : 1))?.focus();
  }, [items]);

  function move(item: Keepable, from: number, by: -1 | 1) {
    const sorted: LibraryItem[] = [...items];
    sorted.splice(from + by, 0, ...sorted.splice(from, 1));
    moved.current = { path: itemPath(item), by };
    setNews(`${item.title} is now number ${from + by + 1} of ${items.length}.`);
    removing.reset();
    sorting.mutate({ items: sorted });
  }

  function remove(item: Keepable, index: number) {
    setNews(`${item.title} was removed.`);
    sorting.reset();
    removing.mutate({ item, items: items.filter((_, other) => other !== index) });
    list.current?.focus();
  }

  // Without songs, our own player is enough. It also goes on when the page is left.
  const run = usePlaylistRun(items);
  const needsYouTube = items.some(({ song }) => song);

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
      {(needsYouTube || run.turn) && <PlaylistPlayer run={run} />}
      <div ref={list} tabIndex={-1} className="flex flex-col gap-3 outline-none">
        {items.length === 0 ? (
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
          <ItemRows
            items={items}
            isOrdered
            onPlayFrom={needsYouTube ? run.start : undefined}
            currentSong={run.turn?.song?.mbid}
            actions={(item, index) => (
              <div className="flex">
                <RowButton
                  icon="up"
                  label={`Move ${itemName(item)} up`}
                  data-move={`${itemPath(item)}/-1`}
                  disabled={index === 0}
                  onClick={() => move(item, index, -1)}
                />
                <RowButton
                  icon="down"
                  label={`Move ${itemName(item)} down`}
                  data-move={`${itemPath(item)}/1`}
                  disabled={index === items.length - 1}
                  onClick={() => move(item, index, 1)}
                />
                <RowButton
                  icon="remove"
                  label={`Remove ${itemName(item)} from the playlist`}
                  onClick={() => remove(item, index)}
                />
              </div>
            )}
          />
        )}
      </div>
    </section>
  );
}

function Deletion({ id }: { id: string }) {
  const navigate = useNavigate();
  const deletion = useDeletePlaylist(id);
  useForgetPlaylistOnLeave(id, deletion.isSuccess);
  useEffect(() => {
    if (deletion.isSuccess) void navigate("/library/playlists", { replace: true });
  }, [deletion.isSuccess, navigate]);
  return (
    <ConfirmDelete
      label="Delete playlist"
      confirm="Delete it"
      warning="This deletes the playlist for good. What is in it stays available."
      failure="The playlist was not deleted. Try again."
      deletion={deletion}
    />
  );
}
