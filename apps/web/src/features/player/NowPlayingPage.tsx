import type { ReactNode } from "react";
import { Link } from "react-router";

import { Icon, type IconName } from "../../components/Icon";
import { Artwork } from "../music/Artwork";
import { ArtistLinks, artistNames, Credit } from "../music/Credit";
import { FullCredit } from "../music/FullCredit";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { usePlayer } from "./context";
import type { QueueItem } from "./queue";

function RowButton({ icon, label, onClick, disabled }: { icon: IconName; label: string; onClick: () => void; disabled?: boolean }) {
  return (
    <button
      type="button"
      aria-label={label}
      onClick={onClick}
      disabled={disabled}
      className="grid size-11 shrink-0 place-items-center rounded-full text-fg-muted transition-colors hover:bg-raised hover:text-fg disabled:opacity-40"
    >
      <Icon name={icon} />
    </button>
  );
}

function QueueRow({ item, position }: { item: QueueItem; position: number }) {
  const { index, queue, jump, move, remove } = usePlayer();
  const { key, track } = item;
  const isCurrent = position === index;
  const name = `${track.title} by ${artistNames(track)}`;
  return (
    <li aria-current={isCurrent ? "true" : undefined} className="flex flex-wrap items-center gap-x-2 py-2">
      <div className="flex min-w-48 flex-1 flex-col">
        <span className="font-medium break-words">
          <bdi>{track.title}</bdi>
          {isCurrent && <span className="ml-2 text-sm font-normal text-ember">Current track</span>}
        </span>
        <span className="text-sm break-words text-fg-muted">
          <ArtistLinks artists={track.artists} />
        </span>
        <Credit attribution={track.attribution} title={track.title} />
      </div>
      <div className="flex">
        <RowButton icon="up" label={`Move ${name} up`} disabled={position === 0} onClick={() => move(key, -1)} />
        <RowButton icon="down" label={`Move ${name} down`} disabled={position === queue.length - 1} onClick={() => move(key, 1)} />
        {!isCurrent && (
          <>
            <RowButton icon="play" label={`Play ${name}`} onClick={() => jump(position)} />
            <RowButton icon="remove" label={`Remove ${name} from the queue`} onClick={() => remove(key)} />
          </>
        )}
      </div>
    </li>
  );
}

function ShortcutSettings() {
  const { shortcutsOn, setShortcutsOn } = usePlayer();
  return (
    <section aria-labelledby="keys-heading" className="flex flex-col gap-2">
      <h2 id="keys-heading" className="font-display text-xl font-semibold">
        Keyboard shortcuts
      </h2>
      <p className="max-w-prose text-sm text-fg-muted">
        Space plays or pauses, left and right arrows move 5 seconds, N plays the next track and P the previous one.
      </p>
      <label className="flex min-h-11 w-fit cursor-pointer items-center gap-3">
        <input
          type="checkbox"
          checked={shortcutsOn}
          onChange={(event) => setShortcutsOn(event.target.checked)}
          className="size-5 accent-ember"
        />
        Use keyboard shortcuts
      </label>
    </section>
  );
}

export function NowPlayingPage() {
  const { current, queue, index, clearUpcoming } = usePlayer();
  useDocumentTitle("Now playing");
  const heading: ReactNode = <h1 className="font-display text-4xl font-semibold tracking-tight">Now playing</h1>;

  if (!current) {
    return (
      <div className="flex flex-col gap-4">
        {heading}
        <p className="text-fg-muted">
          Nothing is playing. Pick a track from{" "}
          <Link to="/discover/music" className="text-tide underline">
            music to play
          </Link>
          .
        </p>
      </div>
    );
  }
  const { track } = current;
  return (
    <div className="flex max-w-3xl flex-col gap-8">
      {heading}
      <div className="flex flex-col gap-6 sm:flex-row sm:items-end">
        <Artwork url={track.image_url} className="size-56" />
        <div className="flex min-w-0 flex-col gap-1">
          <p className="font-display text-3xl font-semibold break-words">
            <bdi>{track.title}</bdi>
          </p>
          <p className="text-lg break-words">
            <ArtistLinks artists={track.artists} />
          </p>
        </div>
      </div>
      <FullCredit attribution={track.attribution} />
      <section aria-labelledby="queue-heading" className="flex flex-col gap-3">
        <div className="flex items-center justify-between gap-4">
          <h2 id="queue-heading" className="font-display text-xl font-semibold">
            Queue
          </h2>
          {index + 1 < queue.length && (
            <button type="button" onClick={clearUpcoming} className="min-h-11 text-sm text-tide underline">
              Clear what comes next
            </button>
          )}
        </div>
        <ol className="divide-y divide-line border-y border-line">
          {queue.map((item, position) => (
            <QueueRow key={item.key} item={item} position={position} />
          ))}
        </ol>
      </section>
      <ShortcutSettings />
    </div>
  );
}
