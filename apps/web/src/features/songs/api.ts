import { useQuery } from "@tanstack/react-query";

import { apiGet, type SongReportResponse, type SongSearchResponse } from "../../api/client";

/** One page only (the API has no paging), so ask for the most it allows. */
const SEARCH_LIMIT = 25;
const FRESH_FOR_MS = 5 * 60_000;

// No automatic retries: the API already retries MusicBrainz, and each attempt can take seconds.
const common = { retry: false, staleTime: FRESH_FOR_MS } as const;

export function useSongSearch(query: string) {
  return useQuery({
    ...common,
    queryKey: ["songs", "search", query],
    queryFn: ({ signal }) => {
      const params = new URLSearchParams({ q: query, limit: String(SEARCH_LIMIT) });
      return apiGet<SongSearchResponse>(`/songs/search?${params}`, { signal });
    },
    enabled: query !== "",
  });
}

export function useSongReport(mbid: string) {
  return useQuery({
    ...common,
    queryKey: ["songs", "report", mbid],
    queryFn: ({ signal }) =>
      apiGet<SongReportResponse>(`/songs/${encodeURIComponent(mbid)}/report`, { signal }),
  });
}
