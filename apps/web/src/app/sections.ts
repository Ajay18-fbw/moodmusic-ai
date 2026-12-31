import type { IconName } from "../components/Icon";

/**
 * App sections, their navigation placement and the milestone that delivers them
 * (DEVELOPMENT_ROADMAP.md). Placeholder pages state honestly what is not built yet.
 */
export interface Section {
  path: string;
  label: string;
  icon: IconName;
  /** Shown in the mobile bottom bar (PRD.md section 12.2: Home, Discover, Check-in, For You, Library). */
  inBottomBar: boolean;
  milestone: string;
  /** Not built yet: its page says so. */
  isPlanned?: boolean;
  summary: string;
}

export const sections: readonly Section[] = [
  {
    path: "/",
    label: "Home",
    icon: "home",
    inBottomBar: true,
    milestone: "M0",
    summary: "Your starting point: a quick check-in, recommendations and recent listening.",
  },
  {
    path: "/discover",
    label: "Discover",
    icon: "discover",
    inBottomBar: true,
    milestone: "M1",
    summary:
      "Search for any song and read its report, or play full Creative Commons tracks.",
  },
  {
    path: "/check-in",
    label: "Check-in",
    icon: "checkin",
    inBottomBar: true,
    milestone: "M4",
    summary:
      "Mark how you feel on the Mood Field and choose what you want, such as focus or wind down. Saving check-ins is your choice.",
  },
  {
    path: "/for-you",
    isPlanned: true,
    label: "For You",
    icon: "foryou",
    inBottomBar: true,
    milestone: "M5",
    summary:
      "Recommendations ranked for your goal and mood, each with a plain explanation of why it was chosen.",
  },
  {
    path: "/library",
    label: "Library",
    icon: "library",
    inBottomBar: true,
    milestone: "M4",
    summary: "Tracks you saved or liked, and the playlists you made. Generated playlists are still to come.",
  },
  {
    path: "/insights",
    isPlanned: true,
    label: "Insights",
    icon: "insights",
    inBottomBar: false,
    milestone: "M6",
    summary:
      "Your own mood and listening trends, described as patterns and never as health claims. Opt-in only.",
  },
  {
    path: "/history",
    label: "History",
    icon: "history",
    inBottomBar: false,
    milestone: "M2",
    summary: "Everything you have played, with filters, and the option to delete any of it.",
  },
  {
    path: "/settings",
    label: "Settings",
    icon: "settings",
    inBottomBar: false,
    milestone: "M2",
    summary:
      "Your account, your privacy choices, a copy of your data, and deleting it all. Preferences are still to come.",
  },
];

export function sectionByPath(path: string): Section {
  const section = sections.find((candidate) => candidate.path === path);
  if (!section) throw new Error(`Unknown section ${path}`);
  return section;
}
