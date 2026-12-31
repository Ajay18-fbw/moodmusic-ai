import type { ItemRef, LibraryItem, Track } from "../../api/client";
import { artistNames } from "../music/Credit";

/** What a user can like, save or put in a playlist: a catalogue track or a song with a report. */
export interface Keepable extends ItemRef {
  title: string;
  artist: string;
}

export const trackItem = (track: Track): Keepable => ({
  kind: "track",
  id: track.id,
  title: track.title,
  artist: artistNames(track),
});

export const songItem = (song: { mbid: string; title: string; artist: string }): Keepable => ({
  kind: "song",
  id: song.mbid,
  title: song.title,
  artist: song.artist,
});

/** The API always sends one of the two. */
export function libraryItem({ track, song }: LibraryItem): Keepable | null {
  if (track) return trackItem(track);
  return song && songItem(song);
}

export const itemPath = ({ kind, id }: ItemRef) => `${kind}/${id}`;
export const itemRef = ({ kind, id }: ItemRef): ItemRef => ({ kind, id });
export const itemName = ({ title, artist }: Keepable) => `${title} by ${artist}`;
