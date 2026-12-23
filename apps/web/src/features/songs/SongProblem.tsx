import { useLocation } from "react-router";

import { ApiError, type Notice } from "../../api/client";
import { SignInLinks } from "../account/SignInLinks";

interface Explanation {
  title: string;
  detail: string;
  canRetry: boolean;
  needsSignIn?: boolean;
}

const PROVIDER_TITLES: Record<string, string> = {
  busy: "Song lookups are busy",
  unavailable: "MusicBrainz is not answering",
  not_configured: "Song lookups are not set up",
};

function explain(error: Error): Explanation {
  if (!(error instanceof ApiError)) {
    return {
      title: "MoodMusic is not reachable",
      detail: "Check your connection, then try again.",
      canRetry: true,
    };
  }
  const { status, problem, retryAfterSeconds } = error;
  if (status === 401) {
    return {
      title: "Sign-in is needed",
      detail:
        "Song search and reports are for signed-in listeners.",
      canRetry: false,
      needsSignIn: true,
    };
  }
  if (status === 422) {
    return {
      title: "That search does not work",
      detail: "Use at least one letter or digit, and at most 120 characters.",
      canRetry: false,
    };
  }
  const reason = typeof problem?.reason === "string" ? problem.reason : null;
  if (reason !== null) {
    const wait = retryAfterSeconds ? ` Try again in about ${retryAfterSeconds} seconds.` : "";
    return {
      title: PROVIDER_TITLES[reason] ?? "Song lookups are not available",
      detail: `${problem?.detail ?? ""}${wait}`.trim(),
      canRetry: reason !== "not_configured",
    };
  }
  return {
    title: "Something went wrong on our side",
    detail: problem?.detail ?? "Try again in a moment.",
    canRetry: true,
  };
}

export function SongProblem({ error, onRetry }: { error: Error; onRetry: () => void }) {
  const { title, detail, canRetry, needsSignIn } = explain(error);
  const location = useLocation();
  return (
    <div role="alert" className="flex max-w-2xl flex-col items-start gap-3 rounded-2xl border border-line bg-surface p-5">
      <h2 className="font-display text-xl font-semibold">{title}</h2>
      <p className="text-fg-muted">{detail}</p>
      {needsSignIn && <SignInLinks from={location} />}
      {canRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="min-h-11 rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised"
        >
          Try again
        </button>
      )}
    </div>
  );
}

/** Shown above stored data when MusicBrainz could not be reached to refresh it. */
export function StaleNotice({ notice }: { notice: Notice | null }) {
  if (!notice) return null;
  return (
    <p role="status" className="max-w-2xl rounded-2xl border border-tide/50 bg-surface px-4 py-3 text-sm">
      {notice.message}
    </p>
  );
}
