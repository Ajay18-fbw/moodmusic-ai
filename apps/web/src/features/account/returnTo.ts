import { useLocation } from "react-router";

export interface From {
  pathname: string;
  search: string;
  state?: unknown;
}

/** Where to go after signing in. It comes from navigation state, so a link cannot set it. */
export function useReturnTo(): From {
  const state: unknown = useLocation().state;
  if (typeof state === "object" && state !== null && "from" in state) {
    const { from } = state as { from: From };
    return { pathname: from.pathname, search: from.search, state: from.state };
  }
  return { pathname: "/", search: "" };
}
