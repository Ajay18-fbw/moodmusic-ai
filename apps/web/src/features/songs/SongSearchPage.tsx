import { Link, useSearchParams } from "react-router";

import type { SongSearchResponse, SongSummary } from "../../api/client";
import { DiscoverTabs } from "../../components/DiscoverTabs";
import { useSongSearch } from "./api";
import { SongProblem, StaleNotice } from "./SongProblem";
import { SongSearchForm } from "./SongSearchForm";
import { useDocumentTitle } from "./useDocumentTitle";

function ResultRow({ song, query }: { song: SongSummary; query: string }) {
  const release = [song.album, song.first_release_year].filter((part) => part !== null).join(" · ");
  return (
    <li>
      <Link
        to={`/songs/${song.mbid}`}
        state={{ query }}
        className="group flex min-h-11 flex-col gap-1 py-4 sm:flex-row sm:items-baseline sm:justify-between sm:gap-6"
      >
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="font-medium break-words group-hover:underline">
            <bdi>{song.title}</bdi>
            {song.version && <span className="font-normal text-fg-muted"> ({song.version})</span>}
          </span>
          <span className="text-sm break-words text-fg-muted">
            <bdi>{song.artist}</bdi>
          </span>
        </span>
        {release && <span className="text-sm break-words text-fg-muted sm:max-w-[45%] sm:text-right">{release}</span>}
      </Link>
    </li>
  );
}

function Results({ query, data }: { query: string; data: SongSearchResponse }) {
  const count = data.items.length;
  return (
    <section aria-labelledby="results-heading" className="flex flex-col gap-4">
      <StaleNotice notice={data.notice} />
      <div role="status">
        <h2 id="results-heading" className="font-display text-xl font-semibold break-words">
          {count === 0 ? "No songs found for " : `${count} ${count === 1 ? "song" : "songs"} for `}
          <q>{query}</q>
        </h2>
      </div>
      {count === 0 ? (
        <p className="max-w-prose text-fg-muted">
          Check the spelling, or try the title and the artist together. MusicBrainz is written by
          volunteers, so a song can be missing.
        </p>
      ) : (
        <>
          <ul className="divide-y divide-line border-y border-line">
            {data.items.map((song) => (
              <ResultRow key={song.mbid} song={song} query={query} />
            ))}
          </ul>
          <p className="text-sm text-fg-muted">
            Song data from{" "}
            <a href="https://musicbrainz.org" target="_blank" rel="noopener noreferrer" className="text-tide underline">
              MusicBrainz
            </a>
            . The same song can appear more than once, as different recordings.
          </p>
        </>
      )}
    </section>
  );
}

export function SongSearchPage() {
  const [params] = useSearchParams();
  const query = params.get("q")?.trim() ?? "";
  const search = useSongSearch(query);
  useDocumentTitle(query ? `${query}, song search` : "Song search");

  return (
    <div className="flex flex-col gap-8">
      <DiscoverTabs />
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl font-semibold tracking-tight">Find a song</h1>
        <p className="max-w-prose text-fg-muted">Pick a song to read its report.</p>
      </header>
      <SongSearchForm key={query} initialQuery={query} />
      {query !== "" && search.isFetching && !search.data && (
        <p role="status" className="text-fg-muted">
          Searching. This can take a few seconds.
        </p>
      )}
      {search.isError && !search.isFetching && (
        <SongProblem error={search.error} onRetry={() => void search.refetch()} />
      )}
      {search.data && <Results query={query} data={search.data} />}
    </div>
  );
}
