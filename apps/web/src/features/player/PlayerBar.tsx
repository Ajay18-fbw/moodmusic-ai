import { Link } from "react-router";

import { Icon } from "../../components/Icon";
import { LikeButton } from "../library/KeepActions";
import { trackItem } from "../library/item";
import { Artwork } from "../music/Artwork";
import { ArtistLinks, Credit } from "../music/Credit";
import { usePlayer } from "./context";
import { SeekBar, TransportButtons, VolumeControl } from "./Controls";

/** Persistent player (FR-PLY-01). It lives in the app shell, so changing pages never stops the music. */
export function PlayerBar() {
  const { current, message } = usePlayer();
  return (
    <section
      aria-label="Player"
      className="fixed inset-x-0 bottom-14 z-20 border-t border-line bg-raised/95 backdrop-blur lg:bottom-0 lg:left-60"
    >
      {current ? (
        <div className="mx-auto flex max-w-5xl flex-col gap-1 px-4 py-2 sm:px-6 lg:px-10">
          {message && (
            <p role="alert" className="text-sm text-ember">
              {message}
            </p>
          )}
          <div className="flex items-center gap-3">
            <Artwork url={current.track.image_url} className="size-12" />
            <div className="flex min-w-0 flex-1 flex-col">
              <Link to={`/tracks/${current.track.id}`} className="truncate text-sm font-medium hover:underline">
                <bdi>{current.track.title}</bdi>
              </Link>
              <span className="truncate text-xs text-fg-muted">
                <ArtistLinks artists={current.track.artists} />
              </span>
              <Credit attribution={current.track.attribution} title={current.track.title} />
            </div>
            <div className="hidden sm:block">
              <LikeButton item={trackItem(current.track)} />
            </div>
            <TransportButtons />
            <div className="hidden md:block">
              <VolumeControl />
            </div>
            <Link
              to="/now-playing"
              aria-label="Now playing and queue"
              className="grid size-11 shrink-0 place-items-center rounded-full transition-colors hover:bg-surface"
            >
              <Icon name="queue" />
            </Link>
          </div>
          <SeekBar />
        </div>
      ) : (
        <div className="mx-auto flex max-w-5xl items-center gap-4 px-4 py-3 sm:px-6 lg:px-10">
          <Artwork url={null} className="size-10" />
          <div className="min-w-0">
            <p className="text-sm font-medium">Nothing playing</p>
            <p className="text-xs text-fg-muted">
              Pick a track from{" "}
              <Link to="/discover/music" className="text-tide underline">
                music to play
              </Link>
              .
            </p>
          </div>
        </div>
      )}
    </section>
  );
}
