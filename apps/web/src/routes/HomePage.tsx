import { Link } from "react-router";

import { sections } from "../app/sections";
import { Icon } from "../components/Icon";
import { MoodField } from "../components/MoodField";
import { SongSearchForm } from "../features/songs/SongSearchForm";

function greeting(hour: number): string {
  if (hour < 5) return "Good night";
  if (hour < 12) return "Good morning";
  if (hour < 18) return "Good afternoon";
  return "Good evening";
}

export function HomePage({ now = new Date() }: { now?: Date }) {
  const upcoming = sections.filter((section) => section.isPlanned);

  return (
    <div className="flex flex-col gap-10">
      <header className="grid grid-cols-1 items-center gap-8 md:grid-cols-[1.1fr_1fr]">
        <div className="flex flex-col gap-4">
          <p className="font-mono text-xs tracking-widest text-tide uppercase">{greeting(now.getHours())}</p>
          <h1 className="font-display text-4xl leading-tight font-semibold tracking-tight sm:text-5xl">
            Music for where you are, and where you want to be.
          </h1>
          <p className="max-w-prose text-fg-muted">
            Look up a song you know and read an honest report on it: what it is, where each fact comes
            from, and what nobody knows yet.
          </p>
          <SongSearchForm />
          <p className="max-w-prose rounded-2xl border border-line bg-surface px-4 py-3 text-sm text-fg-muted">
            <span className="font-medium text-fg">Under construction.</span> Song search, reports, mood ratings, check-ins and{" "}
            <Link to="/discover/music" className="text-tide underline">
              music you can play
            </Link>{" "}
            work now. Recommendations are still to come.
          </p>
        </div>
        <div className="flex flex-col gap-3">
          <MoodField />
          <Link
            to="/check-in"
            className="flex min-h-11 w-fit items-center gap-2 self-center rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised"
          >
            <Icon name="checkin" />
            How do you feel? Check in
          </Link>
        </div>
      </header>

      <section aria-labelledby="sections-heading" className="flex flex-col gap-4">
        <h2 id="sections-heading" className="font-display text-2xl font-semibold">
          What is coming
        </h2>
        <ul className="grid gap-3 sm:grid-cols-2">
          {upcoming.map((section) => (
            <li key={section.path}>
              <Link
                to={section.path}
                className="flex h-full gap-4 rounded-2xl border border-line bg-surface p-4 transition-colors hover:bg-raised"
              >
                <span className="mt-0.5 text-tide">
                  <Icon name={section.icon} />
                </span>
                <span className="flex flex-col gap-1">
                  <span className="flex items-center gap-2 font-medium">
                    {section.label}
                    <span className="rounded-full border border-line px-2 py-0.5 font-mono text-[0.65rem] text-fg-muted">
                      {section.milestone}
                    </span>
                  </span>
                  <span className="text-sm text-fg-muted">{section.summary}</span>
                </span>
              </Link>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
