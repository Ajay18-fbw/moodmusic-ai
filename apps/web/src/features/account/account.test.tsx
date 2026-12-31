import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { apiGet, type ConsentChoices, type SongMood, type SongReportResponse } from "../../api/client";
import { App } from "../../app/App";
import { expectNoAxeViolations } from "../../test/axe";
import { restoreSession, signOut } from "./session";

const MBID = "11111111-1111-4111-8111-111111111111";
const USER = {
  id: "44444444-4444-4444-8444-444444444444",
  email: "sam@example.com",
  display_name: "Sam",
  timezone: "UTC",
  onboarding_completed: true,
};
const source = {
  name: "musicbrainz" as const,
  label: "MusicBrainz" as const,
  url: "https://musicbrainz.org",
  retrieved_at: "2026-12-22T12:00:00Z",
};
const missing = { status: "not_enough_data", value: null, message: "not enough data yet", source: null } as const;

const CLOSED_UNTIL = "2027-01-03T12:00:00Z";

/** A small stand-in for the API: one account, one song, tokens that can expire. */
class FakeApi {
  hasCookie = false;
  isClosed = false;
  isNew = false;
  consents = { mood_tracking: false, wellbeing_insights: false, product_analytics: false };
  token = 0;
  yours: SongMood | null = null;
  others = { happy: 0, sad: 1, calm: 3, energetic: 0 };
  fail: Record<string, Response> = {};
  calls: string[] = [];
  bodies: unknown[] = [];

  handle = async (url: string, init: RequestInit = {}): Promise<Response> => {
    const path = url.replace("/api/v1", "");
    const call = `${init.method ?? "GET"} ${path}`;
    this.calls.push(call);
    if (init.body) this.bodies.push(JSON.parse(init.body as string));
    const failure = this.fail[call];
    if (failure) {
      delete this.fail[call];
      return failure;
    }
    const headers = init.headers as Record<string, string>;
    if (path.startsWith("/auth/re") || path === "/auth/login" || path === "/auth/deletion/cancel") {
      if (path === "/auth/login" && this.isClosed) return problem(409, { grace_period_ends: CLOSED_UNTIL });
      if (path === "/auth/deletion/cancel") this.isClosed = false;
      if (path === "/auth/refresh") {
        expect(headers["X-Requested-With"]).toBe("moodmusic");
        if (!this.hasCookie) return problem(401);
      }
      this.hasCookie = true;
      this.token += 1;
      if (path === "/auth/register") this.isNew = true;
      return json({ user: { ...USER, onboarding_completed: !this.isNew }, access_token: `token-${this.token}`, token_type: "Bearer", expires_in: 900 });
    }
    if (path === "/auth/logout") {
      this.hasCookie = false;
      return new Response(null, { status: 204 });
    }
    const isSignedIn = headers.Authorization === `Bearer token-${this.token}`;
    if (headers.Authorization && !isSignedIn) return problem(401);
    if (path.endsWith("/mood-rating")) {
      if (!isSignedIn) return problem(401);
      this.yours = init.method === "PUT" ? (JSON.parse(init.body as string) as { mood: SongMood }).mood : null;
      return json({ your_mood_rating: this.yours, listener_mood: this.summary() });
    }
    if (call === "DELETE /me") {
      this.hasCookie = false;
      this.isClosed = true;
      return json({ status: "pending_deletion", grace_period_ends: CLOSED_UNTIL }, 202);
    }
    if (call === "POST /me/onboarding") {
      this.isNew = false;
      this.consents = (JSON.parse(init.body as string) as { consents: ConsentChoices }).consents;
      return json(USER);
    }
    if (path.startsWith("/me/consents")) {
      const purpose = path.split("/")[3] as keyof ConsentChoices | undefined;
      const answer = (name: string, granted: boolean) => ({ purpose: name, granted, decided_at: null });
      if (!purpose) {
        const consents = Object.entries(this.consents).map(([name, granted]) => answer(name, granted));
        return json({ policy_version: "privacy-2026-12", consents });
      }
      this.consents[purpose] = (JSON.parse(init.body as string) as { granted: boolean }).granted;
      return json(answer(purpose, this.consents[purpose]));
    }
    if (call === "POST /me/export") return json({ schema_version: 1, exported_at: "2026-12-27T10:00:00Z" });
    if (path.endsWith("/report")) return json(this.report(isSignedIn));
    return problem(404);
  };

