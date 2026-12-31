import { NavLink } from "react-router";

export function Tabs({ label, pages }: { label: string; pages: readonly { to: string; label: string }[] }) {
  return (
    <nav aria-label={label} className="flex flex-wrap gap-x-6 border-b border-line">
      {pages.map(({ to, label: name }) => (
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
          {name}
        </NavLink>
      ))}
    </nav>
  );
}
