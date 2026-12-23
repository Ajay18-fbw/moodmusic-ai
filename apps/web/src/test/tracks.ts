import type { Track } from "../api/client";

/** A synthetic track. The ID doubles as the title unless told otherwise. */
export function makeTrack(id: string, overrides: Partial<Track> = {}): Track {
  return {
    id,
    title: id,
    artists: [{ id: "artist-1", name: "Lumen Fields" }],
    album: { id: "album-1", title: "Tides" },
    image_url: null,
    duration_ms: 214_000,
    release_date: "2020-05-01",
    playable: true,
    attribution: {
      text: `"${id}" by Lumen Fields, licensed CC BY-SA 4.0, via Jamendo`,
      provider: "Jamendo",
      source_page_url: `https://www.jamendo.com/track/${id}`,
      license: {
        code: "CC-BY-SA-4.0",
        label: "CC BY-SA 4.0",
        url: "https://creativecommons.org/licenses/by-sa/4.0/",
      },
    },
    ...overrides,
  };
}