  expireToken() {
    this.token += 1;
  }

  private summary(): SongReportResponse["listener_mood"] {
    const counts = { ...this.others };
    if (this.yours) counts[this.yours] += 1;
    const total = Object.values(counts).reduce((sum, count) => sum + count, 0);
    const isKnown = total >= 5;
    return {
      status: isKnown ? "known" : "not_enough_data",
      message: isKnown ? null : "not enough data yet",
      rating_count: total,
      min_ratings: 5,
      moods: isKnown ? (Object.keys(counts) as SongMood[]).map((mood) => ({ mood, count: counts[mood] })) : [],
    };
  }

  private report(isSignedIn: boolean): SongReportResponse {
    return {
      mbid: MBID,
      artists: [],
      version: null,
      facts: {
        title: { status: "known", value: "Example Song", message: null, source },
        artist: missing,
        album: missing,
        first_release_year: missing,
        duration_ms: missing,
      },
      listener_mood: this.summary(),
      your_mood_rating: isSignedIn ? this.yours : null,
      freshness: "live",
      notice: null,
    };
  }
}

function json(body: unknown, status = 200, headers: Record<string, string> = {}) {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json", ...headers } });
}

function problem(status: number, extra: Record<string, unknown> = {}, headers: Record<string, string> = {}) {
  return json({ type: "https://moodmusic.app/problems/x", title: "Problem", status, ...extra }, status, headers);
}

let api: FakeApi;

function openApp(path: string) {
  window.history.replaceState(null, "", path);
  return render(<App />);
}

beforeEach(() => {
  api = new FakeApi();
  vi.stubGlobal("fetch", vi.fn(api.handle));
});

