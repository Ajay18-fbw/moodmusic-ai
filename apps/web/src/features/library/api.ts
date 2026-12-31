import { type QueryClient, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  type AddedTracks,
  apiGet,
  apiPatch,
  apiPost,
  apiSend,
  type Marks,
  type NewPlaylist,
  type Playlist,
  type PlaylistChange,
  type PlaylistList,
  type PlaylistSummary,
  type Track,
} from "../../api/client";
import { useSession } from "../account/session";

const MARKS = ["marks"];
const PLAYLISTS = ["playlists"];

/** Changes under one key are sent one after the other, so the last click wins. */
const inOrder = (key: readonly string[]) => ({ mutationKey: key, scope: { id: key.join("/") } });

/** Not while more changes are waiting: an answer from before them would undo what is shown. */
function reloadAfterLast(queryClient: QueryClient, key: readonly string[]) {
  if (queryClient.isMutating({ mutationKey: key }) > 1) return undefined;
  return queryClient.invalidateQueries({ queryKey: key });
}

// ------------------------------------------------------------------ marks
export type Mark = keyof Marks;

export const MARKED_PATHS: Record<Mark, { path: string; params: Record<string, string> }> = {
  saved: { path: "/me/library/tracks", params: {} },
  liked: { path: "/me/ratings", params: { rating: "like" } },
  disliked: { path: "/me/ratings", params: { rating: "dislike" } },
};

export function useMarks() {
  const isSignedIn = useSession().status === "signed-in";
  return useQuery({
    queryKey: MARKS,
    queryFn: ({ signal }) => apiGet<Marks>("/me/marks", { signal }),
    enabled: isSignedIn,
    staleTime: 5 * 60_000,
  });
}

interface MarkChange {
  mark: Mark;
  on: boolean;
}

function withChange(marks: Marks, id: string, { mark, on }: MarkChange): Marks {
  const without = (ids: string[]) => ids.filter((other) => other !== id);
  const changed = { ...marks, [mark]: on ? [id, ...without(marks[mark])] : without(marks[mark]) };
  // A track is liked or not for you, never both.
  if (on && mark === "liked") changed.disliked = without(marks.disliked);
  if (on && mark === "disliked") changed.liked = without(marks.liked);
  return changed;
}

/** Shows the change at once, and takes it back if the server refuses it. */
export function useMarkTrack(id: string) {
  const queryClient = useQueryClient();
  return useMutation({
    ...inOrder(MARKS),
    mutationFn: ({ mark, on }: MarkChange) => {
      const path = `${mark === "saved" ? "/me/library/tracks" : "/me/ratings"}/${id}`;
      if (!on) return apiSend("DELETE", path);
      return apiSend("PUT", path, mark === "saved" ? undefined : { rating: mark === "liked" ? "like" : "dislike" });
    },
    onMutate: async (change) => {
      await queryClient.cancelQueries({ queryKey: MARKS });
      queryClient.setQueryData<Marks>(MARKS, (marks) => marks && withChange(marks, id, change));
    },
    onSettled: async () => {
      // The open list keeps its rows, so that a slip can be undone there. The next visit reloads it.
      for (const { path } of Object.values(MARKED_PATHS)) {
        void queryClient.invalidateQueries({ queryKey: ["tracks", path], refetchType: "none" });
      }
      await reloadAfterLast(queryClient, MARKS);
    },
  });
}

// ------------------------------------------------------------------ playlists
export function usePlaylists() {
  return useQuery({
    queryKey: PLAYLISTS,
    queryFn: ({ signal }) => apiGet<PlaylistList>("/playlists", { signal }),
  });
}

export function usePlaylist(id: string) {
  return useQuery({
    queryKey: [...PLAYLISTS, id],
    queryFn: ({ signal }) => apiGet<Playlist>(`/playlists/${encodeURIComponent(id)}`, { signal }),
  });
}

function usePlaylistMutation<Input, Output>(mutationFn: (input: Input) => Promise<Output>) {
  const queryClient = useQueryClient();
  return useMutation({
    ...inOrder(PLAYLISTS),
    mutationFn,
    onSettled: () => reloadAfterLast(queryClient, PLAYLISTS),
  });
}

export const useCreatePlaylist = () =>
  usePlaylistMutation((body: NewPlaylist) => apiPost<PlaylistSummary>("/playlists", body));

export const useAddToPlaylist = () =>
  usePlaylistMutation(({ playlistId, trackId }: { playlistId: string; trackId: string }) =>
    apiPost<AddedTracks>(`/playlists/${playlistId}/tracks`, { track_ids: [trackId] }),
  );

export const useChangePlaylist = (id: string) =>
  usePlaylistMutation((body: PlaylistChange) => apiPatch<PlaylistSummary>(`/playlists/${id}`, body));

export function useDeletePlaylist(id: string) {
  const queryClient = useQueryClient();
  return useMutation<void, Error, void>({
    ...inOrder(PLAYLISTS),
    mutationFn: () => apiSend("DELETE", `/playlists/${id}`),
    // Only the list: the deleted playlist itself is still on the page for a moment.
    onSuccess: () => queryClient.invalidateQueries({ queryKey: PLAYLISTS, exact: true }),
  });
}

/** Both changes show the new list at once. If the server refuses, the real one is loaded. */
function useTrackListMutation<Input extends { tracks: Track[] }>(id: string, send: (input: Input) => Promise<void>) {
  const queryClient = useQueryClient();
  return useMutation({
    ...inOrder(PLAYLISTS),
    mutationFn: send,
    onMutate: async ({ tracks }) => {
      await queryClient.cancelQueries({ queryKey: PLAYLISTS });
      queryClient.setQueryData<Playlist>([...PLAYLISTS, id], (playlist) =>
        playlist && { ...playlist, tracks, track_count: tracks.length + playlist.missing_count },
      );
    },
    onSettled: () => reloadAfterLast(queryClient, PLAYLISTS),
  });
}

export const useSortPlaylist = (id: string) =>
  useTrackListMutation(id, ({ tracks }: { tracks: Track[] }) =>
    apiSend("PUT", `/playlists/${id}/tracks/order`, { track_ids: tracks.map((track) => track.id) }),
  );

export const useRemoveFromPlaylist = (id: string) =>
  useTrackListMutation(id, ({ trackId }: { trackId: string; tracks: Track[] }) =>
    apiSend("DELETE", `/playlists/${id}/tracks/${trackId}`),
  );
