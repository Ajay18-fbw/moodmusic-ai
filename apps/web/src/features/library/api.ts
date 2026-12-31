import { type QueryClient, useInfiniteQuery, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";

import {
  type AddedItems,
  apiGet,
  apiPatch,
  apiPost,
  apiSend,
  type LibraryItem,
  type LibraryPage,
  type Marks,
  type NewPlaylist,
  type Playlist,
  type PlaylistChange,
  type PlaylistList,
  type PlaylistSummary,
} from "../../api/client";
import { useSession } from "../account/session";
import { type Keepable, itemPath, itemRef, libraryItem } from "./item";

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

const KEPT = ["kept"];
const PAGE_SIZE = 25;
const KEPT_PATHS: Record<Mark, string> = {
  saved: "/me/library?",
  liked: "/me/ratings?rating=like&",
  disliked: "/me/ratings?rating=dislike&",
};

/** The tracks and songs with this mark, the latest first. */
export function useKept(mark: Mark) {
  return useInfiniteQuery({
    queryKey: [...KEPT, mark],
    queryFn: ({ pageParam, signal }) => {
      const cursor = pageParam === null ? "" : `&cursor=${pageParam}`;
      return apiGet<LibraryPage>(`${KEPT_PATHS[mark]}limit=${PAGE_SIZE}${cursor}`, { signal });
    },
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
  });
}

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
  // Something is liked or not for you, never both.
  if (on && mark === "liked") changed.disliked = without(marks.disliked);
  if (on && mark === "disliked") changed.liked = without(marks.liked);
  return changed;
}

/** Shows the change at once, and takes it back if the server refuses it. */
export function useMarkItem(item: Keepable) {
  const queryClient = useQueryClient();
  return useMutation({
    ...inOrder(MARKS),
    mutationFn: ({ mark, on }: MarkChange) => {
      const path = `${mark === "saved" ? "/me/library" : "/me/ratings"}/${itemPath(item)}`;
      if (!on) return apiSend("DELETE", path);
      return apiSend("PUT", path, mark === "saved" ? undefined : { rating: mark === "liked" ? "like" : "dislike" });
    },
    onMutate: async (change) => {
      await queryClient.cancelQueries({ queryKey: MARKS });
      queryClient.setQueryData<Marks>(MARKS, (marks) => marks && withChange(marks, item.id, change));
    },
    onSettled: async () => {
      // The open list keeps its rows, so that a slip can be undone there. The next visit reloads it.
      void queryClient.invalidateQueries({ queryKey: KEPT, refetchType: "none" });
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
  usePlaylistMutation(({ playlistId, item }: { playlistId: string; item: Keepable }) =>
    apiPost<AddedItems>(`/playlists/${playlistId}/items`, { items: [itemRef(item)] }),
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

/** A deleted playlist must not come back from memory, once it is off the page. */
export function useForgetPlaylistOnLeave(id: string, isDeleted: boolean) {
  const queryClient = useQueryClient();
  useEffect(() => {
    if (!isDeleted) return undefined;
    return () => queryClient.removeQueries({ queryKey: [...PLAYLISTS, id] });
  }, [id, isDeleted, queryClient]);
}

/** Both changes show the new list at once. If the server refuses, the real one is loaded. */
function useItemListMutation<Input extends { items: LibraryItem[] }>(id: string, send: (input: Input) => Promise<void>) {
  const queryClient = useQueryClient();
  return useMutation({
    ...inOrder(PLAYLISTS),
    mutationFn: send,
    onMutate: async ({ items }) => {
      await queryClient.cancelQueries({ queryKey: PLAYLISTS });
      queryClient.setQueryData<Playlist>([...PLAYLISTS, id], (playlist) =>
        playlist && { ...playlist, items, item_count: items.length + playlist.missing_count },
      );
    },
    onSettled: () => reloadAfterLast(queryClient, PLAYLISTS),
  });
}

export const useSortPlaylist = (id: string) =>
  useItemListMutation(id, ({ items }: { items: LibraryItem[] }) =>
    apiSend("PUT", `/playlists/${id}/items/order`, {
      items: items.map(libraryItem).filter((item) => item !== null).map(itemRef),
    }),
  );

export const useRemoveFromPlaylist = (id: string) =>
  useItemListMutation(id, ({ item }: { item: Keepable; items: LibraryItem[] }) =>
    apiSend("DELETE", `/playlists/${id}/items/${itemPath(item)}`),
  );
