import { Link } from "react-router";

/** On every page about the user's own mood (PRD FR-MOOD-06). Never shown or hidden by what they enter. */
export function SupportLink() {
  return (
    <Link to="/support" className="flex min-h-11 items-center text-tide underline">
      Need support?
    </Link>
  );
}
