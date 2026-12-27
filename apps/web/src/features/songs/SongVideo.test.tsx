import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { SongVideosResponse } from "../../api/client";
import { expectNoAxeViolations } from "../../test/axe";
import { makeTrack } from "../../test/tracks";
import { usePlayer } from "../player/context";
import { PlayerProvider } from "../player/PlayerProvider";
import { SongVideo } from "./SongVideo";

const VIDEOS: SongVideosResponse = {
  kind: "videos",
  items: [
    { video_id: "official01", title: "Example Song | Official", channel: "Example Label", duration_ms: 261_000 },
    { video_id: "cover_0001", title: "Example Song (cover)", channel: "Someone", duration_ms: null },
  ],
};

let body: SongVideosResponse;
let api: ReturnType<typeof vi.fn<(url: string) => Promise<Response>>>;
let audio: HTMLAudioElement;

beforeEach(() => {
  body = VIDEOS;
  api = vi.fn((url: string) => {
    const answer = url.includes("/playback")
      ? { kind: "stream", url: "https://x.jamendo.com/1", mime: "audio/mpeg", attribution: makeTrack("a").attribution }
      : body;
    return Promise.resolve(
      new Response(JSON.stringify(answer), { status: 200, headers: { "content-type": "application/json" } }),
    );
  });
  vi.stubGlobal("fetch", api);
  const RealAudio = globalThis.Audio;
  vi.stubGlobal(
    "Audio",
    vi.fn(function () {
      audio = new RealAudio();
      return audio;
    }),
  );
  Element.prototype.scrollIntoView = vi.fn();
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function Jamendo() {
  const { play, phase } = usePlayer();
  return (
    <button type="button" onClick={() => play([makeTrack("a")])}>
      Jamendo is {phase}
    </button>
  );
}

function renderVideo() {
  return render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <PlayerProvider>
          <SongVideo mbid="song-1" title="Example Song" />
          <Jamendo />
        </PlayerProvider>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const playButton = () => screen.findByRole("button", { name: "Play Example Song with YouTube" });

describe("playing a song with YouTube", () => {
  it("loads nothing before the button is pressed, and names YouTube's terms", async () => {
    renderVideo();
    await playButton();
    expect(api).not.toHaveBeenCalled();
    expect(document.querySelector("iframe")).toBeNull();
    expect(screen.getByRole("link", { name: "YouTube Terms of Service" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Google Privacy Policy" })).toBeInTheDocument();
  });

  it("shows YouTube's player, and other videos to choose from", async () => {
    const user = userEvent.setup();
    const { container } = renderVideo();
    await user.click(await playButton());
    const frame = await screen.findByTitle("YouTube player: Example Song | Official");
    expect(frame).toHaveAttribute("src", expect.stringContaining("https://www.youtube-nocookie.com/embed/official01?"));
    expect(frame).toHaveAttribute("referrerpolicy", "strict-origin-when-cross-origin");
    await expectNoAxeViolations(container);

    expect(screen.getByText(/player is loading/)).toBeInTheDocument();
    fireEvent.load(frame);
    expect(screen.queryByText(/player is loading/)).not.toBeInTheDocument();

    await user.click(screen.getByText(/not the right song/i));
    await user.click(within(screen.getByRole("list")).getByRole("button", { name: /cover/ }));
    expect(screen.getByTitle("YouTube player: Example Song (cover)")).toBeInTheDocument();
    expect(screen.getByText(/player is loading/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Watch on YouTube" })).toHaveAttribute(
      "href",
      "https://www.youtube.com/watch?v=cover_0001",
    );
    expect(api).toHaveBeenCalledTimes(1);
  });

  it("never lets the video and the player bar sound together", async () => {
    const user = userEvent.setup();
    renderVideo();
    await user.click(screen.getByRole("button", { name: /Jamendo is/ }));
    await waitFor(() => expect(audio.src).toContain("jamendo"));
    act(() => void audio.dispatchEvent(new Event("playing")));
    await user.click(await playButton());
    expect(screen.getByRole("button", { name: "Jamendo is paused" })).toBeInTheDocument();
    expect(await screen.findByTitle(/YouTube player/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Jamendo is paused" }));
    expect(screen.queryByTitle(/YouTube player/)).not.toBeInTheDocument();
  });

  it.each([
    ["not_found", /found no video/],
    ["quota_used_up", /today’s YouTube searches are used up/],
    ["provider_down", /not answering/],
    ["not_configured", /not set up/],
  ] as const)("explains %s and can try again", async (reason, message) => {
    body = { kind: "unavailable", reason };
    const user = userEvent.setup();
    renderVideo();
    await user.click(await playButton());
    expect(await screen.findByRole("alert")).toHaveTextContent(message);
    body = VIDEOS;
    await user.click(await playButton());
    expect(await screen.findByTitle(/YouTube player/)).toBeInTheDocument();
  });
});
