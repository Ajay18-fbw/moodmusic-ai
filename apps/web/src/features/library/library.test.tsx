import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { ItemRef, LibraryItem, Marks, Playlist, SongReportResponse, Track } from "../../api/client";
import { App } from "../../app/App";
import { expectNoAxeViolations } from "../../test/axe";
import { makeTrack } from "../../test/tracks";
import { restoreSession, signOut } from "../account/session";

const USER = { id: "u", email: "sam@example.com", display_name: "Sam", timezone: "UTC", onboarding_completed: true };
const TRACKS = ["One", "Two", "Three"].map((id) => makeTrack(id));
const known = (id: string) => TRACKS.find((track) => track.id === id)!;
const SONG = { mbid: "s1", title: "Example Song", artist: "Example Singer" };
const asItem = (id: string): LibraryItem =>
  id === SONG.mbid ? { track: null, song: SONG } : { track: known(id), song: null };
const idOf = ({ track, song }: LibraryItem) => track?.id ?? song?.mbid;
const inPlaylist = (index = 0) => playlists[index]?.items.map(idOf);

const fact = (value: string | null) => ({ value, message: "Unknown", source: null });
const REPORT = {
  mbid: SONG.mbid,
  version: null,
  notice: null,
  facts: {
    title: fact(SONG.title),
    artist: fact(SONG.artist),
    album: fact(null),
    first_release_year: fact(null),
    duration_ms: fact(null),
  },
  listener_mood: { status: "not_enough_data", rating_count: 0, min_ratings: 5, message: "not enough data yet" },
  your_mood: null,
} as unknown as SongReportResponse;

let isSignedIn: boolean;
let marks: Marks;
let playlists: Playlist[];
let calls: { call: string; body: unknown }[];
let failing: Map<string, number>;

function makePlaylist(id: string, name: string, ids: string[] = []): Playlist {
  const at = "2026-12-31T12:00:00Z";
  return {
    id,
    name,
    description: null,
    items: ids.map(asItem),
    item_count: ids.length,
    missing_count: 0,
    created_at: at,
    updated_at: at,
  };
}

const idsIn = (body: Record<string, unknown>) => ((body.items as ItemRef[]) ?? []).map(({ id }) => id);

function respond(call: string, body: Record<string, unknown>): Response {
  const json = (answer: unknown, status = 200) =>
    new Response(JSON.stringify(answer), { status, headers: { "content-type": "application/json" } });
  const problem = (status: number) => json({ type: "x", title: "Problem", status, detail: "Try later." }, status);
  const page = (items: Track[]) => json({ items, next_cursor: null });
  const kept = (ids: string[]) => json({ items: ids.map(asItem), next_cursor: null });
  const status = failing.get(call);
  if (status) return problem(status);
  if (call === "POST /auth/refresh") {
    return isSignedIn
      ? json({ user: USER, access_token: "token", token_type: "Bearer", expires_in: 900 })
      : problem(401);
  }
  if (call === "POST /auth/logout") return new Response(null, { status: 204 });
  if (call === "GET /me/marks") return json(marks);
  if (call === "GET /me/library") return kept(marks.saved);
  if (call === "GET /me/ratings") return kept(marks.liked);
  if (call === "GET /songs/s1/report") return json(REPORT);
  if (call === "GET /browse/tracks") return page(TRACKS);
  if (call === "GET /browse/genres") return json({ items: [] });
  const one = /^GET \/tracks\/(\w+)$/.exec(call)?.[1];
  if (one) return json(known(one));

  const [, method, kind, id] = /^(PUT|DELETE) \/me\/(ratings|library)\/(?:track|song)\/(\w+)$/.exec(call) ?? [];
  if (method && id) {
    const drop = (ids: string[]) => ids.filter((other) => other !== id);
    if (kind === "ratings") {
      marks = { ...marks, liked: drop(marks.liked), disliked: drop(marks.disliked) };
      if (method === "PUT") marks[body.rating === "like" ? "liked" : "disliked"].unshift(id);
    } else {
      marks = { ...marks, saved: method === "PUT" ? [id, ...marks.saved] : drop(marks.saved) };
    }
    return new Response(null, { status: 204 });
  }

  if (call === "GET /playlists") return json({ items: playlists });
  if (call === "POST /playlists") {
    const made = makePlaylist("new", body.name as string, idsIn(body));
    playlists = [made, ...playlists];
    return json(made, 201);
  }
  const playlist = playlists.find((candidate) => call.split("/")[2] === candidate.id);
  if (!playlist) return problem(404);
  const store = (changes: Partial<Playlist>) => {
    playlists = playlists.map((old) => (old === playlist ? { ...old, ...changes } : old));
  };
  if (call.startsWith("GET")) return json(playlist);
  if (call.startsWith("PATCH")) {
    store(body);
    return json({ ...playlist, ...body });
  }
  if (call.startsWith("POST")) {
    const fresh = idsIn(body).filter((id) => !playlist.items.map(idOf).includes(id));
    store({ items: [...playlist.items, ...fresh.map(asItem)] });
    return json({ added: fresh.length });
  }
  if (call.endsWith("/order")) store({ items: idsIn(body).map(asItem) });
  else if (call.includes("/items/")) {
    store({ items: playlist.items.filter((item) => !call.endsWith(`/${idOf(item)}`)) });
  }
  else playlists = playlists.filter((other) => other !== playlist);
  return new Response(null, { status: 204 });
}

