import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FactSource, SongReportResponse, SongSearchResponse } from "../../api/client";
import { AppRoutes } from "../../app/routes";
import { expectNoAxeViolations } from "../../test/axe";
import { formatDuration } from "./format";
import { openInLinks } from "./openIn";

const MBID = "11111111-1111-4111-8111-111111111111";
const ARTIST = { mbid: "22222222-2222-4222-8222-222222222222", name: "Example Singer" };
const source: FactSource = {
  name: "musicbrainz",
  label: "MusicBrainz",
  url: `https://musicbrainz.org/recording/${MBID}`,
  retrieved_at: "2026-12-22T12:00:00Z",
};
const missing = { status: "not_enough_data", value: null, message: "not enough data yet", source: null } as const;

function known<T>(value: T) {
  return { status: "known" as const, value, message: null, source };
}

function searchBody(overrides: Partial<SongSearchResponse> = {}): SongSearchResponse {
  return {
    items: [
      {
        mbid: MBID,
        title: "Example Song",
        artist: "Example Singer",
        artists: [ARTIST],
        version: "live",
        album: null,
        first_release_year: 2013,
        source,
      },
    ],
    freshness: "live",
    retrieved_at: source.retrieved_at,
    notice: null,
    ...overrides,
  };
}

function reportBody(overrides: Partial<SongReportResponse> = {}): SongReportResponse {
  return {
    mbid: MBID,
    artists: [ARTIST],
    version: null,
    facts: {
      title: known("Example Song"),
      artist: known("Example Singer"),
      album: missing,
      first_release_year: known(2013),
      duration_ms: known(261_000),
    },
    listener_mood: {
      status: "not_enough_data",
      message: "not enough data yet",
      rating_count: 1,
      min_ratings: 5,
      moods: [],
    },
    your_mood_rating: null,
    freshness: "live",
    notice: null,
    ...overrides,
  };
}

const staleNotice = { code: "provider_unavailable", message: "This is the copy we saved earlier." } as const;

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });
}

function problem(status: number, extra: Record<string, unknown> = {}, headers: Record<string, string> = {}) {
  return json({ type: "https://moodmusic.app/problems/x", title: "Problem", status, ...extra }, status, headers);
}

function stubApi(...responses: Response[]) {
  const mock = vi.fn<(url: string) => Promise<Response>>();
  for (const response of responses) mock.mockResolvedValueOnce(response);
  // Suggestions are asked for while typing, so they are answered apart from the listed responses.
  vi.stubGlobal("fetch", (url: string) =>
    url.includes("/suggestions?") ? Promise.resolve(json({ items: [] })) : mock(url),
  );
  return mock;
}

