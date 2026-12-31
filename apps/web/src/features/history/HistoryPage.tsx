import { type ReactNode, useState } from "react";
import { Link, useLocation } from "react-router";

import type { HistoryEntry } from "../../api/client";
import { Icon } from "../../components/Icon";
import { useSession } from "../account/session";
import { SignInLinks } from "../account/SignInLinks";
import { Artwork } from "../music/Artwork";
import { ArtistLinks, artistNames, Credit } from "../music/Credit";
import { usePlayer } from "../player/context";
import { formatDuration } from "../songs/format";
import { SongProblem } from "../songs/SongProblem";
import { useDocumentTitle } from "../songs/useDocumentTitle";
import { type HistoryFilter, useDeleteEntry, useDeleteHistory, useHistory } from "./api";

const QUIET_BUTTON =
  "min-h-11 w-fit rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised disabled:opacity-60";
const FIELD = "min-h-11 rounded-xl border border-fg-muted/60 bg-surface px-3 text-fg";
const NO_FILTER: HistoryFilter = { outcome: "", fromDay: "", toDay: "" };

export function HistoryPage() {
  useDocumentTitle("History");
  const session = useSession();
  const location = useLocation();
  return (
    <div className="flex flex-col gap-6">
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl font-semibold tracking-tight">History</h1>
        <p className="max-w-prose text-fg-muted">
          What you played while signed in. Only you can see it, and you can delete any of it.
        </p>
      </header>
      {session.status === "restoring" && <p className="text-fg-muted">Checking who is signed in…</p>}
      {session.status === "signed-out" && (
        <>
          <p>Sign in to see your history. Without an account, nothing you play is remembered.</p>
          <SignInLinks from={location} />
        </>
      )}
      {session.status === "signed-in" && <History />}
    </div>
  );
}

function History() {
  const [filter, setFilter] = useState(NO_FILTER);
  const query = useHistory(filter);
  const entries = query.data?.pages.flatMap((page) => page.items) ?? [];
  const isFiltered = Object.values(filter).some(Boolean);

  let list: ReactNode;
  if (query.isPending) {
    list = (
      <p role="status" className="text-fg-muted">
        Loading your history.
      </p>
    );
  } else if (query.isError && entries.length === 0) {
    list = <SongProblem error={query.error} onRetry={() => void query.refetch()} />;
  } else if (entries.length === 0 && !query.hasNextPage) {
    list = (
      <p role="status">
        {isFiltered ? (
          "Nothing matches these filters."
        ) : (
          <>
            Nothing here yet.{" "}
            <Link to="/discover/music" className="text-tide underline">
              Find music to play
            </Link>
          </>
        )}
      </p>
    );
  } else {
    list = byDay(entries).map(({ day, items }) => (
      <section key={day} aria-label={day} className="flex flex-col gap-1">
        <h2 className="font-display text-xl font-semibold">{day}</h2>
        <ul className="divide-y divide-line border-y border-line">
          {items.map((entry) => (
            <Entry key={entry.id} entry={entry} />
          ))}
        </ul>
      </section>
    ));
  }

  return (
    <>
      <Filters filter={filter} onChange={setFilter} />
      {list}
      {query.isFetchNextPageError && (
        <p role="alert" className="text-sm text-ember">
          The next entries did not load. Try again.
        </p>
      )}
      {query.hasNextPage && (
        <button
          type="button"
          onClick={() => void query.fetchNextPage()}
          disabled={query.isFetchingNextPage}
          className={QUIET_BUTTON}
        >
          {query.isFetchingNextPage ? "Loading" : "Show more"}
        </button>
      )}
      {(entries.length > 0 || isFiltered) && <DeleteAll />}
    </>
  );
}

function Filters({ filter, onChange }: { filter: HistoryFilter; onChange: (filter: HistoryFilter) => void }) {
  return (
    <div role="group" aria-label="Filters" className="flex flex-wrap items-end gap-3">
      <label className="flex flex-col gap-1 text-sm">
        Show
        <select
          value={filter.outcome}
          onChange={(event) => onChange({ ...filter, outcome: event.target.value as HistoryFilter["outcome"] })}
          className={FIELD}
        >
          <option value="">Everything</option>
          <option value="completed">Finished</option>
          <option value="skipped">Skipped</option>
        </select>
      </label>
      <label className="flex flex-col gap-1 text-sm">
        From
        <input
          type="date"
          value={filter.fromDay}
          max={filter.toDay || undefined}
          onChange={(event) => onChange({ ...filter, fromDay: event.target.value })}
          className={FIELD}
        />
      </label>
      <label className="flex flex-col gap-1 text-sm">
        To
        <input
          type="date"
          value={filter.toDay}
          min={filter.fromDay || undefined}
          onChange={(event) => onChange({ ...filter, toDay: event.target.value })}
          className={FIELD}
        />
      </label>
    </div>
  );
}

