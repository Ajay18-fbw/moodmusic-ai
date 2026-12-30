import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { expectNoAxeViolations } from "../../test/axe";
import { makeTrack } from "../../test/tracks";
import { SongSearchForm } from "./SongSearchForm";

const SONGS = [
  { mbid: "song-1", title: "Tum Hi Ho", artist: "Arijit Singh" },
  { mbid: "song-2", title: "Tum Se Hi", artist: "Mohit Chauhan" },
];

let requests: string[];
let fails: boolean;

beforeEach(() => {
  requests = [];
  fails = false;
  vi.stubGlobal("fetch", (url: string) => {
    requests.push(url);
    if (fails) return Promise.resolve(new Response("{}", { status: 503 }));
    const items = url.includes("/songs/suggestions?") ? SONGS : [makeTrack("Night Drive")];
    const body = JSON.stringify({ items, next_cursor: null });
    return Promise.resolve(new Response(body, { headers: { "content-type": "application/json" } }));
  });
});

afterEach(() => {
  vi.unstubAllGlobals();
});

function Place() {
  const { pathname, search, state } = useLocation();
  return <output>{`${pathname}${search} ${JSON.stringify(state)}`}</output>;
}

function start(props: Parameters<typeof SongSearchForm>[0] = {}) {
  const { container } = render(
    <QueryClientProvider client={new QueryClient()}>
      <MemoryRouter>
        <SongSearchForm {...props} />
        <Place />
      </MemoryRouter>
    </QueryClientProvider>,
  );
  return { container, user: userEvent.setup(), input: screen.getByRole("combobox"), place: screen.getByRole("status") };
}

describe("search suggestions", () => {
  it("offers songs for the typed text and opens the one that is clicked", async () => {
    const { container, user, input, place } = start();
    await user.type(input, " tum  h");
    const list = await screen.findByRole("listbox", { name: "Suggestions" });
    expect(within(list).getAllByRole("option").map((option) => option.textContent)).toEqual([
      "Tum Hi HoArijit Singh",
      "Tum Se HiMohit Chauhan",
    ]);
    expect(input).toHaveAttribute("aria-expanded", "true");
    expect(requests.at(-1)).toBe("/api/v1/songs/suggestions?q=tum+h&limit=6");
    await expectNoAxeViolations(container);

    await user.click(within(list).getByText("Tum Se Hi"));
    expect(place).toHaveTextContent('/songs/song-2 {"query":"tum h"}');
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
  });

  it("waits for a pause in the typing", async () => {
    const { user, input } = start();
    await user.type(input, "tum hi ho");
    await screen.findByRole("listbox");
    expect(requests.length).toBeLessThan("tum hi ho".length - 1);
  });

  it("works with the keyboard", async () => {
    const { user, input, place } = start();
    await user.type(input, "tum");
    await screen.findByRole("listbox");
    await user.keyboard("{ArrowDown}{ArrowDown}");
    expect(input).toHaveAttribute("aria-activedescendant", screen.getByRole("option", { selected: true }).id);
    expect(screen.getByRole("option", { selected: true })).toHaveTextContent("Tum Se Hi");
    await user.keyboard("{ArrowDown}");
    expect(screen.queryByRole("option", { selected: true })).not.toBeInTheDocument();
    await user.keyboard("{ArrowUp}{ArrowUp}{Enter}");
    expect(place).toHaveTextContent("/songs/song-1");
  });

  it("closes on Escape and keeps the text, and Enter still searches", async () => {
    const { user, input, place } = start();
    await user.type(input, "tum");
    await screen.findByRole("listbox");
    await user.keyboard("{Escape}");
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(input).toHaveValue("tum");
    await user.keyboard("{Enter}");
    expect(place).toHaveTextContent("/discover?q=tum");
  });

  it("offers nothing for one letter, for a finished search, or when the request fails", async () => {
    const { user, input } = start({ initialQuery: "tum hi ho" });
    await new Promise((resolve) => setTimeout(resolve, 250));
    await user.clear(input);
    await user.type(input, "t");
    await new Promise((resolve) => setTimeout(resolve, 250));
    expect(requests).toEqual([]);

    fails = true;
    await user.type(input, "um");
    await waitFor(() => expect(requests).toHaveLength(1));
    expect(screen.queryByRole("listbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("offers playable tracks on the music page", async () => {
    const { user, input, place } = start({ action: "/discover/music", suggest: "music" });
    await user.type(input, "night");
    await user.click(await screen.findByRole("option", { name: /Night Drive/ }));
    expect(requests.at(-1)).toBe("/api/v1/search?q=night&limit=6");
    expect(place).toHaveTextContent("/tracks/Night%20Drive");
  });
});
