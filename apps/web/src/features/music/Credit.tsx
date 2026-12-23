import { Fragment } from "react";
import { Link } from "react-router";

import type { Attribution, Track } from "../../api/client";

export function ArtistLinks({ artists }: { artists: Track["artists"] }) {
  return artists.map((artist, index) => (
    <Fragment key={artist.id}>
      {index > 0 && ", "}
      <Link to={`/artists/${artist.id}`} className="hover:text-fg hover:underline">
        <bdi>{artist.name}</bdi>
      </Link>
    </Fragment>
  ));
}

/** Licence and link back, which every shown track must carry (FR-CAT-04, Jamendo terms 4.1). */
export function Credit({ attribution, title }: { attribution: Attribution; title: string }) {
  const { license, provider, source_page_url } = attribution;
  return (
    <span className="text-xs text-fg-muted">
      <a href={license.url} target="_blank" rel="noopener noreferrer license" className="underline hover:text-fg">
        {license.label} <span className="sr-only">licence</span>
      </a>{" "}
      via{" "}
      <a href={source_page_url} target="_blank" rel="noopener noreferrer" className="underline hover:text-fg">
        {provider}
        <span className="sr-only">: source page of {title}</span>
      </a>
    </span>
  );
}

export function artistNames(track: Track): string {
  return track.artists.map((artist) => artist.name).join(", ");
}