function byDay(entries: readonly HistoryEntry[]): { day: string; items: HistoryEntry[] }[] {
  const format = new Intl.DateTimeFormat(undefined, { dateStyle: "full" });
  const days: { day: string; items: HistoryEntry[] }[] = [];
  for (const entry of entries) {
    const day = format.format(new Date(entry.started_at));
    const last = days.at(-1);
    if (last?.day === day) last.items.push(entry);
    else days.push({ day, items: [entry] });
  }
  return days;
}

function outcome({ song, completed, end_reason, ms_played }: HistoryEntry): string {
  if (song) return "On YouTube";
  if (completed) return "Finished";
  if (end_reason === "error" && !ms_played) return "Did not play";
  const heard = formatDuration(ms_played ?? 0);
  return end_reason === "skipped" ? `Skipped after ${heard}` : `Heard ${heard}`;
}

function Entry({ entry }: { entry: HistoryEntry }) {
  const player = usePlayer();
  const deletion = useDeleteEntry();
  const { track, song } = entry;
  const time = new Intl.DateTimeFormat(undefined, { timeStyle: "short" }).format(new Date(entry.started_at));
  const title = track?.title ?? song?.title ?? "A track that is no longer in the catalogue";

  return (
    <li className="flex flex-col gap-2 py-3">
      <div className="flex items-center gap-3">
        {track ? (
          <button
            type="button"
            onClick={() => player.play([track])}
            disabled={!track.playable}
            aria-label={`Play ${title} by ${artistNames(track)}`}
            className="grid size-11 shrink-0 place-items-center rounded-full border border-fg-muted/60 transition-colors hover:bg-raised disabled:opacity-40"
          >
            <Icon name="play" />
          </button>
        ) : (
          <span aria-hidden="true" className="grid size-11 shrink-0 place-items-center text-fg-muted">
            <Icon name="note" />
          </span>
        )}
        {track && <Artwork url={track.image_url} className="hidden size-12 sm:grid" />}
        <div className="flex min-w-0 flex-1 flex-col gap-0.5">
          {track || song ? (
            <Link
              to={track ? `/tracks/${track.id}` : `/songs/${song?.mbid}`}
              className="font-medium break-words hover:underline"
            >
              <bdi>{title}</bdi>
            </Link>
          ) : (
            <span className="text-fg-muted">{title}</span>
          )}
          {track && (
            <span className="text-sm break-words text-fg-muted">
              <ArtistLinks artists={track.artists} />
            </span>
          )}
          {song && (
            <span className="text-sm break-words text-fg-muted">
              <bdi>{song.artist}</bdi>
            </span>
          )}
          <span className="text-sm text-fg-muted">
            {time} · {outcome(entry)}
          </span>
          {track && <Credit attribution={track.attribution} title={track.title} />}
        </div>
        <button
          type="button"
          onClick={() => deletion.mutate(entry.id)}
          disabled={deletion.isPending}
          aria-label={`Delete ${title}, ${time}, from your history`}
          className="min-h-11 shrink-0 rounded-xl px-3 text-sm text-fg-muted transition-colors hover:bg-raised hover:text-fg disabled:opacity-60"
        >
          Delete
        </button>
      </div>
      {deletion.isError && (
        <p role="alert" className="text-sm text-ember">
          This entry was not deleted. Try again.
        </p>
      )}
    </li>
  );
}

function DeleteAll() {
  const [isAsking, setIsAsking] = useState(false);
  const deletion = useDeleteHistory();
  if (!isAsking) {
    return (
      <button type="button" onClick={() => setIsAsking(true)} className={QUIET_BUTTON}>
        Delete all history…
      </button>
    );
  }
  return (
    <div role="group" aria-label="Delete all history" className="flex flex-col gap-3">
      <p>This deletes everything you ever played, not only what is shown here. It cannot be undone.</p>
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={() => deletion.mutate(undefined, { onSuccess: () => setIsAsking(false) })}
          disabled={deletion.isPending}
          className="min-h-11 rounded-xl border border-ember px-4 font-medium text-ember transition-colors hover:bg-raised disabled:opacity-60"
        >
          Delete everything
        </button>
        <button type="button" onClick={() => setIsAsking(false)} className={QUIET_BUTTON}>
          Keep it
        </button>
      </div>
      {deletion.isError && (
        <p role="alert" className="text-sm text-ember">
          Your history was not deleted. Try again.
        </p>
      )}
    </div>
  );
}
