import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import axe from "axe-core";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AppRoutes } from "./routes";

function renderAt(path: string) {
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter initialEntries={[path]}>
        <AppRoutes />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

async function expectNoAxeViolations(container: HTMLElement) {
  // Colour contrast cannot be computed in jsdom; tokens.test.ts checks it from the palette instead.
  const results = await axe.run(container, { rules: { "color-contrast": { enabled: false } } });
  const summary = results.violations.map((violation) => `${violation.id}: ${violation.help}`);
  expect(summary).toEqual([]);
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("app shell", () => {
  it("renders Home with both navigation landmarks and the player region", () => {
    renderAt("/");

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/music for where you are/i);
    const rail = screen.getByRole("navigation", { name: "Sections" });
    const bar = screen.getByRole("navigation", { name: "Main sections" });
    expect(within(rail).getAllByRole("link")).toHaveLength(8);
    expect(within(bar).getAllByRole("link").map((link) => link.textContent)).toEqual([
      "Home",
      "Discover",
      "Check-in",
      "For You",
      "Library",
    ]);
    expect(screen.getByRole("region", { name: "Player" })).toHaveTextContent("Nothing playing");
  });

  it("marks the current section in navigation", () => {
    renderAt("/insights");
    const rail = screen.getByRole("navigation", { name: "Sections" });
    expect(within(rail).getByRole("link", { name: "Insights" })).toHaveAttribute("aria-current", "page");
    expect(within(rail).getByRole("link", { name: "Home" })).not.toHaveAttribute("aria-current");
  });

  it("navigates between sections and states which milestone builds them", async () => {
    const user = userEvent.setup();
    renderAt("/");

    const rail = screen.getByRole("navigation", { name: "Sections" });
    await user.click(within(rail).getByRole("link", { name: "Discover" }));

    expect(screen.getByRole("heading", { level: 1, name: "Discover" })).toBeInTheDocument();
    expect(screen.getByText("Not built yet · arrives in milestone M1")).toBeInTheDocument();
  });

  it("shows a not-found page for unknown addresses", () => {
    renderAt("/no-such-page");
    expect(screen.getByRole("heading", { level: 1, name: "Page not found" })).toBeInTheDocument();
  });

  it("has a skip link to the main content", () => {
    renderAt("/");
    expect(screen.getByRole("link", { name: "Skip to content" })).toHaveAttribute("href", "#main");
    expect(document.getElementById("main")).not.toBeNull();
  });

  it("has no detectable accessibility violations on Home", async () => {
    const { container } = renderAt("/");
    await expectNoAxeViolations(container);
  });
});

describe("settings: about this build", () => {
  it("shows live version data from the API", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ version: "0.1.0", git_sha: "abc1234", api: "v1" }), {
          status: 200,
          headers: { "content-type": "application/json" },
        }),
      ),
    );
    const { container } = renderAt("/settings");

    expect(await screen.findByText("abc1234")).toBeInTheDocument();
    expect(screen.getByText("connected (v1)")).toBeInTheDocument();
    await expectNoAxeViolations(container);
  });

  it("explains when the API is not reachable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new TypeError("Failed to fetch")));
    renderAt("/settings");

    expect(await screen.findByText(/the api is not reachable/i)).toBeInTheDocument();
  });
});
