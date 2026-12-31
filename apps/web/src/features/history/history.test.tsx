import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { HistoryEntry } from "../../api/client";
import { App } from "../../app/App";
import { expectNoAxeViolations } from "../../test/axe";
import { makeTrack } from "../../test/tracks";
import { restoreSession, signOut } from "../account/session";
import { historyPath } from "./api";

const USER = { id: "u", email: "sam@example.com", display_name: "Sam", timezone: "UTC", onboarding_completed: true };
const MBID = "11111111-1111-4111-8111-111111111111";

function entry(id: number, changes: Partial<HistoryEntry> = {}): HistoryEntry {
  return {
    id,
    started_at: "2026-12-30T12:00:00Z",
    ms_played: 214_000,
    end_reason: "completed",
    completed: true,
    track: makeTrack(`Song ${id}`),
    song: null,
    ...changes,
  };
}

let hasCookie: boolean;
let entries: HistoryEntry[];
let calls: string[];
let failing: Set<string>;
let audio: HTMLAudioElement;

function respond(call: string): Response {
  const json = (body: unknown, status = 200) =>
    new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
  if (failing.has(call)) return json({ type: "x", title: "Problem", status: 503 }, 503);
  if (call === "POST /auth/refresh") {
    return hasCookie
      ? json({ user: USER, access_token: "token", token_type: "Bearer", expires_in: 900 })
      : json({ type: "x", title: "Problem", status: 401 }, 401);
  }
  if (call.startsWith("GET /me/history")) {
    const skippedOnly = call.includes("filter=skipped");
    const items = entries.filter((item) => !skippedOnly || item.end_reason === "skipped");
    return json({ items, next_cursor: null });
  }
  if (call === "DELETE /me/history") entries = [];
  const deleted = /^DELETE \/me\/history\/(\d+)$/.exec(call)?.[1];
  if (deleted) entries = entries.filter(({ id }) => id !== Number(deleted));
  if (call === "POST /plays") return json({ id: 7, started_at: "2026-12-31T00:00:00Z" }, 201);
  if (call.endsWith("/playback")) {
    const { attribution } = makeTrack("x");
    return json({ kind: "stream", url: "https://x.jamendo.com/1", mime: "audio/mpeg", attribution });
  }
  return new Response(null, { status: 204 });
}

/** Moves the fake audio on, as if the listener heard it. */
function hear(from: number, to: number) {
  for (let second = from; second <= to; second += 1) {
    audio.currentTime = second;
    fireEvent.timeUpdate(audio);
  }
}

const reports = () => calls.filter((call) => call.startsWith("PATCH"));

beforeEach(() => {
  hasCookie = true;
  entries = [];
  calls = [];
  failing = new Set();
  const RealAudio = globalThis.Audio;
  vi.stubGlobal(
    "Audio",
    vi.fn(function () {
      audio = new RealAudio();
      return audio;
    }),
  );
  vi.spyOn(HTMLMediaElement.prototype, "play").mockResolvedValue(undefined);
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init: RequestInit = {}) => {
      const call = `${init.method ?? "GET"} ${url.replace("/api/v1", "")}`;
      calls.push(init.method === "PATCH" ? `${call} ${init.body as string}` : call);
      return Promise.resolve(respond(call));
    }),
  );
});

afterEach(async () => {
  failing = new Set();
  await signOut();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  window.history.replaceState(null, "", "/");
});

async function open(path = "/history") {
  await restoreSession();
  window.history.replaceState(null, "", path);
  return render(<App />);
}

