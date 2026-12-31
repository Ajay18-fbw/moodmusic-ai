import { type FormEvent, useState } from "react";

import type { Track } from "../../api/client";
import { QUIET_BUTTON } from "../../components/ConfirmDelete";
import { fieldErrors, FormError, formMessage, TextField } from "../account/FormParts";
import { useAddToPlaylist, useCreatePlaylist, usePlaylists } from "./api";

/** Puts one track in a playlist of the user, or in a new one. */
export function PlaylistPicker({ track }: { track: Track }) {
  const playlists = usePlaylists();
  const adding = useAddToPlaylist();
  const creating = useCreatePlaylist();
  const [name, setName] = useState("");
  const [result, setResult] = useState("");
  const isBusy = adding.isPending || creating.isPending;
  const error = adding.error ?? creating.error ?? playlists.error;

  function start() {
    setResult("");
    adding.reset();
    creating.reset();
  }

  function add(playlistId: string, playlistName: string) {
    if (isBusy) return;
    start();
    adding.mutate(
      { playlistId, trackId: track.id },
      { onSuccess: ({ added }) => setResult(`${added ? "Added to" : "Already in"} ${playlistName}.`) },
    );
  }

  function create(event: FormEvent) {
    event.preventDefault();
    if (isBusy) return;
    start();
    creating.mutate(
      { name, track_ids: [track.id] },
      {
        onSuccess: (playlist) => {
          setName("");
          setResult(`Added to ${playlist.name}.`);
        },
      },
    );
  }

  return (
    <div
      role="group"
      aria-label={`Add ${track.title} to a playlist`}
      className="flex w-full flex-col gap-4 rounded-2xl border border-line bg-surface p-4"
    >
      {playlists.isPending && <p className="text-fg-muted">Loading your playlists.</p>}
      {playlists.data && playlists.data.items.length > 0 && (
        <ul className="flex max-h-60 flex-wrap gap-2 overflow-y-auto">
          {playlists.data.items.map((playlist) => (
            <li key={playlist.id} className="max-w-full">
              <button
                type="button"
                aria-disabled={isBusy}
                onClick={() => add(playlist.id, playlist.name)}
                className={`max-w-full py-2 text-left break-words ${QUIET_BUTTON}`}
              >
                {playlist.name}
              </button>
            </li>
          ))}
        </ul>
      )}
      <form onSubmit={create} className="max-w-md">
        <TextField
          label="New playlist"
          required
          maxLength={100}
          value={name}
          onChange={(event) => setName(event.target.value)}
          error={fieldErrors(creating.error).name}
        >
          <button type="submit" aria-disabled={isBusy} className={QUIET_BUTTON}>
            Create
          </button>
        </TextField>
      </form>
      <p role="status" className="text-sm break-words text-tide empty:hidden">
        {result}
      </p>
      <FormError>{error && formMessage(error)}</FormError>
    </div>
  );
}
