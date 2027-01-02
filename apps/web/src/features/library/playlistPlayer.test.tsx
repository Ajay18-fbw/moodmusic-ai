import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { LibraryItem, SongVideosResponse } from "../../api/client";
import { App } from "../../app/App";
import { expectNoAxeViolations } from "../../test/axe";
import { makeTrack } from "../../test/tracks";
import { restoreSession, signOut } from "../account/session";
import { ENDED, PLAYING, type YouTubeApi } from "../songs/youtube";

const USER = { id: "u", email: "sam@example.com", display_name: "Sam", timezone: "UTC", onboarding_completed: true };
const song = (mbid: string): LibraryItem => ({ track: null, song: { mbid, title: `Song ${mbid}`, artist: "Singer" } });
const track = (id: string, playable = true): LibraryItem => ({ track: makeTrack(id, { playable }), song: null });

type Events = ConstructorParameters<YouTubeApi["Player"]>[1]["events"];
let audio: HTMLAudioElement;
let items: LibraryItem[];
let videos: Record<string, SongVideosResponse>;
let calls: string[];
let youtube: { events: Events; frame: HTMLIFrameElement } | null;
/** Every video that was started, by its first address or by the script. */
let started: string[];
let isHidden: boolean;

const video = (video_id: string) => ({ video_id, title: `Video ${video_id}`, channel: "Label", duration_ms: null });
const found = (...ids: string[]): SongVideosResponse => ({ kind: "videos", items: ids.map(video) });

beforeEach(async () => {
  items = [];
  calls = [];
  started = [];
  youtube = null;
  isHidden = false;
  videos = { a: found("a1", "a2"), b: found("b1"), c: found("c1") };
  Element.prototype.scrollIntoView = vi.fn();
  vi.spyOn(document, "hidden", "get").mockImplementation(() => isHidden);
  const RealAudio = globalThis.Audio;
  vi.stubGlobal(
    "Audio",
    vi.fn(function () {
      audio = new RealAudio();
      return audio;
    }),
  );
  vi.stubGlobal("YT", {
    Player: class {
      constructor(frame: HTMLIFrameElement, { events }: { events: Events }) {
        youtube = { events, frame };
        started.push(/embed\/(\w+)/.exec(frame.src)?.[1] ?? "none");
      }
      loadVideoById = (id: string) => started.push(id);
    },
  });
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init: RequestInit = {}) => {
      const path = url.replace("/api/v1", "").split("?")[0] ?? "";
      calls.push(`${init.method ?? "GET"} ${path} ${(init.body as string | undefined) ?? ""}`.trim());
      const json = (body: unknown) =>
        Promise.resolve(
          new Response(JSON.stringify(body), { status: 200, headers: { "content-type": "application/json" } }),
        );
      if (path === "/auth/refresh") {
        return json({ user: USER, access_token: "token", token_type: "Bearer", expires_in: 900 });
      }
      if (path === "/me/marks") return json({ liked: [], disliked: [], saved: [] });
      const wanted = /^\/songs\/(\w+)\/videos$/.exec(path)?.[1];
      if (wanted) return json(videos[wanted]);
      const playback = /^\/tracks\/(\w+)\/playback$/.exec(path)?.[1];
      if (playback) return json({ kind: "stream", url: `https://x.jamendo.com/${playback}`, mime: "audio/mpeg" });
      if (path === "/playlists/p1") {
        const at = "2026-12-31T12:00:00Z";
        const details = { id: "p1", name: "Mixed", description: null, created_at: at, updated_at: at };
        return json({ ...details, items, item_count: items.length, missing_count: 0 });
      }
      return Promise.resolve(new Response(null, { status: 204 }));
    }),
  );
  await restoreSession();
  window.history.replaceState(null, "", "/library/playlists/p1");
});

