import { afterEach, describe, expect, it, vi } from "vitest";

import { ApiError, apiGet } from "./client";

function jsonResponse(body: unknown, status: number, contentType = "application/json") {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": contentType } });
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("apiGet", () => {
  it("requests same-origin /api/v1 paths and returns JSON", async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ status: "ok" }, 200));
    vi.stubGlobal("fetch", fetchMock);

    await expect(apiGet("/healthz")).resolves.toEqual({ status: "ok" });
    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toBe("/api/v1/healthz");
    expect(init.credentials).toBe("same-origin");
  });

  it("turns problem details into an ApiError", async () => {
    const problem = {
      type: "https://moodmusic.app/problems/not-found",
      title: "Not Found",
      status: 404,
      request_id: "0193f1d9-7c1e-7a55-9d1c-4e5d0f6a1b22",
    };
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(jsonResponse(problem, 404, "application/problem+json")));

    const error = await apiGet("/missing").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).status).toBe(404);
    expect((error as ApiError).problem?.request_id).toBe(problem.request_id);
  });

  it("copes with non-JSON error bodies", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("Bad gateway", { status: 502 })));

    const error = await apiGet("/version").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(ApiError);
    expect((error as ApiError).problem).toBeNull();
    expect((error as ApiError).message).toBe("Request failed with status 502");
  });
});
