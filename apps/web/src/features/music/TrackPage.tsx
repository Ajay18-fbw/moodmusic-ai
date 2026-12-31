import { Link, useParams } from "react-router";

import type { Track } from "../../api/client";
import { Icon } from "../../components/Icon";
import { KeepActions } from "../library/KeepActions";
import { trackItem } from "../library/item";
import { usePlayer } from "../player/context";
import { formatDuration } from "../songs/format";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { useTrack } from "./api";
import { Artwork } from "./Artwork";
import { CataloguePage } from "./CataloguePage";
import { ArtistLinks } from "./Credit";
import { FullCredit } from "./FullCredit";

const secondary =
  "min-h-11 rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised";

function TrackDetail({ track }: { track: Track }) {
  const player = usePlayer();
  const isCurrent = player.current?.track.id === track.id;
  const isPlaying = isCurrent && player.phase === "playing";
  return (
    <article className="flex max-w-3xl flex-col gap-8">
      <header className="flex flex-col gap-6 sm:flex-row sm:items-end">
        <Artwork url={track.image_url} className="size-48" />
        <div className="flex min-w-0 flex-col gap-2">
          <h1 className="font-display text-4xl leading-tight font-semibold tracking-tight break-words">
            <bdi>{track.title}</bdi>
          </h1>
          <p className="text-lg break-words">
            <ArtistLinks artists={track.artists} />
          </p>
          <p className="text-sm break-words text-fg-muted">
            {track.album && (
              <>
                <Link to={`/albums/${track.album.id}`} className="underline hover:text-fg">
                  <bdi>{track.album.title}</bdi>
                </Link>
                {" · "}
              </>
            )}
            {track.release_date && `${track.release_date.slice(0, 4)} · `}
            {formatDuration(track.duration_ms)}
          </p>
        </div>
      </header>
      {track.playable ? (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={isCurrent ? player.toggle : () => player.play([track])}
            className="flex min-h-11 items-center gap-2 rounded-xl bg-ember px-4 font-medium text-ink transition-opacity hover:opacity-90"
          >
            <Icon name={isPlaying ? "pause" : "play"} />
            {isPlaying ? "Pause" : "Play"}
          </button>
          <button type="button" onClick={() => player.playNext(track)} className={secondary}>
            Play next
          </button>
          <button type="button" onClick={() => player.add(track)} className={secondary}>
            Add to queue
          </button>
        </div>
      ) : (
        <p className="rounded-2xl border border-line bg-surface px-4 py-3">
          This track can no longer be played here.
        </p>
      )}
      <KeepActions key={track.id} item={trackItem(track)} />
      <FullCredit attribution={track.attribution} />
    </article>
  );
}

export function TrackPage() {
  const track = useTrack(useParams().id ?? "");
  useDocumentTitle(track.data?.title ?? "Track");
  return (
    <CataloguePage kind="track" query={track}>
      {(data) => <TrackDetail track={data} />}
    </CataloguePage>
  );
}