afterEach(async () => {
  await signOut();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

const press = async (name: string | RegExp) => userEvent.click(await screen.findByRole("button", { name }));
const panel = () => screen.queryByRole("region", { name: "Playlist player" });
const startedAre = (...ids: string[]) => waitFor(() => expect(started).toEqual(ids));
const audioEvent = (name: string) => act(() => void audio.dispatchEvent(new Event(name)));
const youtubeSays = (data: number) => act(() => youtube?.events.onStateChange({ data }));
const youtubeFails = (data: number) => act(() => youtube?.events.onError({ data }));
/** What YouTube's player reports when a song plays to its end. */
function playToEnd() {
  act(() => youtube?.events.onReady());
  youtubeSays(PLAYING);
  youtubeSays(ENDED);
}

describe("playing a playlist with YouTube songs", () => {
  it("plays songs and tracks in order, and stops at the end", async () => {
    items = [song("a"), song("b"), track("One"), track("Two"), song("c")];
    const { container } = render(<App />);
    await screen.findByText(/This loads YouTube’s own player/);
    expect(container.querySelector("iframe")).toBeNull();
    await press("Play all");
    await startedAre("a1");
    await expectNoAxeViolations(container);
    const frame = container.querySelector("iframe");
    expect(frame?.src).toContain("https://www.youtube-nocookie.com/embed/a1?");

    playToEnd();
    await startedAre("a1", "b1");
    expect(container.querySelector("iframe")).toBe(frame);
    playToEnd();
    await waitFor(() => expect(audio.src).toBe("https://x.jamendo.com/One"));
    expect(container.querySelector("iframe")).toBeNull();
    audioEvent("playing");
    audioEvent("ended");
    await waitFor(() => expect(audio.src).toBe("https://x.jamendo.com/Two"));
    expect(started).toHaveLength(2);
    audioEvent("playing");
    audioEvent("ended");
    await startedAre("a1", "b1", "c1");
    playToEnd();
    expect(panel()).not.toBeInTheDocument();
    const plays = () =>
      calls.map((call) => /^POST \/plays .*"song_mbid":"(\w)"/.exec(call)?.[1]).filter((mbid) => mbid !== undefined);
    await waitFor(() => expect(plays()).toEqual(["a", "b", "c"]));
  });

  it("tries the song's other videos, then skips it", async () => {
    items = [song("a"), song("b"), song("c")];
    videos.b = { kind: "unavailable", reason: "not_found" };
    render(<App />);
    await press("Play all");
    await startedAre("a1");
    act(() => youtube?.events.onReady());
    youtubeFails(150);
    await startedAre("a1", "a2");
    youtubeFails(100);
    await startedAre("a1", "a2", "c1");
    expect(screen.getByText("Song b would not play, so it was skipped.")).toBeInTheDocument();
  });

  it("gives up after three failures in a row", async () => {
    items = [song("a"), song("b"), song("c"), track("One")];
    for (const id of ["a", "b", "c"]) videos[id] = { kind: "unavailable", reason: "quota_used_up" };
    render(<App />);
    await press("Play all");
    expect(await screen.findByText(/Song c would not play either, so the playlist stopped/)).toBeInTheDocument();
    expect(panel()).not.toBeInTheDocument();
    expect(calls.some((call) => call.includes("/playback"))).toBe(false);
  });

  it("starts anywhere, and moves with Next and Previous", async () => {
    items = [track("One"), song("a"), track("Gone", false), song("b")];
    render(<App />);
    await press("Play Song a by Singer with YouTube");
    await startedAre("a1");
    act(() => youtube?.events.onReady());
    const buttons = within(panel()!);
    await userEvent.click(buttons.getByRole("button", { name: "Next" }));
    await startedAre("a1", "b1");
    await userEvent.click(buttons.getByRole("button", { name: "Previous" }));
    await startedAre("a1", "b1", "a1");
    await userEvent.click(buttons.getByRole("button", { name: "Previous" }));
    await waitFor(() => expect(audio.src).toBe("https://x.jamendo.com/One"));
    audioEvent("playing");
    await userEvent.click(within(panel()!).getByRole("button", { name: "Next" }));
    await waitFor(() => expect(started).toHaveLength(4));
    const bar = within(screen.getByRole("region", { name: "Player" }));
    expect(bar.getByRole("button", { name: "Play" })).toBeInTheDocument();
    await userEvent.click(bar.getByRole("button", { name: "Play" })); // one sound at a time
    expect(panel()).not.toBeInTheDocument();
  });

  it("starts the next video only while the page can be seen", async () => {
    items = [song("a"), song("b")];
    render(<App />);
    await press("Play all");
    await startedAre("a1");
    isHidden = true;
    playToEnd();
    await screen.findByText("Video b1");
    expect(started).toEqual(["a1"]);
    isHidden = false;
    act(() => void document.dispatchEvent(new Event("visibilitychange")));
    expect(started).toEqual(["a1", "b1"]);
  });

  it("still plays when YouTube's script is blocked, and says how to go on", async () => {
    vi.stubGlobal("YT", undefined);
    items = [song("a"), song("b")];
    const { container } = render(<App />);
    await press("Play all");
    await waitFor(() => expect(container.querySelector("iframe")?.src).toContain("/a1?"));
    act(() => void document.querySelector("script[src*='iframe_api']")?.dispatchEvent(new Event("error")));
    expect(await screen.findByText(/Press Next to go on/)).toBeInTheDocument();
    await press("Next");
    await waitFor(() => expect(container.querySelector("iframe")?.src).toContain("/b1?"));
  });

  it("leaves playlists without songs to our own player", async () => {
    items = [track("One"), track("Two")];
    render(<App />);
    await press("Play all");
    await waitFor(() => expect(audio.src).toBe("https://x.jamendo.com/One"));
    expect(panel()).not.toBeInTheDocument();
    expect(screen.queryByText(/This loads YouTube/)).not.toBeInTheDocument();
  });
});
