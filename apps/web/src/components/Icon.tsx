import type { ReactNode } from "react";

/** Small stroke icons. Always decorative: the text next to an icon, or its button's label, carries the meaning. */
export type IconName =
  | "home"
  | "discover"
  | "checkin"
  | "foryou"
  | "library"
  | "insights"
  | "history"
  | "settings"
  | "search"
  | "external"
  | "account"
  | "play"
  | "pause"
  | "next"
  | "previous"
  | "volume"
  | "muted"
  | "queue"
  | "add"
  | "up"
  | "down"
  | "remove"
  | "like"
  | "liked"
  | "dislike"
  | "save"
  | "saved"
  | "playlist"
  | "note";

const HEART = "M12 19.5C6.5 15.8 3.8 12.7 3.8 9.4A4.3 4.3 0 0 1 12 7.6a4.3 4.3 0 0 1 8.2 1.8c0 3.3-2.7 6.4-8.2 10.1z";
const BOOKMARK = "M7 4.5h10v15l-5-4-5 4z";

const PATHS: Record<IconName, ReactNode> = {
  home: <path d="M3.5 10.5 12 3.5l8.5 7V20a.5.5 0 0 1-.5.5h-5v-6h-6v6H4a.5.5 0 0 1-.5-.5z" />,
  discover: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="m15.5 8.5-2.2 4.8-4.8 2.2 2.2-4.8z" />
    </>
  ),
  checkin: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 3.5v17M3.5 12h17" opacity="0.45" />
      <circle cx="15" cy="9" r="2" fill="currentColor" stroke="none" />
    </>
  ),
  foryou: <path d="M12 3.5 13.9 9l5.6 1.9-5.6 1.9L12 18.5l-1.9-5.7-5.6-1.9L10.1 9z" />,
  library: <path d="M5 4.5v15M9.5 4.5v15M14 5l5 14.5" />,
  insights: <path d="M4 20.5h16M6.5 17V11M12 17V5.5M17.5 17v-4" />,
  history: (
    <>
      <circle cx="12" cy="12" r="8.5" />
      <path d="M12 7.5V12l3 2" />
    </>
  ),
  search: (
    <>
      <circle cx="10.5" cy="10.5" r="6" />
      <path d="m15 15 5 5" />
    </>
  ),
  account: (
    <>
      <circle cx="12" cy="8.5" r="4" />
      <path d="M4.5 20c1-3.6 4-5.5 7.5-5.5s6.5 1.9 7.5 5.5" />
    </>
  ),
  play: <path d="M8 5.5v13l10.5-6.5z" fill="currentColor" />,
  pause: <path d="M8.5 6v12M15.5 6v12" strokeWidth="3" />,
  next: <path d="M6.5 6v12l8.5-6zM17.5 6v12" fill="currentColor" />,
  previous: <path d="M17.5 6v12L9 12zM6.5 6v12" fill="currentColor" />,
  volume: <path d="M4 9.5v5h3.5l4.5 4v-13l-4.5 4zM15.5 9a4.2 4.2 0 0 1 0 6M18 6.5a7.8 7.8 0 0 1 0 11" />,
  muted: <path d="M4 9.5v5h3.5l4.5 4v-13l-4.5 4zM15.5 9.5l5 5M20.5 9.5l-5 5" />,
  queue: <path d="M4 6.5h16M4 11.5h9M4 16.5h9M16.5 11.5v7l4.5-3.5z" />,
  add: <path d="M12 5v14M5 12h14" />,
  up: <path d="m6 14.5 6-6 6 6" />,
  down: <path d="m6 9.5 6 6 6-6" />,
  remove: <path d="m6.5 6.5 11 11M17.5 6.5l-11 11" />,
  note: (
    <>
      <circle cx="8" cy="17" r="2.5" />
      <path d="M10.5 17V5.5l7-1.5v11" />
      <circle cx="15" cy="15" r="2.5" />
    </>
  ),
  like: <path d={HEART} />,
  liked: <path d={HEART} fill="currentColor" />,
  dislike: (
    <>
      <circle cx="12" cy="12" r="8" />
      <path d="m6.5 6.5 11 11" />
    </>
  ),
  save: <path d={BOOKMARK} />,
  saved: <path d={BOOKMARK} fill="currentColor" />,
  playlist: <path d="M4 6.5h16M4 11.5h16M4 16.5h7M17.5 14v6M14.5 17h6" />,
  external: <path d="M8 16 17 7M9.5 7H17v7.5" />,
  settings: (
    <>
      <path d="M4 7h16M4 12h16M4 17h16" />
      <circle cx="15" cy="7" r="1.8" fill="var(--color-ink)" />
      <circle cx="8" cy="12" r="1.8" fill="var(--color-ink)" />
      <circle cx="13" cy="17" r="1.8" fill="var(--color-ink)" />
    </>
  ),
};

export function Icon({ name, className = "size-5" }: { name: IconName; className?: string }) {
  return (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      className={className}
    >
      {PATHS[name]}
    </svg>
  );
}
