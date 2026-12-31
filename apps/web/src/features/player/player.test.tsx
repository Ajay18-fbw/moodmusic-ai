import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Track } from "../../api/client";
import { AppRoutes } from "../../app/routes";
import { expectNoAxeViolations } from "../../test/axe";
import { makeTrack } from "../../test/tracks";

const TRACKS = [makeTrack("Night Drive"), makeTrack("Slow Harbour"), makeTrack("Third Song")];

type Answer = { status?: number; body: unknown };
let audio: HTMLAudioElement;
let playback: (id: string, refresh: boolean) => Answer;
let tracks: Track[];
let requests: string[];
let play: ReturnType<typeof vi.spyOn>;

function stream(id: string): Answer {
  const track = makeTrack(id);
  return { body: { kind: "stream", url: `https://x.jamendo.com/${id}`, mime: "audio/mpeg", attribution: track.attribution } };
}
const unavailable = (reason: string): Answer => ({ body: { kind: "unavailable", reason } });

function answer(url: string): Answer {
  const { pathname, searchParams } = new URL(url, "http://localhost");
  const path = decodeURIComponent(pathname.replace("/api/v1", ""));
  const wanted = /^\/tracks\/(.+)\/playback$/.exec(path)?.[1];
  if (wanted) return playback(wanted, searchParams.has("refresh"));
  if (path === "/browse/genres") {
    return { body: { items: [{ slug: "ambient", name: "ambient", track_count: 2 }] } };
  }
  if (path === "/search" && searchParams.get("q") === "nothing") return { body: { items: [], next_cursor: null } };
  if (path === "/browse/tracks" && searchParams.has("cursor")) {
    return { body: { items: [makeTrack("From Page Two")], next_cursor: null } };
  }
  if (path === "/browse/tracks" || path === "/search" || path.endsWith("/tracks")) {
    return { body: { items: tracks, next_cursor: path === "/browse/tracks" && tracks.length > 0 ? "more" : null } };
  }
  if (path.startsWith("/artists/")) return { body: { id: "artist-1", name: "Lumen Fields" } };
  if (path.startsWith("/albums/")) {
    return { body: { id: "album-1", title: "Tides", artist: { id: "artist-1", name: "Lumen Fields" }, image_url: null } };
  }
  const track = TRACKS.find(({ id }) => path === `/tracks/${id}`);
  if (track) return { body: track };
  return { status: 404, body: { type: "x", title: "Not found", status: 404 } };
}

