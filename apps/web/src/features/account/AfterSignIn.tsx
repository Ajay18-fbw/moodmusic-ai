import { Navigate } from "react-router";

import type { UserResponse } from "../../api/client";
import { useReturnTo } from "./returnTo";

/** Back to where the user came from, by way of the privacy choices if they are still open. */
export function AfterSignIn({ user }: { user: UserResponse }) {
  const returnTo = useReturnTo();
  if (!user.onboarding_completed) return <Navigate to="/welcome" state={{ from: returnTo }} replace />;
  return <Navigate to={returnTo} state={returnTo.state} replace />;
}
