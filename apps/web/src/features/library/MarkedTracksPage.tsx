import { Link } from "react-router";

import { ItemList } from "../music/TrackList";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { type Mark, useKept } from "./api";

const TEXTS: Record<Mark, { title: string; empty: string }> = {
  saved: { title: "Saved", empty: "Nothing saved yet. Use the bookmark on a track or song to keep it here." },
  liked: { title: "Liked", empty: "No likes yet. Use the heart on a track or song you enjoy." },
  disliked: {
    title: "Not for me",
    empty: "Nothing here. Open a track or song and choose “Not for me” to add it.",
  },
};

export function MarkedTracksPage({ list }: { list: Mark }) {
  const query = useKept(list);
  const { title, empty } = TEXTS[list];
  useDocumentTitle(title);
  return (
    <ItemList
      key={list}
      label={title}
      query={query}
      items={query.data?.pages.flatMap((page) => page.items) ?? []}
      empty={
        <p>
          {empty}{" "}
          <Link to="/discover/music" className="text-tide underline">
            Find music to play
          </Link>
        </p>
      }
    />
  );
}
