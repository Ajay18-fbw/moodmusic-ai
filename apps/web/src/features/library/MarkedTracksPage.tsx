import { Link } from "react-router";

import { TrackList } from "../music/TrackList";
import { useTracks } from "../music/api";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { type Mark, MARKED_PATHS } from "./api";

const TEXTS: Record<Mark, { title: string; empty: string }> = {
  saved: { title: "Saved tracks", empty: "Nothing saved yet. Use the bookmark next to a track to keep it here." },
  liked: { title: "Liked tracks", empty: "No likes yet. Use the heart next to a track you enjoy." },
  disliked: {
    title: "Not for me",
    empty: "Nothing here. Open a track and choose “Not for me” to add it.",
  },
};

export function MarkedTracksPage({ list }: { list: Mark }) {
  const { path, params } = MARKED_PATHS[list];
  const { title, empty } = TEXTS[list];
  useDocumentTitle(title);
  return (
    <TrackList
      key={list}
      label={title}
      query={useTracks(path, params)}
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
