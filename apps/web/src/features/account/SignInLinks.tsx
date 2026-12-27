import { Link } from "react-router";

import type { From } from "./returnTo";

/** Both lead back to `from` afterwards. */
export function SignInLinks({ from }: { from: From }) {
  return (
    <p className="flex flex-wrap gap-2">
      <Link
        to="/sign-in"
        state={{ from }}
        className="flex min-h-11 items-center rounded-xl bg-ember px-4 font-medium text-ink transition-opacity hover:opacity-90"
      >
        Sign in
      </Link>
      <Link
        to="/sign-up"
        state={{ from }}
        className="flex min-h-11 items-center rounded-xl border border-fg-muted/60 px-4 font-medium transition-colors hover:bg-raised"
      >
        Create an account
      </Link>
    </p>
  );
}
