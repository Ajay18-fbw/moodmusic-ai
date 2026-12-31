import type { ReactNode } from "react";
import { Outlet, useLocation } from "react-router";

import { Tabs } from "../../components/Tabs";
import { useSession } from "../account/session";
import { SignInLinks } from "../account/SignInLinks";

const PAGES = [
  { to: "/library", label: "Saved" },
  { to: "/library/liked", label: "Liked" },
  { to: "/library/playlists", label: "Playlists" },
  { to: "/library/not-for-me", label: "Not for me" },
];

/** Around every page of the library, so that changing tabs keeps the tabs and the focus on them. */
export function LibraryLayout() {
  return (
    <div className="flex flex-col gap-6">
      <Tabs label="Library" pages={PAGES} />
      <h1 className="font-display text-4xl font-semibold tracking-tight">Library</h1>
      <OnlySignedIn>
        <Outlet />
      </OnlySignedIn>
    </div>
  );
}

export function OnlySignedIn({ children }: { children: ReactNode }) {
  const { status } = useSession();
  const location = useLocation();
  if (status === "restoring") return <p className="text-fg-muted">Checking who is signed in…</p>;
  if (status === "signed-in") return children;
  return (
    <>
      <p>Sign in to save tracks and make playlists. Only you can see them.</p>
      <SignInLinks from={location} />
    </>
  );
}
