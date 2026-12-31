import { useState } from "react";
import { Link, useNavigate } from "react-router";

import { QUIET_BUTTON } from "../../components/ConfirmDelete";
import { SongProblem } from "../songs/SongProblem";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { useCreatePlaylist, usePlaylists } from "./api";
import { PlaylistForm } from "./PlaylistForm";
import { countTracks } from "./words";

export function PlaylistsPage() {
  useDocumentTitle("Playlists");
  return (
    <>
      <NewPlaylist />
      <Playlists />
    </>
  );
}

function NewPlaylist() {
  const [isOpen, setIsOpen] = useState(false);
  const creating = useCreatePlaylist();
  const navigate = useNavigate();
  if (!isOpen) {
    return (
      <button type="button" onClick={() => setIsOpen(true)} className={QUIET_BUTTON}>
        New playlist
      </button>
    );
  }
  return (
    <PlaylistForm
      label="New playlist"
      submitLabel="Create playlist"
      isBusy={creating.isPending}
      error={creating.error}
      onSubmit={(details) =>
        creating.mutate({ ...details, track_ids: [] }, { onSuccess: ({ id }) => void navigate(`/library/playlists/${id}`) })
      }
    >
      <button type="button" onClick={() => setIsOpen(false)} className={QUIET_BUTTON}>
        Cancel
      </button>
    </PlaylistForm>
  );
}

function Playlists() {
  const playlists = usePlaylists();
  if (playlists.isPending) {
    return (
      <p role="status" className="text-fg-muted">
        Loading your playlists.
      </p>
    );
  }
  if (playlists.isError) return <SongProblem error={playlists.error} onRetry={() => void playlists.refetch()} />;
  if (playlists.data.items.length === 0) return <p role="status">You have no playlists yet.</p>;
  return (
    <ul aria-label="Your playlists" className="divide-y divide-line border-y border-line">
      {playlists.data.items.map(({ id, name, description, track_count }) => (
        <li key={id} className="flex flex-col py-2">
          <Link
            to={`/library/playlists/${id}`}
            className="flex min-h-11 items-center font-medium break-words hover:underline"
          >
            <bdi className="min-w-0">{name}</bdi>
          </Link>
          <span className="text-sm text-fg-muted">{countTracks(track_count)}</span>
          {description && <span className="text-sm break-words text-fg-muted">{description}</span>}
        </li>
      ))}
    </ul>
  );
}
