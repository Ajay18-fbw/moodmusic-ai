import type { ReactNode } from "react";
import { Link, useLocation, useParams } from "react-router";

import { ApiError, type FactSource, type SongReportResponse } from "../../api/client";
import { Icon } from "../../components/Icon";
import { useSongReport } from "./api";
import { formatDate, formatDuration } from "./format";
import { openInLinks } from "./openIn";
import { SongProblem, StaleNotice } from "./SongProblem";
import { SongVideo } from "./SongVideo";
import { useDocumentTitle } from "./useDocumentTitle";

interface Fact<T> {
  value: T | null;
  message: string | null;
  source: FactSource | null;
}

interface FactRowProps<T> {
  label: string;
  fact: Fact<T>;
  format?: (value: T) => string;
}

function FactRow<T extends string | number>({ label, fact, format = String }: FactRowProps<T>) {
  return (
    <tr className="border-t border-line align-baseline">
      <th scope="row" className="py-3 pr-3 text-left text-sm font-normal text-fg-muted">
        {label}
      </th>
      <td className="py-3 pr-3 break-words">
        {fact.value === null ? (
          <span className="text-fg-muted">{fact.message}</span>
        ) : (
          <bdi>{format(fact.value)}</bdi>
        )}
      </td>
      <td className="py-3 text-right text-sm">
        {fact.source && (
          <a href={fact.source.url} target="_blank" rel="noopener noreferrer" className="text-tide underline">
            {fact.source.label}
          </a>
        )}
      </td>
    </tr>
  );
}

function Facts({ report }: { report: SongReportResponse }) {
  const { facts } = report;
  const retrievedAt = facts.title.source?.retrieved_at;
  return (
    <section aria-labelledby="facts-heading" className="flex flex-col gap-3">
      <h2 id="facts-heading" className="font-display text-2xl font-semibold">
        Facts
      </h2>
      <table aria-labelledby="facts-heading" className="w-full table-fixed">
        <colgroup>
          <col className="w-24 sm:w-40" />
          <col />
          <col className="w-24 sm:w-28" />
        </colgroup>
        <thead className="sr-only">
          <tr>
            <th scope="col">Fact</th>
            <th scope="col">Value</th>
            <th scope="col">Source</th>
          </tr>
        </thead>
        <tbody>
          <FactRow label="Title" fact={facts.title} />
          <FactRow label="Artist" fact={facts.artist} />
          <FactRow label="Album" fact={facts.album} />
          <FactRow label="First released" fact={facts.first_release_year} />
          <FactRow label="Length" fact={facts.duration_ms} format={formatDuration} />
        </tbody>
      </table>
      {retrievedAt && (
        <p className="text-sm text-fg-muted">Read from MusicBrainz on {formatDate(retrievedAt)}.</p>
      )}
    </section>
  );
}

function ListenerMood({ message }: { message: string }) {
  return (
    <section aria-labelledby="mood-heading" className="flex flex-col gap-3 rounded-2xl border border-line bg-surface p-5">
      <h2 id="mood-heading" className="font-display text-2xl font-semibold">
        How listeners say it feels
      </h2>
      <p className="font-medium first-letter:uppercase">{message}</p>
      <p className="max-w-prose text-sm text-fg-muted">
        This will come from listeners&rsquo; ratings, which need accounts. Until then we show no mood
        instead of guessing one.
      </p>
    </section>
  );
}

function OpenIn({ title, artist }: { title: string; artist: string | null }) {
  return (
    <section aria-labelledby="open-heading" className="flex flex-col gap-3">
      <h2 id="open-heading" className="font-display text-2xl font-semibold">
        Open in
      </h2>
      <ul className="flex flex-wrap gap-2">
        {openInLinks(title, artist).map(({ service, url }) => (
          <li key={service}>
            <a
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className="flex min-h-11 items-center gap-2 rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised"
            >
              {service}
              <span className="sr-only"> (opens in a new tab)</span>
              <Icon name="external" className="size-4" />
            </a>
          </li>
        ))}
      </ul>
      <p className="max-w-prose text-sm text-fg-muted">
        Each link searches that service for this song. We cannot tell whether it has it, and we have no
        connection with these services.
      </p>
    </section>
  );
}

function Report({ report }: { report: SongReportResponse }) {
  const title = report.facts.title.value;
  const artist = report.facts.artist.value;
  return (
    <article className="flex max-w-3xl flex-col gap-10">
      <header className="flex flex-col gap-3">
        <h1 className="font-display text-4xl leading-tight font-semibold tracking-tight break-words sm:text-5xl">
          <bdi>{title ?? "Untitled song"}</bdi>
        </h1>
        {artist && (
          <p className="text-lg break-words">
            <bdi>{artist}</bdi>
          </p>
        )}
        {report.version && <p className="text-fg-muted">Version: {report.version}</p>}
        <StaleNotice notice={report.notice} />
      </header>
      {title && <SongVideo key={report.mbid} mbid={report.mbid} title={title} />}
      <Facts report={report} />
      <ListenerMood message={report.listener_mood.message} />
      {title && <OpenIn title={title} artist={artist} />}
    </article>
  );
}

function BackLink() {
  const state: unknown = useLocation().state;
  const query =
    typeof state === "object" && state !== null && "query" in state && typeof state.query === "string"
      ? state.query
      : null;
  return (
    <Link
      to={query ? `/discover?${new URLSearchParams({ q: query })}` : "/discover"}
      className="flex min-h-11 w-fit items-center text-sm text-tide underline"
    >
      {query ? "Back to results" : "Search for a song"}
    </Link>
  );
}

/** 422 means the address holds something that is not a MusicBrainz ID. */
function isMissingSong(error: Error): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 422);
}

export function SongReportPage() {
  const { mbid = "" } = useParams();
  const report = useSongReport(mbid);
  useDocumentTitle(report.data?.facts.title.value ?? "Song report");

  let content: ReactNode;
  if (report.data) {
    content = <Report report={report.data} />;
  } else if (report.isFetching || !report.error) {
    content = (
      <>
        <h1 className="font-display text-4xl font-semibold tracking-tight">Song report</h1>
        <p role="status" className="text-fg-muted">
          Reading the facts. This can take a few seconds.
        </p>
      </>
    );
  } else if (isMissingSong(report.error)) {
    content = (
      <>
        <h1 className="font-display text-4xl font-semibold tracking-tight">Song not found</h1>
        <p className="text-fg-muted">MusicBrainz has no song at this address.</p>
      </>
    );
  } else {
    content = (
      <>
        <h1 className="font-display text-4xl font-semibold tracking-tight">Song report</h1>
        <SongProblem error={report.error} onRetry={() => void report.refetch()} />
      </>
    );
  }

  return (
    <div className="flex flex-col gap-6">
      <BackLink />
      {content}
    </div>
  );
}