describe("history page", () => {
  it("tells tracks, songs and outcomes apart", async () => {
    entries = [
      entry(4, { track: null, song: { mbid: MBID, title: "Famous Song", artist: "Star" }, ms_played: null, end_reason: null, completed: false }),
      entry(3, { ms_played: 12_000, end_reason: "skipped", completed: false }),
      entry(2, { track: null, ms_played: 60_000, end_reason: "stopped", completed: false }),
      entry(5, { ms_played: 0, end_reason: null, completed: false }),
      entry(1, { started_at: "2026-12-28T12:00:00Z" }),
    ];
    const { container } = await open();
    expect(await screen.findByRole("link", { name: "Famous Song" })).toHaveAttribute("href", `/songs/${MBID}`);
    expect(screen.getByText(/On YouTube/)).toBeInTheDocument();
    expect(screen.getByText(/Skipped after 0:12/)).toBeInTheDocument();
    expect(screen.getByText("A track that is no longer in the catalogue")).toBeInTheDocument();
    expect(screen.getByText(/· Started/)).toBeInTheDocument();
    expect(screen.getByText(/· Finished/)).toBeInTheDocument();
    expect(within(screen.getByRole("main")).getAllByRole("heading", { level: 2 })).toHaveLength(2);
    await expectNoAxeViolations(container);

    await userEvent.selectOptions(screen.getByLabelText("Show"), "Skipped");
    await waitFor(() => expect(screen.queryByText("Famous Song")).not.toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Song 3" })).toBeInTheDocument();
  });

  it("deletes one entry, and says so if that failed", async () => {
    entries = [entry(2), entry(1)];
    await open();
    const button = await screen.findByRole("button", { name: /Delete Song 2/ });
    failing.add("DELETE /me/history/2");
    await userEvent.click(button);
    expect(await screen.findByText("This entry was not deleted. Try again.")).toBeInTheDocument();
    failing.clear();
    await userEvent.click(button);
    await waitFor(() => expect(button).not.toBeInTheDocument());
    expect(screen.getByRole("link", { name: "Song 1" })).toBeInTheDocument();
  });

  it("asks before it deletes everything", async () => {
    entries = [entry(1)];
    await open();
    await userEvent.click(await screen.findByRole("button", { name: "Delete all history…" }));
    await userEvent.click(screen.getByRole("button", { name: "Keep it" }));
    expect(calls).not.toContain("DELETE /me/history");
    await userEvent.click(screen.getByRole("button", { name: "Delete all history…" }));
    await userEvent.click(screen.getByRole("button", { name: "Delete everything" }));
    expect(await screen.findByText(/Nothing here yet/)).toBeInTheDocument();
  });

  it("invites visitors to sign in", async () => {
    hasCookie = false;
    await open();
    expect(await screen.findByText(/nothing you play is remembered/)).toBeInTheDocument();
    expect(calls.some((call) => call.includes("/me/history"))).toBe(false);
  });

  it("sends whole local days", () => {
    const path = historyPath({ outcome: "completed", fromDay: "2026-12-31", toDay: "2026-12-31" }, "9");
    const search = new URLSearchParams(path.split("?")[1]);
    const [from, to] = [search.get("from"), search.get("to")].map((value) => new Date(value ?? "").getTime());
    expect(from).toBe(new Date(2026, 11, 31).getTime());
    expect(to).toBe(new Date(2027, 0, 1).getTime());
    expect([search.get("filter"), search.get("cursor")]).toEqual(["completed", "9"]);
    expect(historyPath({ outcome: "", fromDay: "", toDay: "" }, null)).toBe("/me/history");
  });
});

describe("remembering plays", () => {
  const starts = () => calls.filter((call) => call === "POST /plays");

  async function playFirst() {
    entries = [entry(2), entry(1)];
    await open();
    await userEvent.click(await screen.findByRole("button", { name: /Play Song 2/ }));
    await waitFor(() => expect(audio).toHaveAttribute("src"));
    fireEvent.playing(audio);
    await waitFor(() => expect(starts()).toHaveLength(1));
  }

  it("counts what was heard, not what was jumped over", async () => {
    await playFirst();
    hear(0, 10);
    fireEvent.seeking(audio);
    audio.currentTime = 100;
    fireEvent.timeUpdate(audio);
    fireEvent.seeked(audio);
    hear(100, 105);
    fireEvent.pause(audio);
    fireEvent.playing(audio); // still the same play
    await userEvent.click(screen.getByRole("button", { name: /Play Song 1/ }));
    await waitFor(() => expect(reports()).toEqual(['PATCH /plays/7 {"ms_played":15000,"end_reason":"skipped"}']));
    expect(starts()).toHaveLength(1);
  });

  it("reports on the way, at the end, and starts anew after that", async () => {
    await playFirst();
    hear(0, 31);
    await waitFor(() => expect(reports()).toEqual(['PATCH /plays/7 {"ms_played":30000}']));
    fireEvent.ended(audio);
    await waitFor(() => expect(reports()[1]).toBe('PATCH /plays/7 {"ms_played":31000,"end_reason":"completed"}'));
    fireEvent.playing(audio);
    await waitFor(() => expect(starts()).toHaveLength(2));
    fireEvent(window, new Event("pagehide"));
    await waitFor(() => expect(reports()[2]).toContain('"end_reason":"stopped"'));
  });

  it("remembers nothing after signing out", async () => {
    await playFirst();
    hear(0, 5);
    await signOut();
    calls = [];
    hear(5, 60);
    fireEvent.ended(audio);
    fireEvent.playing(audio);
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(calls.filter((call) => call.includes("/plays"))).toEqual([]);
  });
});
