import { Link, useLocation } from "react-router";

import { Icon } from "../../components/Icon";
import { useSession } from "./session";

const linkClass =
  "flex min-h-11 max-w-full items-center gap-3 rounded-xl px-3 text-sm font-medium text-fg-muted transition-colors hover:bg-surface hover:text-fg";

/** In the rail and at the top of small screens: who is signed in, or the way to sign in. */
export function AccountLink() {
  const session = useSession();
  const location = useLocation();
  if (session.status === "restoring") return <div className="min-h-11" />;
  if (session.status === "signed-in") {
    return (
      <Link to="/settings" className={linkClass}>
        <Icon name="account" className="size-5 shrink-0" />
        <span className="sr-only">Account: </span>
        <span className="truncate">{session.user.display_name ?? session.user.email}</span>
      </Link>
    );
  }
  const onFormPage = location.pathname === "/sign-in" || location.pathname === "/sign-up";
  return (
    <Link to="/sign-in" state={onFormPage ? location.state : { from: location }} className={linkClass}>
      <Icon name="account" className="size-5 shrink-0" />
      Sign in
    </Link>
  );
}
