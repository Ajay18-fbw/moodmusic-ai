import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { Checkin, CheckinRequest } from "../../api/client";
import { App } from "../../app/App";
import { expectNoAxeViolations } from "../../test/axe";
import { restoreSession, signOut } from "../account/session";
import { describePoint } from "./words";

const USER = { id: "u", email: "sam@example.com", display_name: "Sam", timezone: "UTC", onboarding_completed: true };
const NOTHING_WANTED = { goal: null, valence: null, arousal: null };

let isSignedIn: boolean;
let isSavingOn: boolean;
let canSaveNotes: boolean;
let deleteAfter: string | null;
let checkins: Checkin[];
let calls: { call: string; body: unknown }[];
let failing: Set<string>;

function makeCheckin(id: string, changes: Partial<Checkin> = {}): Checkin {
  return {
    id,
    created_at: "2026-12-30T12:00:00Z",
    valence: 0.5,
    arousal: -0.5,
    energy: null,
    stress: null,
    focus: null,
    labels: [],
    note: null,
    is_note_unreadable: false,
    desired: NOTHING_WANTED,
    activity: null,
    ...changes,
  };
}

function respond(call: string, body: unknown): Response {
  const json = (answer: unknown, status = 200) =>
    new Response(JSON.stringify(answer), { status, headers: { "content-type": "application/json" } });
  const consent = (purpose: string, granted: boolean) => ({
    purpose,
    granted,
    decided_at: null,
    delete_after: purpose === "mood_tracking" ? deleteAfter : null,
  });
  if (failing.has(call)) return json({ type: "x", title: "Problem", status: 503, detail: "Try later." }, 503);
  if (call === "POST /auth/refresh") {
    return isSignedIn
      ? json({ user: USER, access_token: "token", token_type: "Bearer", expires_in: 900 })
      : json({ type: "x", title: "Problem", status: 401 }, 401);
  }
  if (call === "GET /me/consents") {
    const consents = [consent("mood_tracking", isSavingOn), consent("wellbeing_insights", false)];
    return json({ policy_version: "p", consents });
  }
  if (call === "PUT /me/consents/mood_tracking") {
    isSavingOn = (body as { granted: boolean }).granted;
    if (isSavingOn) deleteAfter = null;
    return json(consent("mood_tracking", isSavingOn));
  }
  if (call === "GET /mood-checkins/options") return json({ can_save_notes: canSaveNotes });
  if (call === "GET /mood-checkins") return json({ items: checkins, next_cursor: null });
  if (call === "POST /mood-checkins") {
    const sent = body as CheckinRequest;
    const saved = makeCheckin("new", { ...sent, desired: sent.desired ?? NOTHING_WANTED } as Partial<Checkin>);
    checkins = [saved, ...checkins];
    return json(saved, 201);
  }
  const id = /^\w+ \/mood-checkins\/(\w+)$/.exec(call)?.[1];
  if (call.startsWith("PATCH") && id) {
    const changes = body as Partial<Checkin>;
    const desired = changes.desired ?? NOTHING_WANTED;
    checkins = checkins.map((old) => (old.id === id ? { ...old, ...changes, desired } : old));
    return json(checkins.find((checkin) => checkin.id === id));
  }
  if (call === "DELETE /me/wellbeing") checkins = [];
  if (call.startsWith("DELETE") && id) checkins = checkins.filter((checkin) => checkin.id !== id);
  return new Response(null, { status: 204 });
}

const sent = (method: string) => calls.filter(({ call }) => call.startsWith(`${method} /mood-checkins`));