afterEach(async () => {
  await signOut(); // the session outlives a test, because it belongs to the page
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("rating a song", () => {
  it("leads a visitor from the report through sign-up back to a one-tap rating", async () => {
    const user = userEvent.setup();
    const { container } = openApp(`/songs/${MBID}`);

    expect(await screen.findByText(/4 ratings so far/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Calm" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("link", { name: "Create an account" }));

    await expectNoAxeViolations(container);
    await user.type(screen.getByLabelText("Email"), "sam@example.com");
    await user.type(screen.getByLabelText("Password"), "plum lantern gravel");
    await user.click(screen.getByLabelText("I am 18 or older"));
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("heading", { name: "Welcome, Sam" })).toBeInTheDocument();
    const switches = screen.getAllByRole("switch");
    expect(switches).toHaveLength(3);
    for (const choice of switches) expect(choice).not.toBeChecked();
    await expectNoAxeViolations(container);
    await user.click(screen.getByRole("button", { name: "Save and continue" }));

    const calm = await screen.findByRole("button", { name: "Calm" });
    expect(api.bodies[1]).toEqual({
      consents: { mood_tracking: false, wellbeing_insights: false, product_analytics: false },
    });
    expect(api.bodies[0]).toMatchObject({ email: "sam@example.com", display_name: null, age_confirmed: true });
    await user.click(calm);
    expect(await screen.findByText("Source: 5 ratings by MoodMusic listeners.")).toBeInTheDocument();
    expect(calm).toHaveAttribute("aria-pressed", "true");
    expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual(
      expect.arrayContaining(["Happy0", "Energetic0", "Calm4", "Sad1"]),
    );
    await expectNoAxeViolations(container);

    await user.click(screen.getByRole("button", { name: "Remove my rating" }));
    expect(await screen.findByText(/4 ratings so far/)).toBeInTheDocument();
    expect(calm).toHaveAttribute("aria-pressed", "false");
  });

  it("takes the tap back when saving fails", async () => {
    const user = userEvent.setup();
    api.hasCookie = true;
    await restoreSession();
    openApp(`/songs/${MBID}`);
    const sad = await screen.findByRole("button", { name: "Sad" });
    api.fail[`PUT /songs/${MBID}/mood-rating`] = problem(503);
    await user.click(sad);
    expect(await screen.findByText("Your rating was not saved. Try again.")).toBeInTheDocument();
    expect(sad).toHaveAttribute("aria-pressed", "false");
  });
});

describe("session", () => {
  it("restores the user on a page load before asking for anything else", async () => {
    api.hasCookie = true;
    api.yours = "sad";
    void restoreSession();
    openApp(`/songs/${MBID}`);
    expect(await screen.findByRole("button", { name: "Sad" })).toHaveAttribute("aria-pressed", "true");
    expect(api.calls).toEqual(["POST /auth/refresh", `GET /songs/${MBID}/report`, "GET /me/marks"]);
    expect(screen.getAllByRole("link", { name: /Account: ?Sam/ })[0]).toHaveAttribute("href", "/settings");
  });

  it("renews an expired token once for requests made together", async () => {
    api.hasCookie = true;
    await restoreSession();
    api.expireToken();
    api.calls = [];
    await Promise.all([apiGet(`/songs/${MBID}/report`), apiGet(`/songs/${MBID}/report`)]);
    expect(api.calls.filter((call) => call === "POST /auth/refresh")).toHaveLength(1);
    expect(api.calls).toHaveLength(5);
  });

  it("carries on as a visitor when the session has ended", async () => {
    api.hasCookie = true;
    await restoreSession();
    openApp(`/songs/${MBID}`);
    await screen.findByRole("button", { name: "Sad" });
    api.expireToken();
    api.hasCookie = false;
    await userEvent.click(screen.getByRole("button", { name: "Sad" }));
    expect(await screen.findByRole("link", { name: "Create an account" })).toBeInTheDocument();
  });

  it("signs out from Settings, and says so if that failed", async () => {
    const user = userEvent.setup();
    api.hasCookie = true;
    await restoreSession();
    const { container } = openApp("/settings");
    api.fail["POST /auth/logout"] = problem(503);
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByText(/you are still signed in/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByText("You are not signed in.")).toBeInTheDocument();
    await expectNoAxeViolations(container);
  });
});

describe("privacy choices", () => {
  it("keeps the choices on the welcome screen when saving fails", async () => {
    const user = userEvent.setup();
    api.hasCookie = true;
    api.isNew = true;
    await restoreSession();
    openApp("/welcome");
    await user.click(screen.getByRole("switch", { name: "Save my mood check-ins" }));
    api.fail["POST /me/onboarding"] = problem(503, { detail: "Try later." });
    await user.click(screen.getByRole("button", { name: "Save and continue" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Try later.");
    expect(screen.getByRole("switch", { name: "Save my mood check-ins" })).toBeChecked();
    await user.click(screen.getByRole("button", { name: "Save and continue" }));
    await waitFor(() => expect(window.location.pathname).toBe("/"));
    expect(api.consents).toEqual({ mood_tracking: true, wellbeing_insights: false, product_analytics: false });
  });

  it("asks a visitor to sign in first", async () => {
    openApp("/welcome");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("can be changed in Settings, and shows when that failed", async () => {
    const user = userEvent.setup();
    api.hasCookie = true;
    await restoreSession();
    openApp("/settings");
    const analytics = await screen.findByRole("switch", { name: "Help improve MoodMusic" });
    api.fail["PUT /me/consents/product_analytics"] = problem(503);
    await user.click(analytics);
    expect(await screen.findByText("This change was not saved. Try again.")).toBeInTheDocument();
    expect(analytics).not.toBeChecked();
    await user.click(analytics);
    await waitFor(() => expect(api.consents.product_analytics).toBe(true));
    await waitFor(() => expect(analytics).toHaveAttribute("aria-disabled", "false"));
    expect(analytics).toBeChecked();
    expect(screen.queryByText("This change was not saved. Try again.")).not.toBeInTheDocument();
  });
});

describe("privacy and data", () => {
  async function openSettings() {
    api.hasCookie = true;
    await restoreSession();
    return openApp("/settings");
  }

  it("saves a copy of the user's data as a file", async () => {
    const saved: { name: string; content: Blob }[] = [];
    let content = new Blob();
    vi.stubGlobal(
      "URL",
      Object.assign(URL, {
        createObjectURL: (blob: Blob) => {
          content = blob;
          return "blob:data";
        },
        revokeObjectURL: () => undefined,
      }),
    );
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      saved.push({ name: this.download, content });
    });
    await openSettings();
    await userEvent.click(screen.getByRole("button", { name: "Download" }));
    expect(await screen.findByText(/in your browser's downloads/)).toBeInTheDocument();
    expect(saved).toHaveLength(1);
    expect(saved[0]?.name).toBe("moodmusic-data-2026-12-27.json");
    expect(saved[0]?.content.type).toBe("application/json");
    vi.restoreAllMocks();
  });

  it("deletes the account after a password check, and lets the user come back", async () => {
    const user = userEvent.setup();
    const { container } = await openSettings();
    await user.click(screen.getByRole("button", { name: "Delete account…" }));
    const password = screen.getByLabelText("Your password, to confirm");
    expect(screen.getByRole("form", { name: "Confirm the deletion" })).toHaveFocus();
    await expectNoAxeViolations(container);

    api.fail["DELETE /me"] = problem(422, {
      errors: [{ loc: ["body", "password"], msg: "This is not your password.", code: "wrong_password" }],
    });
    await user.type(password, "wrong");
    await user.click(screen.getByRole("button", { name: "Delete my account" }));
    await waitFor(() => expect(password).toBeInvalid());
    expect(screen.getByText(/Signed in as/)).toBeInTheDocument();

    await user.clear(password);
    await user.type(password, "plum lantern gravel");
    await user.click(screen.getByRole("button", { name: "Delete my account" }));
    const outcome = await screen.findByText(/Your account is closed/);
    expect(outcome).toHaveTextContent("2027");
    expect(outcome).toHaveFocus();
    expect(screen.getByText("You are not signed in.")).toBeInTheDocument();
    expect(api.bodies.at(-1)).toEqual({ password: "plum lantern gravel" });
    await expectNoAxeViolations(container);

    const main = within(screen.getByRole("main"));
    await user.click(main.getByRole("link", { name: "Sign in" }));
    await user.type(main.getByLabelText("Email"), "sam@example.com");
    await user.type(main.getByLabelText("Password"), "plum lantern gravel");
    await user.click(main.getByRole("button", { name: "Sign in" }));
    expect(await main.findByText(/You asked to delete this account/)).toHaveTextContent("2027");
    await expectNoAxeViolations(container);
    await user.click(main.getByRole("button", { name: "Keep my account and sign in" }));
    expect(await main.findByText(/Signed in as/)).toBeInTheDocument();
    expect(main.queryByText(/Your account is closed/)).not.toBeInTheDocument();
  });

  it("deletes nothing when the user decides to keep the account", async () => {
    const user = userEvent.setup();
    await openSettings();
    await user.click(screen.getByRole("button", { name: "Delete account…" }));
    await user.type(screen.getByLabelText("Your password, to confirm"), "plum");
    await user.click(screen.getByRole("button", { name: "Keep it" }));
    expect(screen.queryByLabelText("Your password, to confirm")).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Delete account…" })).toHaveFocus();
    expect(api.calls).not.toContain("DELETE /me");
  });
});

describe("forms", () => {
  async function trySignIn() {
    const user = userEvent.setup();
    const form = screen.getByRole("main");
    await user.type(within(form).getByLabelText("Email"), "sam@example.com");
    await user.type(within(form).getByLabelText("Password"), "wrong password");
    await user.click(within(form).getByRole("button", { name: "Sign in" }));
  }

  it("explains a refused sign-in and keeps what was typed", async () => {
    const { container } = openApp("/sign-in");
    api.fail["POST /auth/login"] = problem(401, { detail: "The email or the password is wrong." });
    await trySignIn();
    expect(await screen.findByRole("alert")).toHaveTextContent("The email or the password is wrong.");
    expect(screen.getByLabelText("Email")).toHaveValue("sam@example.com");
    await expectNoAxeViolations(container);
  });

  it("says how long to wait after too many attempts", async () => {
    openApp("/sign-in");
    api.fail["POST /auth/login"] = problem(429, {}, { "retry-after": "42" });
    await trySignIn();
    expect(await screen.findByRole("alert")).toHaveTextContent("Try again in 42 seconds.");
  });

  it("shows a refused password next to its field", async () => {
    const user = userEvent.setup();
    openApp("/sign-up");
    const message = "This password is too easy to guess.";
    api.fail["POST /auth/register"] = problem(422, {
      errors: [{ loc: ["body", "password"], msg: message, code: "password_too_common" }],
    });
    await user.type(screen.getByLabelText("Email"), "sam@example.com");
    await user.type(screen.getByLabelText("Password"), "password1234");
    await user.click(screen.getByLabelText("I am 18 or older"));
    await user.click(screen.getByRole("button", { name: "Create account" }));
    await waitFor(() => expect(screen.getByLabelText("Password")).toBeInvalid());
    expect(screen.getByLabelText("Password")).toHaveAccessibleDescription(expect.stringContaining(message));
  });
});
