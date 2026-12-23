import { useLocation } from "react-router";

import type { ListenerMood, SongMood, SongReportResponse } from "../../api/client";
import { SignInLinks } from "../account/SignInLinks";
import { useSession } from "../account/session";
import { useRateSong } from "./api";

/** Colours follow the Mood Field regions and only repeat what the label says. */
const MOODS: readonly { mood: SongMood; label: string; colour: string }[] = [
  { mood: "happy", label: "Happy", colour: "bg-mood-amber" },
  { mood: "energetic", label: "Energetic", colour: "bg-mood-rose" },
  { mood: "calm", label: "Calm", colour: "bg-mood-teal" },
  { mood: "sad", label: "Sad", colour: "bg-mood-indigo" },
];

function ratings(count: number): string {
  return `${count} ${count === 1 ? "rating" : "ratings"}`;
}

function Summary({ summary }: { summary: ListenerMood }) {
  if (summary.status === "not_enough_data") {
    return (
      <div className="flex flex-col gap-1">
        <p className="font-medium first-letter:uppercase">{summary.message}</p>
        <p className="text-sm text-fg-muted">
          {ratings(summary.rating_count)} so far. We show the moods from {summary.min_ratings} ratings on.
        </p>
      </div>
    );
  }
  const counts = new Map(summary.moods.map(({ mood, count }) => [mood, count]));
  return (
    <div className="flex flex-col gap-3">
      <ul className="flex flex-col gap-2">
        {MOODS.map(({ mood, label, colour }) => {
          const count = counts.get(mood) ?? 0;
          return (
            <li key={mood} className="grid grid-cols-[5.5rem_1fr_2.5rem] items-center gap-3">
              <span>{label}</span>
              <span aria-hidden="true" className="h-2 overflow-hidden rounded-full bg-raised">
                <span
                  className={`block h-full rounded-full ${colour}`}
                  style={{ width: `${(100 * count) / summary.rating_count}%` }}
                />
              </span>
              <span className="text-right font-mono text-sm">{count}</span>
            </li>
          );
        })}
      </ul>
      <p className="text-sm text-fg-muted">Source: {ratings(summary.rating_count)} by MoodMusic listeners.</p>
    </div>
  );
}

function RatingButtons({ report }: { report: SongReportResponse }) {
  const rating = useRateSong(report.mbid);
  // Show the tap at once; the server's answer replaces it, and a failure takes it back.
  const chosen = rating.isPending ? rating.variables : report.your_mood_rating;

  function rate(mood: SongMood | null) {
    if (!rating.isPending && mood !== report.your_mood_rating) rating.mutate(mood);
  }

  return (
    <div className="flex flex-col items-start gap-3">
      <div role="group" aria-labelledby="rate-heading" className="flex flex-wrap gap-2">
        {MOODS.map(({ mood, label, colour }) => (
          <button
            key={mood}
            type="button"
            aria-pressed={chosen === mood}
            onClick={() => rate(mood)}
            className="flex min-h-11 items-center gap-2 rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised aria-pressed:border-fg aria-pressed:bg-fg aria-pressed:text-ink"
          >
            <span aria-hidden="true" className={`size-3 rounded-full ${colour}`} />
            {label}
          </button>
        ))}
      </div>
      <div role="status" className="text-sm text-fg-muted">
        {rating.isPending
          ? "Saving…"
          : chosen !== null && "Your rating is counted. Tap another mood to change it."}
      </div>
      {chosen !== null && (
        <button type="button" onClick={() => rate(null)} className="min-h-11 text-sm text-tide underline">
          Remove my rating
        </button>
      )}
      <div role="alert" className="text-sm text-ember empty:hidden">
        {rating.isError && "Your rating was not saved. Try again."}
      </div>
    </div>
  );
}

export function ListenerMoodSection({ report }: { report: SongReportResponse }) {
  const session = useSession();
  const location = useLocation();
  return (
    <section aria-labelledby="mood-heading" className="flex flex-col gap-5 rounded-2xl border border-line bg-surface p-5">
      <h2 id="mood-heading" className="font-display text-2xl font-semibold">
        How listeners say it feels
      </h2>
      <Summary summary={report.listener_mood} />
      <div className="flex flex-col gap-3 border-t border-line pt-5">
        <h3 id="rate-heading" className="font-medium">
          How does this song feel to you?
        </h3>
        <p className="max-w-prose text-sm text-fg-muted">
          Rate the song, not your own mood. Others see only the totals.
        </p>
        {session.status === "signed-in" && <RatingButtons report={report} />}
        {session.status === "signed-out" && <SignInLinks from={location} />}
      </div>
    </section>
  );
}
