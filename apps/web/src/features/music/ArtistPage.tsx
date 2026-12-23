import { useParams } from "react-router";

import { useDocumentTitle } from "../songs/useDocumentTitle";
import { useArtist, useTracks } from "./api";
import { CataloguePage } from "./CataloguePage";
import { TrackList } from "./TrackList";

export function ArtistPage() {
  const id = useParams().id ?? "";
  const artist = useArtist(id);
  const tracks = useTracks(`/artists/${encodeURIComponent(id)}/tracks`);
  useDocumentTitle(artist.data?.name ?? "Artist");
  return (
    <CataloguePage kind="artist" query={artist}>
      {({ name }) => (
        <>
          <h1 className="font-display text-4xl font-semibold tracking-tight break-words">
            <bdi>{name}</bdi>
          </h1>
          <TrackList
            label={`Tracks by ${name}`}
            query={tracks}
            empty={<p className="text-fg-muted">No playable tracks by this artist right now.</p>}
          />
        </>
      )}
    </CataloguePage>
  );
}