function renderAt(path: string) {
  const queryClient = new QueryClient();
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("song search", () => {
  it("goes from a search on Home to a report and back to the results", async () => {
    const user = userEvent.setup();
    const api = stubApi(json(searchBody()), json(reportBody()));
    renderAt("/");

    await user.type(screen.getByRole("combobox"), "  example   song {Enter}");
    await user.click(await screen.findByRole("link", { name: /Example Song/ }));
    expect(await screen.findByRole("heading", { level: 1, name: "Example Song" })).toBeInTheDocument();
    expect(api.mock.calls.map(([url]) => url)).toEqual([
      "/api/v1/songs/search?q=example+song&limit=25",
      `/api/v1/songs/${MBID}/report`,
    ]);

    await user.click(screen.getByRole("link", { name: "Back to results" }));
    expect(await screen.findByRole("heading", { level: 2, name: /1 song for/ })).toBeInTheDocument();
    expect(screen.getByRole("combobox")).toHaveValue("example song");
  });

  it("searches on submit only, and refuses text with nothing to search for", async () => {
    const user = userEvent.setup();
    const api = stubApi();
    renderAt("/discover");

    await user.type(screen.getByRole("combobox"), "?!{Enter}");
    expect(screen.getByRole("alert")).toHaveTextContent("Type at least one letter or digit.");
    expect(api).not.toHaveBeenCalled();
  });

  it("says so when nothing is found", async () => {
    stubApi(json(searchBody({ items: [] })));
    const { container } = renderAt("/discover?q=zzzz");
    expect(await screen.findByRole("heading", { name: /No songs found for/ })).toBeInTheDocument();
    await expectNoAxeViolations(container);
  });

  it("explains a MusicBrainz outage and can try again", async () => {
    const user = userEvent.setup();
    const outage = { reason: "unavailable", provider: "musicbrainz", detail: "It is down. Earlier searches work." };
    stubApi(problem(503, outage, { "retry-after": "30" }), json(searchBody()));
    const { container } = renderAt("/discover?q=example");

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("MusicBrainz is not answering");
    expect(alert).toHaveTextContent("It is down. Earlier searches work. Try again in about 30 seconds.");
    await expectNoAxeViolations(container);

    await user.click(within(alert).getByRole("button", { name: "Try again" }));
    expect(await screen.findByRole("link", { name: /Example Song/ })).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it.each([
    [problem(503, { reason: "busy" }), "Song lookups are busy", true],
    [problem(503, { reason: "not_configured" }), "Song lookups are not set up", false],
    [problem(503, { detail: "The song database is not reachable right now." }), "The song database is not", true],
    [problem(401), "Sign-in is needed", false],
  ])("explains other failures (%#)", async (response, text, canRetry) => {
    stubApi(response);
    renderAt("/discover?q=example");
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(text);
    expect(within(alert).queryAllByRole("button")).toHaveLength(canRetry ? 1 : 0);
  });

  it("marks stored results when MusicBrainz is down", async () => {
    stubApi(json(searchBody({ freshness: "stale", notice: staleNotice })));
    renderAt("/discover?q=example");
    expect(await screen.findByText(staleNotice.message)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Example Song/ })).toBeInTheDocument();
  });
});

describe("song report", () => {
  it("shows each fact with its source, and missing data without a value or source", async () => {
    stubApi(json(reportBody()));
    const { container } = renderAt(`/songs/${MBID}`);

    const table = await screen.findByRole("table", { name: "Facts" });
    const length = within(table).getByRole("row", { name: /Length/ });
    expect(length).toHaveTextContent("4:21");
    expect(within(length).getByRole("link", { name: "MusicBrainz" })).toHaveAttribute("href", source.url);
    const album = within(table).getByRole("row", { name: /Album/ });
    expect(album).toHaveTextContent("not enough data yet");
    expect(within(album).queryByRole("link")).not.toBeInTheDocument();

    const mood = screen.getByRole("region", { name: "How listeners say it feels" });
    expect(mood).toHaveTextContent(/not enough data yet/i);
    await expectNoAxeViolations(container);
  });

  it("shows the saved copy when MusicBrainz is down", async () => {
    stubApi(json(reportBody({ freshness: "stale", notice: staleNotice })));
    renderAt(`/songs/${MBID}`);
    expect(await screen.findByText(staleNotice.message)).toBeInTheDocument();
    expect(screen.getByRole("table", { name: "Facts" })).toBeInTheDocument();
  });

  it("explains an outage when nothing is saved", async () => {
    stubApi(problem(503, { reason: "unavailable", detail: "It is down." }));
    renderAt(`/songs/${MBID}`);
    expect(await screen.findByRole("alert")).toHaveTextContent("MusicBrainz is not answering");
    expect(screen.queryByRole("table")).not.toBeInTheDocument();
  });

  it.each([404, 422])("says the song is not found on %i", async (status) => {
    stubApi(problem(status));
    renderAt("/songs/nope");
    expect(await screen.findByRole("heading", { level: 1, name: "Song not found" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Search for a song" })).toHaveAttribute("href", "/discover");
  });
});

describe("open in links", () => {
  it("escapes the song into every link", () => {
    const links = openInLinks("Rock & Roll / 100%?", "AC#DC");
    expect(links.map(({ service }) => service)).toEqual(["YouTube", "YouTube Music", "Apple Music", "JioSaavn"]);
    for (const { url } of links) expect(url).toMatch(/Rock%20%26%20Roll%20%2F%20100%25%3F%20AC%23DC$/);
  });

  it("copes with an unknown artist", () => {
    expect(openInLinks("Solo", null)[0]?.url).toBe("https://www.youtube.com/results?search_query=Solo");
  });
});

describe("formatDuration", () => {
  it.each([
    [59_600, "1:00"],
    [185_000, "3:05"],
    [3_723_000, "1:02:03"],
  ])("formats %i ms as %s", (milliseconds, text) => {
    expect(formatDuration(milliseconds)).toBe(text);
  });
});
