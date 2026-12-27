import { useParams } from "react-router";

import { useDocumentTitle } from "../songs/useDocumentTitle";
import { useAlbum, useTracks } from "./api";
import { Artwork } from "./Artwork";
import { CataloguePage } from "./CataloguePage";
import { ArtistLinks } from "./Credit";
import { TrackList } from "./TrackList";

export function AlbumPage() {
  const id = useParams().id ?? "";
  const album = useAlbum(id);
  const tracks = useTracks(`/albums/${encodeURIComponent(id)}/tracks`);
  useDocumentTitle(album.data?.title ?? "Album");
  return (
    <CataloguePage kind="album" query={album}>
      {({ title, artist, image_url }) => (
        <>
          <header className="flex flex-col gap-6 sm:flex-row sm:items-end">
            <Artwork url={image_url} className="size-48" />
            <div className="flex min-w-0 flex-col gap-2">
              <h1 className="font-display text-4xl font-semibold tracking-tight break-words">
                <bdi>{title}</bdi>
              </h1>
              {artist && (
                <p className="text-lg break-words">
                  <ArtistLinks artists={[artist]} />
                </p>
              )}
              <p className="text-sm text-fg-muted">These are the tracks we have. The full album may have more.</p>
            </div>
          </header>
          <TrackList
            label={`Tracks from ${title}`}
            query={tracks}
            empty={<p className="text-fg-muted">No playable tracks from this album right now.</p>}
          />
        </>
      )}
    </CataloguePage>
  );
}
