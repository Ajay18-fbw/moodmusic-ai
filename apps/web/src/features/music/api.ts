import { useInfiniteQuery, useQuery } from "@tanstack/react-query";

import { type Album, apiGet, type Artist, type LabelList, type Track, type TrackPage } from "../../api/client";

const PAGE_SIZE = 25;
const FRESH_FOR_MS = 5 * 60_000;

/** `path` is a catalogue list such as `/browse/tracks`. */
export function useTracks(path: string, params: Record<string, string> = {}) {
  return useInfiniteQuery({
    queryKey: ["tracks", path, params],
    queryFn: ({ pageParam, signal }) => {
      const search = new URLSearchParams({ ...params, limit: String(PAGE_SIZE) });
      if (pageParam !== null) search.set("cursor", pageParam);
      return apiGet<TrackPage>(`${path}?${search}`, { signal });
    },
    initialPageParam: null as string | null,
    getNextPageParam: (page) => page.next_cursor,
    staleTime: FRESH_FOR_MS,
  });
}

function useCatalogueItem<T>(path: string) {
  return useQuery({
    queryKey: ["catalogue", path],
    queryFn: ({ signal }) => apiGet<T>(path, { signal }),
    staleTime: FRESH_FOR_MS,
  });
}

export const useTrack = (id: string) => useCatalogueItem<Track>(`/tracks/${encodeURIComponent(id)}`);
export const useArtist = (id: string) => useCatalogueItem<Artist>(`/artists/${encodeURIComponent(id)}`);
export const useAlbum = (id: string) => useCatalogueItem<Album>(`/albums/${encodeURIComponent(id)}`);
export const useGenres = () => useCatalogueItem<LabelList>("/browse/genres");
