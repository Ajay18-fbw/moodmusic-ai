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
      "Search for any song and read its report. Playable Creative Commons music joins this page later in M1.",
  },
  {
    path: "/check-in",
    label: "Check-in",
    icon: "checkin",
    inBottomBar: true,
    milestone: "M4",
    summary:
      "Place yourself on the Mood Field and choose a goal such as focus or wind down. Saving check-ins is always your choice; without consent nothing is stored.",
  },
  {
    path: "/for-you",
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
    summary: "Tracks you saved and the playlists you made or generated.",
  },
  {
    path: "/insights",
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
      "Your account works now. Preferences and Privacy & data (consents, export and deletion) are still to come.",
  },
];

export function sectionByPath(path: string): Section {
  const section = sections.find((candidate) => candidate.path === path);
  if (!section) throw new Error(`Unknown section ${path}`);
  return section;
}
