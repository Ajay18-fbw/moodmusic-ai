import { type RouteObject, useRoutes } from "react-router";

import { SignInPage } from "../features/account/SignInPage";
import { SignUpPage } from "../features/account/SignUpPage";
import { WelcomePage } from "../features/account/WelcomePage";
import { CheckInPage } from "../features/checkin/CheckInPage";
import { PastCheckInsPage } from "../features/checkin/PastCheckInsPage";
import { HistoryPage } from "../features/history/HistoryPage";
import { LibraryLayout } from "../features/library/LibraryLayout";
import { MarkedTracksPage } from "../features/library/MarkedTracksPage";
import { PlaylistPage } from "../features/library/PlaylistPage";
import { PlaylistsPage } from "../features/library/PlaylistsPage";
import { AlbumPage } from "../features/music/AlbumPage";
import { ArtistPage } from "../features/music/ArtistPage";
import { MusicPage } from "../features/music/MusicPage";
import { TrackPage } from "../features/music/TrackPage";
import { NowPlayingPage } from "../features/player/NowPlayingPage";
import { SongReportPage } from "../features/songs/SongReportPage";
import { SongSearchPage } from "../features/songs/SongSearchPage";
import { SupportPage } from "../features/support/SupportPage";
import { HomePage } from "../routes/HomePage";
import { NotFoundPage } from "../routes/NotFoundPage";
import { PlannedPage } from "../routes/PlannedPage";
import { SettingsPage } from "../routes/SettingsPage";
import { AppShell } from "./AppShell";
import { sections } from "./sections";

const planned = sections.filter((section) => section.isPlanned);

export const routes: RouteObject[] = [
  {
    path: "/",
    element: <AppShell />,
    children: [
      { index: true, element: <HomePage /> },
      { path: "discover", element: <SongSearchPage /> },
      { path: "discover/music", element: <MusicPage /> },
      { path: "tracks/:id", element: <TrackPage /> },
      { path: "artists/:id", element: <ArtistPage /> },
      { path: "albums/:id", element: <AlbumPage /> },
      { path: "now-playing", element: <NowPlayingPage /> },
      { path: "songs/:mbid", element: <SongReportPage /> },
      ...planned.map(({ path }) => ({ path: path.slice(1), element: <PlannedPage path={path} /> })),
      { path: "sign-in", element: <SignInPage /> },
      { path: "sign-up", element: <SignUpPage /> },
      { path: "check-in", element: <CheckInPage /> },
      { path: "check-in/past", element: <PastCheckInsPage /> },
      { path: "support", element: <SupportPage /> },
      { path: "history", element: <HistoryPage /> },
      {
        path: "library",
        element: <LibraryLayout />,
        children: [
          { index: true, element: <MarkedTracksPage list="saved" /> },
          { path: "liked", element: <MarkedTracksPage list="liked" /> },
          { path: "not-for-me", element: <MarkedTracksPage list="disliked" /> },
          { path: "playlists", element: <PlaylistsPage /> },
        ],
      },
      { path: "library/playlists/:id", element: <PlaylistPage /> },
      { path: "welcome", element: <WelcomePage /> },
      { path: "settings", element: <SettingsPage /> },
      { path: "*", element: <NotFoundPage /> },
    ],
  },
];

/**
 * Declarative routing: data loading goes through TanStack Query, not router loaders,
 * so the app uses <BrowserRouter> and tests use <MemoryRouter> around the same routes.
 */
export function AppRoutes() {
  return useRoutes(routes);
}
