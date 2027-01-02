import { keepPreviousData, useQuery } from "@tanstack/react-query";

import { apiGet, type SongVideosResponse } from "../../api/client";

/** Asks only when `isWanted`, because each new song costs one of 100 searches a day. */
export function useSongVideos(mbid: string, { isWanted = true, keepsPrevious = false } = {}) {
  return useQuery({
    queryKey: ["songs", "videos", mbid],
    queryFn: ({ signal }) => apiGet<SongVideosResponse>(`/songs/${encodeURIComponent(mbid)}/videos`, { signal }),
    enabled: isWanted,
    retry: false,
    staleTime: ({ state }) => (state.data?.kind === "videos" ? Infinity : 0),
    ...(keepsPrevious ? { placeholderData: keepPreviousData } : {}),
  });
}
