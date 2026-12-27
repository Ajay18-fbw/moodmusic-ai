import type { UseQueryResult } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { Link } from "react-router";

import { ApiError } from "../../api/client";
import { SongProblem } from "../songs/SongProblem";

interface CataloguePageProps<T> {
  /** "track", "artist" or "album" */
  kind: string;
  query: UseQueryResult<T>;
  children: (data: T) => ReactNode;
}

/** Loading, missing and error states shared by the track, artist and album pages. */
export function CataloguePage<T>({ kind, query, children }: CataloguePageProps<T>) {
  const heading = "font-display text-4xl font-semibold tracking-tight";
  // 422 means the address does not hold a valid ID.
  const isMissing = query.error instanceof ApiError && [404, 422].includes(query.error.status);
  let content: ReactNode;
  if (query.data !== undefined) {
    content = children(query.data);
  } else if (isMissing) {
    content = (
      <>
        <h1 className={heading}>This {kind} is not here</h1>
        <p className="text-fg-muted">It may have been removed, or the address is wrong.</p>
      </>
    );
  } else if (query.isError) {
    content = (
      <>
        <h1 className={`${heading} first-letter:uppercase`}>{kind}</h1>
        <SongProblem error={query.error} onRetry={() => void query.refetch()} />
      </>
    );
  } else {
    content = (
      <p role="status" className="text-fg-muted">
        Loading.
      </p>
    );
  }
  return (
    <div className="flex flex-col gap-6">
      <Link to="/discover/music" className="flex min-h-11 w-fit items-center text-sm text-tide underline">
        Music to play
      </Link>
      {content}
    </div>
  );
}
