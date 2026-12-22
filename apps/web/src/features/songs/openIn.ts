/**
 * Plain links to a search in the listener's own music app (FR-REP-05). We call no service API,
 * load nothing from them and do not know whether they have the song. Each service's terms were
 * checked first, and Spotify is left out because of its terms: DATA_SOURCES.md section 5.3.
 */
export interface OpenInLink {
  service: string;
  url: string;
}

const SERVICES: ReadonlyArray<{ service: string; searchUrl: (terms: string) => string }> = [
  { service: "YouTube", searchUrl: (terms) => `https://www.youtube.com/results?search_query=${terms}` },
  { service: "YouTube Music", searchUrl: (terms) => `https://music.youtube.com/search?q=${terms}` },
  { service: "Apple Music", searchUrl: (terms) => `https://music.apple.com/search?term=${terms}` },
  { service: "JioSaavn", searchUrl: (terms) => `https://www.jiosaavn.com/search/song/${terms}` },
];

export function openInLinks(title: string, artist: string | null): OpenInLink[] {
  const terms = encodeURIComponent([title, artist].filter(Boolean).join(" "));
  return SERVICES.map(({ service, searchUrl }) => ({ service, url: searchUrl(terms) }));
}
