import { NavLink, Outlet } from "react-router";

import { Icon } from "../components/Icon";
import { AccountLink } from "../features/account/AccountLink";
import { PlayerBar } from "../features/player/PlayerBar";
import { PlayerProvider } from "../features/player/PlayerProvider";
import { sections } from "./sections";

function railLinkClass({ isActive }: { isActive: boolean }) {
  return [
    "flex min-h-11 items-center gap-3 rounded-xl px-3 text-sm font-medium transition-colors",
    isActive ? "bg-raised text-fg" : "text-fg-muted hover:bg-surface hover:text-fg",
  ].join(" ");
}

function barLinkClass({ isActive }: { isActive: boolean }) {
  return [
    "flex min-h-14 min-w-11 flex-1 flex-col items-center justify-center gap-1 text-[0.7rem] font-medium",
    isActive ? "text-ember" : "text-fg-muted hover:text-fg",
  ].join(" ");
}

export function AppShell() {
  return (
    <PlayerProvider>
      <div className="min-h-dvh lg:grid lg:grid-cols-[15rem_1fr]">
        <a
          href="#main"
          className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-lg focus:bg-ember focus:px-4 focus:py-2 focus:text-ink"
        >
          Skip to content
        </a>

        <aside className="sticky top-0 hidden h-dvh flex-col gap-8 border-r border-line bg-surface/60 px-4 py-6 lg:flex">
          <NavLink to="/" className="flex items-center gap-2 px-3" aria-label="MoodMusic AI home">
            <span aria-hidden="true" className="size-6 rounded-full bg-[conic-gradient(from_200deg,var(--color-mood-teal),var(--color-mood-indigo),var(--color-mood-rose),var(--color-mood-amber),var(--color-mood-teal))]" />
            <span className="font-display text-lg font-semibold tracking-tight">MoodMusic</span>
          </NavLink>
          <nav aria-label="Sections" className="flex flex-col gap-1">
            {sections.map((section) => (
              <NavLink key={section.path} to={section.path} end={section.path === "/"} className={railLinkClass}>
                <Icon name={section.icon} />
                {section.label}
              </NavLink>
            ))}
          </nav>
          <div className="mt-auto">
            <AccountLink />
          </div>
        </aside>

        <div className="flex min-h-dvh flex-col">
          <div className="flex justify-end px-2 pt-2 lg:hidden">
            <AccountLink />
          </div>
          <main id="main" tabIndex={-1} className="mx-auto w-full max-w-5xl flex-1 px-4 pt-8 pb-56 outline-none sm:px-6 lg:px-10 lg:pb-36">
            <Outlet />
          </main>
        </div>

        <PlayerBar />

        <nav
          aria-label="Main sections"
          className="fixed inset-x-0 bottom-0 z-30 flex border-t border-line bg-surface/95 px-2 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden"
        >
          {sections
            .filter((section) => section.inBottomBar)
            .map((section) => (
              <NavLink key={section.path} to={section.path} end={section.path === "/"} className={barLinkClass}>
                <Icon name={section.icon} />
                {section.label}
              </NavLink>
            ))}
        </nav>
      </div>
    </PlayerProvider>
  );
}
