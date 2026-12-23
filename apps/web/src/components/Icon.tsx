import type { ReactNode } from "react";

/** Small stroke icons. Always decorative: every icon sits next to a visible text label. */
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
  | "account";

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
