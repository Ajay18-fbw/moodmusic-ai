import { NavLink } from "react-router";

const PAGES = [
  { to: "/discover", label: "Song reports" },
  { to: "/discover/music", label: "Music to play" },
];

export function DiscoverTabs() {
  return (
    <nav aria-label="Discover" className="flex gap-6 border-b border-line">
      {PAGES.map(({ to, label }) => (
        <NavLink
          key={to}
          to={to}
          end
          className={({ isActive }) =>
            [
              "-mb-px flex min-h-11 items-center border-b-2 font-medium transition-colors",
              isActive ? "border-ember text-fg" : "border-transparent text-fg-muted hover:text-fg",
            ].join(" ")
          }
        >
          {label}
        </NavLink>
      ))}
    </nav>
  );
}