beforeEach(() => {
  isSignedIn = true;
  isSavingOn = true;
  canSaveNotes = true;
  deleteAfter = null;
  checkins = [];
  calls = [];
  failing = new Set();
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string, init: RequestInit = {}) => {
      const call = `${init.method ?? "GET"} ${url.replace("/api/v1", "")}`;
      const body: unknown = init.body ? JSON.parse(init.body as string) : undefined;
      calls.push({ call, body });
      return Promise.resolve(respond(call, body));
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

async function open(path = "/check-in") {
  await restoreSession();
  window.history.replaceState(null, "", path);
  return render(<App />);
}

const field = () => screen.getByRole("group", { name: "How you feel" });

describe("the words for a place on the field", () => {
  it.each([
    [0, 0, "Neither pleasant nor unpleasant, medium energy"],
    [0.3, -0.5, "A little pleasant, calm"],
    [-0.9, 0.8, "Very unpleasant, very energetic"],
  ])("%s, %s", (valence, arousal, words) => {
    expect(describePoint({ valence, arousal })).toBe(words);
  });
});

describe("mood picker", () => {
  it("moves with the arrow keys and focuses the value that moved", async () => {
    await open();
    const pleasantness = within(field()).getByRole("slider", { name: "Pleasantness" });
    const energy = within(field()).getByRole("slider", { name: "Energy" });
    expect(pleasantness).toHaveAttribute("aria-valuetext", "not set");

    pleasantness.focus();
    await userEvent.keyboard("{ArrowRight}{ArrowRight}{ArrowRight}");
    expect(pleasantness).toHaveFocus();
    expect(pleasantness).toHaveAttribute("aria-valuetext", "a little pleasant, 0.3");
    await userEvent.keyboard("{ArrowDown}");
    expect(energy).toHaveFocus();
    expect(energy).toHaveAttribute("aria-valuetext", "medium energy, -0.1");
    await userEvent.keyboard("{ArrowLeft>20/}");
    expect(pleasantness).toHaveFocus();
    expect(pleasantness).toHaveAttribute("aria-valuetext", "very unpleasant, -1");
  });

  it("follows a drag and stays inside the field", async () => {
    await open();
    vi.spyOn(field(), "getBoundingClientRect").mockReturnValue(new DOMRect(100, 100, 400, 300));
    const at = (type: "pointerDown" | "pointerMove", clientX: number, clientY: number, buttons = 1) =>
      fireEvent(field(), new MouseEvent(type.toLowerCase(), { bubbles: true, clientX, clientY, buttons }));
    const value = (name: string) => within(field()).getByRole("slider", { name }).getAttribute("aria-valuetext");
    at("pointerMove", 300, 250, 0); // only passing over
    expect(value("Pleasantness")).toBe("not set");
    at("pointerDown", 400, 175);
    expect([value("Pleasantness"), value("Energy")]).toEqual(["pleasant, 0.5", "energetic, 0.5"]);
    at("pointerMove", 900, 700);
    expect([value("Pleasantness"), value("Energy")]).toEqual(["very pleasant, 1", "very calm, -1"]);
  });
});

describe("check-in page", () => {
  it("saves a check-in with everything that was filled in", async () => {
    const { container } = await open();
    const save = await screen.findByRole("button", { name: "Save check-in" });
    await userEvent.click(save);
    expect(screen.getByText("First mark how you feel on the field above.")).toBeInTheDocument();
    expect(sent("POST")).toEqual([]);

    within(field()).getByRole("slider", { name: "Energy" }).focus();
    await userEvent.keyboard("{ArrowUp}{ArrowUp}");
    for (const name of ["Tense", "Restless", "Tense", "Relax", "Wind down"]) {
      await userEvent.click(screen.getByRole("button", { name }));
    }
    await userEvent.click(screen.getByText("Add more (optional)"));
    const stress = screen.getByRole("group", { name: /^Stress/ });
    await userEvent.click(within(stress).getByRole("button", { name: "4" }));
    await userEvent.type(await screen.findByLabelText("Note"), "  Long day ");
    await expectNoAxeViolations(container);
    await userEvent.click(save);

    expect(await screen.findByRole("heading", { name: "Check-in saved" })).toHaveFocus();
    expect(screen.getByText(/You want: wind down/)).toBeInTheDocument();
    expect(sent("POST").map(({ body }) => body)).toEqual([
      {
        valence: 0,
        arousal: 0.2,
        labels: ["restless"],
        desired: { goal: "wind_down", valence: null, arousal: null },
        energy: null,
        stress: 4,
        focus: null,
        activity: null,
        note: "Long day",
      },
    ]);
  });

  it("keeps everything on the page while saving is off, and keeps the draft when it is turned on", async () => {
    isSavingOn = false;
    canSaveNotes = false;
    await open();
    expect(await screen.findByText(/Saving is off, so nothing you mark here leaves this page/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Save check-in" })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Note")).not.toBeInTheDocument();
    within(field()).getByRole("slider", { name: "Energy" }).focus();
    await userEvent.keyboard("{ArrowUp}{Enter}");
    fireEvent.submit(field().closest("form")!);
    expect(sent("POST")).toEqual([]);

    await userEvent.click(screen.getByRole("switch", { name: "Save my mood check-ins" }));
    await userEvent.click(await screen.findByRole("button", { name: "Save check-in" }));
    await waitFor(() => expect(sent("POST")).toHaveLength(1));
    expect(sent("POST")[0]?.body).toMatchObject({ arousal: 0.1 });
  });

  it("can be tried without an account, and sends nothing", async () => {
    isSignedIn = false;
    await open();
    within(field()).getByRole("slider", { name: "Energy" }).focus();
    await userEvent.keyboard("{ArrowUp}");
    fireEvent.submit(field().closest("form")!);
    expect(within(screen.getByRole("main")).getByRole("link", { name: "Create an account" })).toBeInTheDocument();
    expect(calls.map(({ call }) => call)).toEqual(["POST /auth/refresh"]);
    await userEvent.click(screen.getByRole("link", { name: "Need support?" }));
    expect(screen.getByRole("link", { name: "Call 14416" })).toHaveAttribute("href", "tel:14416");
  });

  it("keeps the draft when saving fails", async () => {
    failing.add("POST /mood-checkins");
    await open();
    within(field()).getByRole("slider", { name: "Energy" }).focus();
    await userEvent.keyboard("{ArrowUp}");
    await userEvent.click(await screen.findByRole("button", { name: "Save check-in" }));
    expect(await screen.findByText("Try later.")).toBeInTheDocument();
    failing.clear();
    await userEvent.click(screen.getByRole("button", { name: "Save check-in" }));
    expect(await screen.findByRole("heading", { name: "Check-in saved" })).toBeInTheDocument();
  });
});

describe("past check-ins", () => {
  it("lists, corrects and deletes them", async () => {
    checkins = [
      makeCheckin("a", { labels: ["calm"], stress: 2, note: "Walk", desired: { ...NOTHING_WANTED, goal: "focus" } }),
      makeCheckin("b", { created_at: "2026-12-28T12:00:00Z", is_note_unreadable: true }),
    ];
    const { container } = await open("/check-in/past");
    expect(await screen.findByText("Walk")).toBeInTheDocument();
    expect(screen.getByText("Wanted: focus")).toBeInTheDocument();
    expect(screen.getByText("Stress 2 of 5")).toBeInTheDocument();
    expect(within(screen.getByRole("main")).getAllByRole("heading", { level: 2 })).toHaveLength(2);
    await expectNoAxeViolations(container);

    const correct = await screen.findAllByRole("button", { name: /^Correct the check-in/ });
    await userEvent.click(correct[0]!);
    expect(screen.getByRole("button", { name: "Calm" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(screen.getByRole("button", { name: "Happy" }));
    await userEvent.click(screen.getByRole("button", { name: "Save the correction" }));
    expect(await screen.findByText("Calm, Happy")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /^Correct the check-in/ })[0]).toHaveFocus();
    expect(sent("PATCH")[0]?.body).toMatchObject({ labels: ["calm", "happy"], note: "Walk", valence: 0.5 });

    // A note that cannot be read is not wiped by correcting something else.
    await userEvent.click(screen.getAllByRole("button", { name: /^Correct the check-in/ })[1]!);
    await userEvent.click(screen.getByRole("button", { name: "Save the correction" }));
    await waitFor(() => expect(sent("PATCH")).toHaveLength(2));
    expect(sent("PATCH")[1]?.body).not.toHaveProperty("note");

    await userEvent.click((await screen.findAllByRole("button", { name: /^Delete the check-in/ }))[0]!);
    await waitFor(() => expect(screen.queryByText("Walk")).not.toBeInTheDocument());
    await userEvent.click(screen.getByRole("button", { name: "Delete all check-ins…" }));
    await userEvent.click(screen.getByRole("button", { name: "Delete everything" }));
    expect(await screen.findByText("No check-ins are saved.")).toBeInTheDocument();
  });

  it("says when they will be deleted after saving was turned off, and offers to keep them", async () => {
    isSavingOn = false;
    deleteAfter = "2027-01-30T12:00:00Z";
    checkins = [makeCheckin("a")];
    await open("/check-in/past");
    expect(await screen.findByText(/will be deleted after .*2027/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Correct/ })).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("switch", { name: "Save my mood check-ins" }));
    await waitFor(() => expect(screen.queryByText(/will be deleted after/)).not.toBeInTheDocument());
    expect(await screen.findByRole("button", { name: /^Correct/ })).toBeInTheDocument();
  });

  it("asks a guest to sign in", async () => {
    isSignedIn = false;
    await open("/check-in/past");
    expect(within(screen.getByRole("main")).getByRole("link", { name: "Sign in" })).toBeInTheDocument();
  });
});
