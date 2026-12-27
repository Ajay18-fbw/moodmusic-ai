import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";

import { apiGet, type SongSuggestions, type TrackPage } from "../../api/client";

const SUGGESTIONS = 6;
const MIN_LETTERS = 2;
/** Long enough to skip most letters of a fast typist, short enough to feel immediate. */
const PAUSE_MS = 150;
const FRESH_FOR_MS = 5 * 60_000;

export interface Suggestion {
  id: string;
  title: string;
  artist: string;
  path: string;
}

export type SuggestionSource = "songs" | "music";

const load: Record<SuggestionSource, (params: URLSearchParams, signal: AbortSignal) => Promise<Suggestion[]>> = {
  songs: async (params, signal) => {
    const { items } = await apiGet<SongSuggestions>(`/songs/suggestions?${params}`, { signal });
    return items.map(({ mbid, title, artist }) => ({ id: mbid, title, artist, path: `/songs/${mbid}` }));
  },
  music: async (params, signal) => {
    const { items } = await apiGet<TrackPage>(`/search?${params}`, { signal });
    return items.map(({ id, title, artists }) => ({
      id,
      title,
      artist: artists.map(({ name }) => name).join(", "),
      path: `/tracks/${encodeURIComponent(id)}`,
    }));
  },
};

/** What to offer for the text typed so far. A failure offers nothing: the search still works. */
export function useSuggestions(source: SuggestionSource, text: string, isActive: boolean): Suggestion[] {
  const typed = text.trim().replace(/\s+/g, " ");
  const [settled, setSettled] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setSettled(typed), PAUSE_MS);
    return () => clearTimeout(timer);
  }, [typed]);

  const isLongEnough = [...typed].length >= MIN_LETTERS && /[\p{L}\p{N}]/u.test(typed);
  const { data } = useQuery({
    queryKey: [source, "suggestions", settled],
    queryFn: ({ signal }) => load[source](new URLSearchParams({ q: settled, limit: String(SUGGESTIONS) }), signal),
    enabled: isActive && isLongEnough && settled === typed,
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: FRESH_FOR_MS,
  });
  return isActive && isLongEnough ? (data ?? []) : [];
}