const changes = () => calls.filter(({ call }) => !call.startsWith("GET") && !call.includes("/auth/"));

beforeEach(() => {
  isSignedIn = true;
  marks = { liked: [], disliked: [], saved: [] };
  playlists = [];
  calls = [];
  failing = new Map();
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init: RequestInit = {}) => {
      const call = `${init.method ?? "GET"} ${url.replace("/api/v1", "").split("?")[0]}`;
      const body = init.body ? (JSON.parse(init.body as string) as Record<string, unknown>) : {};
      calls.push({ call, body });
      return Promise.resolve(respond(call, body));
    }),
  );
});

afterEach(async () => {
  failing.clear();
  await signOut();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

async function open(path: string) {
  await restoreSession();
  window.history.replaceState(null, "", path);
  return render(<App />);
}

const button = (name: string) => screen.findByRole("button", { name });
const rowTitles = () =>
  within(screen.getByRole("region", { name: "Tracks" }))
    .getAllByRole("listitem")
    .map((row) => within(row).getAllByRole("link")[0]?.textContent);

describe("likes and saved tracks", () => {
  it("marks a track in a list and takes it back", async () => {
    const { container } = await open("/discover/music");
    const like = await button("Like Two by Lumen Fields");
    expect(like).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(like);
    expect(like).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(await button("Save Two by Lumen Fields"));
    await userEvent.click(like);
    await waitFor(() => expect(changes()).toHaveLength(3));
    expect(changes()).toEqual([
      { call: "PUT /me/ratings/track/Two", body: { rating: "like" } },
      { call: "PUT /me/library/track/Two", body: {} },
      { call: "DELETE /me/ratings/track/Two", body: {} },
    ]);
    expect(marks).toEqual({ liked: [], disliked: [], saved: ["Two"] });
    await expectNoAxeViolations(container);
  });

  it("shows the old state again when the server refuses", async () => {
    failing.set("PUT /me/ratings/track/Two", 503);
    await open("/discover/music");
    const like = await button("Like Two by Lumen Fields");
    await userEvent.click(like);
    expect(await screen.findByText("Not saved. Try again.")).toBeInTheDocument();
    await waitFor(() => expect(like).toHaveAttribute("aria-pressed", "false"));
  });

  it("replaces a like with 'Not for me' on the track page", async () => {
    marks.liked = ["One"];
    await open("/tracks/One");
    const like = await button("Like");
    await waitFor(() => expect(like).toHaveAttribute("aria-pressed", "true"));
    await userEvent.click(await button("Not for me"));
    expect(like).toHaveAttribute("aria-pressed", "false");
    expect(await button("Not for me")).toHaveAttribute("aria-pressed", "true");
    await waitFor(() => expect(marks.disliked).toEqual(["One"]));
  });

  it("keeps an unsaved track on the open page, so that it can be saved again", async () => {
    marks.saved = ["One", "Three"];
    await open("/library");
    const save = await button("Save Three by Lumen Fields");
    expect(save).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(save);
    await waitFor(() => expect(marks.saved).toEqual(["One"]));
    expect(screen.getByRole("link", { name: "Three" })).toBeInTheDocument();

    const tabs = within(screen.getByRole("navigation", { name: "Library" }));
    await userEvent.click(tabs.getByRole("link", { name: "Liked" }));
    expect(await screen.findByText(/No likes yet/)).toBeInTheDocument();
    expect(tabs.getByRole("link", { name: "Liked" })).toHaveFocus();
    await userEvent.click(tabs.getByRole("link", { name: "Saved" }));
    expect(await screen.findByRole("link", { name: "One" })).toBeInTheDocument();
    await waitFor(() => expect(screen.queryByRole("link", { name: "Three" })).not.toBeInTheDocument());
  });

  it("offers guests a way to sign in, and no buttons that cannot work", async () => {
    isSignedIn = false;
    await open("/discover/music");
    await button("Play One by Lumen Fields");
    expect(screen.queryByRole("button", { name: /^(Like|Save)|playlist/ })).not.toBeInTheDocument();
    await userEvent.click(within(screen.getByRole("navigation", { name: "Sections" })).getByText("Library"));
    expect(within(screen.getByRole("main")).getByRole("link", { name: "Sign in" })).toBeInTheDocument();
    expect(calls.some(({ call }) => /\/me\/|playlists/.test(call))).toBe(false);
  });
});

describe("playlists", () => {
  it("adds a track to a playlist from a list, or to a new one", async () => {
    playlists = [makePlaylist("p1", "Evenings")];
    const { container } = await open("/discover/music");
    await userEvent.click(await button("Add Two by Lumen Fields to a playlist"));
    const picker = within(await screen.findByRole("group", { name: "Add Two to a playlist" }));
    await userEvent.click(await picker.findByRole("button", { name: "Evenings" }));
    expect(await picker.findByText("Added to Evenings.")).toBeInTheDocument();
    await userEvent.click(picker.getByRole("button", { name: "Evenings" }));
    expect(await picker.findByText("Already in Evenings.")).toBeInTheDocument();
    await userEvent.type(picker.getByLabelText("New playlist"), "Nights{Enter}");
    expect(await picker.findByText("Added to Nights.")).toBeInTheDocument();
    expect(changes().at(-1)).toEqual({ call: "POST /playlists", body: { name: "Nights", items: [{ kind: "track", id: "Two" }] } });
    await expectNoAxeViolations(container);
  });

  it("creates a playlist and opens it", async () => {
    await open("/library/playlists");
    expect(await screen.findByText("You have no playlists yet.")).toBeInTheDocument();
    await userEvent.click(await button("New playlist"));
    await userEvent.type(screen.getByLabelText("Name"), "Rain");
    await userEvent.click(await button("Create playlist"));
    expect(await screen.findByRole("heading", { level: 1, name: "Rain" })).toBeInTheDocument();
    expect(screen.getByText(/This playlist is empty/)).toBeInTheDocument();
  });

  it("sorts with the focus kept on the moved track, removes, renames and deletes", async () => {
    playlists = [makePlaylist("p1", "Evenings", ["One", "Two", "Three"])];
    const { container } = await open("/library/playlists/p1");
    await userEvent.click(await button("Move One by Lumen Fields down"));
    await waitFor(() => expect(rowTitles()).toEqual(["Two", "One", "Three"]));
    expect(screen.getByRole("button", { name: "Move One by Lumen Fields down" })).toHaveFocus();
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(rowTitles()).toEqual(["Two", "Three", "One"]));
    expect(screen.getByRole("button", { name: "Move One by Lumen Fields up" })).toHaveFocus();
    expect(screen.getByText("One is now number 3 of 3.")).toBeInTheDocument();
    await userEvent.click(await button("Remove Three by Lumen Fields from the playlist"));
    await waitFor(() => expect(inPlaylist()).toEqual(["Two", "One"]));
    expect(rowTitles()).toEqual(["Two", "One"]);
    await expectNoAxeViolations(container);

    await userEvent.click(await button("Rename or describe"));
    const name = screen.getByLabelText("Name");
    await userEvent.clear(name);
    await userEvent.type(name, "Nights");
    await userEvent.click(await button("Save"));
    expect(await screen.findByRole("heading", { level: 1, name: "Nights" })).toBeInTheDocument();
    expect(await button("Rename or describe")).toHaveFocus();

    await userEvent.click(await button("Delete playlist…"));
    await userEvent.click(await button("Delete it"));
    expect(await screen.findByText("You have no playlists yet.")).toBeInTheDocument();
    expect(window.location.pathname).toBe("/library/playlists");
    window.history.pushState(null, "", "/library/playlists/p1");
    act(() => void window.dispatchEvent(new PopStateEvent("popstate")));
    expect(screen.queryByRole("heading", { name: "Nights" })).not.toBeInTheDocument();
  });

  it("loads the real order when sorting is refused", async () => {
    playlists = [makePlaylist("p1", "Evenings", ["One", "Two", "Three"])];
    failing.set("PUT /playlists/p1/items/order", 409);
    await open("/library/playlists/p1");
    await userEvent.click(await button("Move One by Lumen Fields down"));
    expect(await screen.findByText(/That change was not saved/)).toBeInTheDocument();
    await waitFor(() => expect(rowTitles()).toEqual(["One", "Two", "Three"]));
  });

  it("does not play or queue a track that is no longer playable", async () => {
    playlists = [makePlaylist("p1", "Old")];
    playlists[0]!.items = [{ track: makeTrack("Gone", { playable: false }), song: null }];
    playlists[0]!.missing_count = 2;
    await open("/library/playlists/p1");
    expect(await button("Play all")).toBeDisabled();
    expect(await button("Play Gone by Lumen Fields")).toBeDisabled();
    expect(screen.getByText(/2 tracks not shown/)).toBeInTheDocument();
  });

  it("says so when a playlist is not there", async () => {
    await open("/library/playlists/nope");
    // The app asks a second time after a second.
    const heading = await screen.findByRole("heading", { name: "This playlist is not here" }, { timeout: 3000 });
    expect(heading).toBeInTheDocument();
  });
});

describe("songs with a report", () => {
  it("are liked, saved and put in a playlist from their report", async () => {
    playlists = [makePlaylist("p1", "Evenings", ["One"])];
    const { container } = await open("/songs/s1");
    await userEvent.click(await button("Like"));
    await userEvent.click(await button("Save"));
    await userEvent.click(await button("Add to a playlist"));
    await userEvent.click(await button("Evenings"));
    expect(await screen.findByText("Added to Evenings.")).toBeInTheDocument();
    expect(changes().map(({ call }) => call)).toEqual([
      "PUT /me/ratings/song/s1",
      "PUT /me/library/song/s1",
      "POST /playlists/p1/items",
    ]);
    expect(inPlaylist()).toEqual(["One", "s1"]);
    await expectNoAxeViolations(container);
  });

  it("are listed next to tracks, and lead to the page that plays them", async () => {
    marks.saved = ["s1", "One"];
    const { container } = await open("/library");
    expect(await screen.findByRole("link", { name: "Example Song" })).toHaveAttribute("href", "/songs/s1");
    expect(screen.getByText("Leaves out the songs that need YouTube")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Example Song.* to the queue/ })).not.toBeInTheDocument();
    await expectNoAxeViolations(container);
  });

  it("are sorted and removed like tracks, and offer no 'Play all' on their own", async () => {
    playlists = [makePlaylist("p1", "Mixed", ["One", "s1"])];
    await open("/library/playlists/p1");
    await userEvent.click(await button("Move Example Song by Example Singer up"));
    await waitFor(() => expect(inPlaylist()).toEqual(["s1", "One"]));
    await userEvent.click(await button("Remove One by Lumen Fields from the playlist"));
    await waitFor(() => expect(inPlaylist()).toEqual(["s1"]));
    expect(screen.getByRole("link", { name: "Example Song" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Play all" })).not.toBeInTheDocument();
  });
});
