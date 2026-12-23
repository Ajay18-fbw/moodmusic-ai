import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  apiDelete,
  apiGet,
  apiPut,
  type SongMood,
  type SongMoodResponse,
  type SongReportResponse,
  type SongSearchResponse,
} from "../../api/client";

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

/** Rates the song, or takes the rating back with null. The answer updates the open report. */
export function useRateSong(mbid: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (mood: SongMood | null) => {
      const path = `/songs/${encodeURIComponent(mbid)}/mood-rating`;
      return mood === null ? apiDelete<SongMoodResponse>(path) : apiPut<SongMoodResponse>(path, { mood });
    },
    onSuccess: (answer) => {
      // By content and not by key: the address may hold an old ID that was merged into this song.
      queryClient.setQueriesData<SongReportResponse>({ queryKey: ["songs", "report"] }, (report) =>
        report?.mbid === mbid ? { ...report, ...answer } : report,
      );
    },
  });
}
