import { Tabs } from "./Tabs";

const PAGES = [
  { to: "/discover", label: "Song reports" },
  { to: "/discover/music", label: "Music to play" },
];

export function DiscoverTabs() {
  return <Tabs label="Discover" pages={PAGES} />;
}