beforeEach(() => {
  tracks = TRACKS;
  requests = [];
  playback = stream;
  const RealAudio = globalThis.Audio;
  vi.stubGlobal(
    "Audio",
    vi.fn(function () {
      audio = new RealAudio();
      return audio;
    }),
  );
  play = vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) => {
      requests.push(url);
      const { status = 200, body } = answer(url);
      return Promise.resolve(
        new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } }),
      );
    }),
  );
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function renderAt(path: string) {
  return render(
    <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const player = () => within(screen.getByRole("region", { name: "Player" }));
const emit = (name: string) => act(() => void audio.dispatchEvent(new Event(name)));

async function start(title = "Night Drive") {
  const user = userEvent.setup();
  const view = renderAt("/discover/music");
  await user.click(await screen.findByRole("button", { name: `Play ${title} by Lumen Fields` }));
  await waitFor(() => expect(audio.src).toBe(`https://x.jamendo.com/${encodeURIComponent(title)}`));
  emit("playing");
  return { user, ...view };
}

describe("music to play", () => {
  it("shows licence, source link and artist on every track", async () => {
    const { container } = renderAt("/discover/music");
    const list = await screen.findByRole("region", { name: "Tracks" });
    for (const row of within(list).getAllByRole("listitem")) {
      expect(within(row).getByRole("link", { name: "CC BY-SA 4.0 licence" })).toHaveAttribute(
        "href",
        "https://creativecommons.org/licenses/by-sa/4.0/",
      );
      expect(within(row).getByRole("link", { name: /^Jamendo: source page/ })).toBeInTheDocument();
      expect(within(row).getByRole("link", { name: "Lumen Fields" })).toHaveAttribute("href", "/artists/artist-1");
    }
    await expectNoAxeViolations(container);
  });

  it("loads more tracks, and filters by genre", async () => {
    const user = userEvent.setup();
    renderAt("/discover/music");
    await user.click(await screen.findByRole("button", { name: "Show more" }));
    expect(await screen.findByRole("link", { name: "From Page Two" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show more" })).not.toBeInTheDocument();

    await user.click(screen.getByRole("link", { name: "ambient" }));
    expect(screen.getByRole("link", { name: "ambient" })).toHaveAttribute("aria-current", "true");
    await waitFor(() => expect(requests.at(-1)).toContain("genre=ambient"));
  });

  it("searches, and points to song reports when nothing matches", async () => {
    const user = userEvent.setup();
    renderAt("/discover/music");
    await user.type(screen.getByRole("combobox"), "nothing{Enter}");
    expect(await screen.findByText(/no playable track matches/i)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /look for a song report/i })).toHaveAttribute("href", "/discover?q=nothing");
  });

  it("explains an empty catalogue", async () => {
    tracks = [];
    renderAt("/discover/music");
    expect(await screen.findByText(/there is no music here yet/i)).toBeInTheDocument();
  });

  it.each([
    ["/tracks/Night%20Drive", "Night Drive"],
    ["/artists/artist-1", "Lumen Fields"],
    ["/albums/album-1", "Tides"],
    ["/tracks/unknown", "This track is not here"],
  ])("shows %s", async (path, heading) => {
    const { container } = renderAt(path);
    expect(await screen.findByRole("heading", { level: 1, name: heading })).toBeInTheDocument();
    await expectNoAxeViolations(container);
  });
});

describe("player", () => {
  it("plays, credits the artist, and keeps playing across pages", async () => {
    const { user } = await start();
    expect(play).toHaveBeenCalled();
    expect(player().getByRole("button", { name: "Pause" })).toBeInTheDocument();
    expect(player().getByRole("link", { name: "CC BY-SA 4.0 licence" })).toBeInTheDocument();
    expect(player().getByRole("link", { name: /^Jamendo/ })).toBeInTheDocument();
    expect(screen.getByText("Now playing Night Drive by Lumen Fields")).toBeInTheDocument();

    const before = audio;
    await user.click(screen.getAllByRole("link", { name: "Library" })[0]!);
    expect(audio).toBe(before);
    expect(player().getByRole("button", { name: "Pause" })).toBeInTheDocument();
  });

  it("looks up the next track early and moves on at the end", async () => {
    await start();
    await waitFor(() => expect(requests.some((url) => url.includes("Slow%20Harbour/playback"))).toBe(true));
    emit("ended");
    await waitFor(() => expect(audio.src).toContain("Slow%20Harbour"));
    expect(player().getByRole("link", { name: "Slow Harbour" })).toBeInTheDocument();
  });

  it("never resumes the old track when paused during a change", async () => {
    let release: () => void = () => undefined;
    const { user } = await start();
    const realFetch = globalThis.fetch;
    vi.stubGlobal("fetch", async (url: string) => {
      if (url.includes("Third%20Song")) await new Promise<void>((resolve) => (release = resolve));
      return realFetch(url);
    });
    await user.click(screen.getByRole("button", { name: "Play Third Song by Lumen Fields" }));
    expect(audio.hasAttribute("src")).toBe(false);
    play.mockClear();
    await user.click(player().getByRole("button", { name: "Pause" }));
    await user.click(player().getByRole("button", { name: "Play" }));
    expect(play).not.toHaveBeenCalled();
    release();
    await waitFor(() => expect(audio.src).toContain("Third%20Song"));
    expect(play).toHaveBeenCalledTimes(1);
  });

  it("asks for a new address once when a stream breaks, and continues from the same place", async () => {
    await start();
    audio.currentTime = 42;
    emit("error");
    await waitFor(() => expect(requests.some((url) => url.includes("refresh=true"))).toBe(true));
    await waitFor(() => expect(play).toHaveBeenCalledTimes(2));
    expect(audio.currentTime).toBe(42);
    expect(player().queryByRole("alert")).not.toBeInTheDocument();
  });

  it("stays paused when an address expires during a pause", async () => {
    const { user } = await start();
    await user.click(player().getByRole("button", { name: "Pause" }));
    play.mockClear();
    emit("error");
    await waitFor(() => expect(requests.some((url) => url.includes("refresh=true"))).toBe(true));
    await user.click(await player().findByRole("button", { name: "Play" }));
    expect(play).toHaveBeenCalledTimes(1);
  });

  it("says a track failed and plays the next one after 3 seconds", async () => {
    await start();
    vi.useFakeTimers({ shouldAdvanceTime: true });
    emit("error");
    await waitFor(() => expect(play).toHaveBeenCalledTimes(2));
    emit("error");
    expect(player().getByRole("alert")).toHaveTextContent("This track would not play. Playing the next one.");
    act(() => void vi.advanceTimersByTime(3000));
    await waitFor(() => expect(audio.src).toContain("Slow%20Harbour"));
    expect(player().queryByRole("alert")).not.toBeInTheDocument();
  });

  it("does not skip through the queue when Jamendo is down, and can try again", async () => {
    playback = () => unavailable("provider_down");
    const user = userEvent.setup();
    renderAt("/discover/music");
    await user.click(await screen.findByRole("button", { name: "Play all" }));
    expect(await player().findByRole("alert")).toHaveTextContent(/jamendo is not answering/i);
    expect(player().getByRole("link", { name: "Night Drive" })).toBeInTheDocument();
    playback = stream;
    await user.click(player().getByRole("button", { name: "Play" }));
    await waitFor(() => expect(audio.src).toContain("Night%20Drive"));
  });

  it("asks for a click when the browser blocks sound", async () => {
    play.mockRejectedValue(new DOMException("blocked", "NotAllowedError"));
    const user = userEvent.setup();
    renderAt("/discover/music");
    await user.click(await screen.findByRole("button", { name: "Play all" }));
    expect(await player().findByRole("alert")).toHaveTextContent("Press play to start.");
    expect(player().getByRole("button", { name: "Play" })).toBeInTheDocument();
  });

  it("stays where the sliders are put", async () => {
    await start();
    Object.defineProperty(audio, "duration", { value: 200 });
    emit("durationchange");
    for (const [name, value] of [["Position", "90"], ["Volume", "0.5"]] as const) {
      const slider = player().getByRole<HTMLInputElement>("slider", { name });
      // A browser sends `input` and then `change`, reading the value again each time.
      fireEvent.input(slider, { target: { value } });
      expect(slider.value).toBe(value);
      fireEvent(slider, new Event("change", { bubbles: true }));
    }
    expect(audio.currentTime).toBe(90);
    expect(audio.volume).toBe(0.5);
  });

  it("has keyboard shortcuts that leave typing alone and can be switched off", async () => {
    const { user } = await start();
    fireEvent.keyDown(document.body, { key: "n" });
    await waitFor(() => expect(audio.src).toContain("Slow%20Harbour"));
    emit("playing");
    fireEvent.keyDown(document.body, { key: " " });
    expect(player().getByRole("button", { name: "Play" })).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole("combobox"), { key: "p" });
    expect(audio.src).toContain("Slow%20Harbour");

    await user.click(player().getByRole("link", { name: "Now playing and queue" }));
    await user.click(screen.getByRole("checkbox", { name: "Use keyboard shortcuts" }));
    fireEvent.keyDown(document.body, { key: "p" });
    expect(player().getByRole("link", { name: "Slow Harbour" })).toBeInTheDocument();
  });

  it("shows and edits the queue on the Now playing page", async () => {
    const { user, container } = await start();
    await user.click(player().getByRole("link", { name: "Now playing and queue" }));
    await expectNoAxeViolations(container);
    const queue = () =>
      within(screen.getByRole("region", { name: "Queue" }))
        .getAllByRole("listitem")
        .map((item) => TRACKS.find(({ title }) => item.textContent?.includes(title))?.title);
    expect(queue()).toEqual(["Night Drive", "Slow Harbour", "Third Song"]);
    await user.click(screen.getByRole("button", { name: "Move Third Song by Lumen Fields up" }));
    expect(queue()).toEqual(["Night Drive", "Third Song", "Slow Harbour"]);
    await user.click(screen.getByRole("button", { name: "Remove Third Song by Lumen Fields from the queue" }));
    await user.click(screen.getByRole("button", { name: "Clear what comes next" }));
    expect(queue()).toEqual(["Night Drive"]);
  });
});
