import { useState } from "react";
import { Link, useSearchParams } from "react-router";

import { DiscoverTabs } from "../../components/DiscoverTabs";
import { SongSearchForm } from "../songs/SongSearchForm";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { useGenres, useTracks } from "./api";
import { TrackList } from "./TrackList";

const GENRES_SHOWN = 12;

function GenreLinks({ selected }: { selected: string | null }) {
  const genres = useGenres().data?.items ?? [];
  const [showAll, setShowAll] = useState(false);
  if (genres.length === 0) return null;
  const shown = genres.filter((genre, index) => showAll || index < GENRES_SHOWN || genre.slug === selected);
  const chip = "flex min-h-11 items-center rounded-full border px-4 text-sm font-medium transition-colors";
  return (
    <nav aria-label="Genres">
      <ul className="flex flex-wrap gap-2">
        {[{ slug: null, name: "All" }, ...shown].map(({ slug, name }) => (
          <li key={slug ?? ""}>
            <Link
              to={slug ? `/discover/music?${new URLSearchParams({ genre: slug })}` : "/discover/music"}
              aria-current={slug === selected ? "true" : undefined}
              className={`${chip} ${slug === selected ? "border-tide bg-tide text-ink" : "border-fg-muted/60 hover:bg-raised"}`}
            >
              <span className="first-letter:uppercase">{name}</span>
            </Link>
          </li>
        ))}
        {genres.length > GENRES_SHOWN && (
          <li>
            <button type="button" onClick={() => setShowAll(!showAll)} className={`${chip} border-transparent text-tide underline`}>
              {showAll ? "Fewer genres" : "More genres"}
            </button>
          </li>
        )}
      </ul>
    </nav>
  );
}

export function MusicPage() {
  const [params] = useSearchParams();
  const query = params.get("q")?.trim() ?? "";
  const genre = query === "" ? params.get("genre") : null;
  const tracks = useTracks(
    query === "" ? "/browse/tracks" : "/search",
    query === "" ? (genre ? { genre } : {}) : { q: query },
  );
  useDocumentTitle(query ? `${query}, music to play` : "Music to play");

  return (
    <div className="flex flex-col gap-8">
      <DiscoverTabs />
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl font-semibold tracking-tight">Music to play</h1>
        <p className="max-w-prose text-fg-muted">
          Full tracks by independent artists, shared under Creative Commons licences.
        </p>
      </header>
      <SongSearchForm
        key={query}
        initialQuery={query}
        action="/discover/music"
        suggest="music"
        name="Music"
        label="Title, artist, album or style"
        placeholder="Piano"
      />
      {query === "" ? (
        <GenreLinks selected={genre} />
      ) : (
        <h2 className="font-display text-xl font-semibold break-words">
          Results for <q>{query}</q>
        </h2>
      )}
      <TrackList
        label={query ? "Search results" : "Tracks"}
        query={tracks}
        empty={
          query === "" ? (
            <p className="max-w-prose text-fg-muted">
              There is no music here yet. It appears after the first Jamendo import.
            </p>
          ) : (
            <p className="max-w-prose text-fg-muted">
              No playable track matches. This is independent music, so well-known songs are not here. You can{" "}
              <Link to={`/discover?${new URLSearchParams({ q: query })}`} className="text-tide underline">
                look for a song report instead
              </Link>
              .
            </p>
          )
        }
      />
    </div>
  );
}
