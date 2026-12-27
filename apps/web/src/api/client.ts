/**
 * Thin typed fetch wrapper. All requests are same-origin (`/api/v1/...`).
 * Errors arrive as RFC 9457 problem details and are surfaced as `ApiError`.
 */
import type { components } from "./schema";

export const API_BASE = "/api/v1";

export type VersionResponse = components["schemas"]["VersionResponse"];
export type HealthResponse = components["schemas"]["HealthResponse"];
export type SongSearchResponse = components["schemas"]["SongSearchResponse"];
export type SongSuggestions = components["schemas"]["SongSuggestions"];
export type SongSummary = components["schemas"]["SongSummary"];
export type SongReportResponse = components["schemas"]["SongReportResponse"];
export type SongVideosResponse = components["schemas"]["SongVideos"] | components["schemas"]["NoSongVideos"];
export type FactSource = components["schemas"]["FactSource"];
export type Track = components["schemas"]["Track"];
export type TrackPage = components["schemas"]["TrackPage"];
export type Artist = components["schemas"]["Artist"];
export type Album = components["schemas"]["Album"];
export type LabelList = components["schemas"]["LabelList"];
export type Attribution = components["schemas"]["Attribution"];
export type Playback = components["schemas"]["StreamPlayback"] | components["schemas"]["UnavailablePlayback"];
export type Notice = components["schemas"]["Notice"];

export interface Problem {
  type: string;
  title: string;
  status: number;
  detail?: string;
  instance?: string;
  request_id?: string | null;
  [extra: string]: unknown;
}

export class ApiError extends Error {
  readonly status: number;
  readonly problem: Problem | null;
  /** From the `Retry-After` header, when the server sent a number of seconds. */
  readonly retryAfterSeconds: number | null;

  constructor(status: number, problem: Problem | null, retryAfterSeconds: number | null = null) {
    super(problem?.detail ?? problem?.title ?? `Request failed with status ${status}`);
    this.name = "ApiError";
    this.status = status;
    this.problem = problem;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

function isProblem(value: unknown): value is Problem {
  return (
    typeof value === "object" &&
    value !== null &&
    typeof (value as Problem).type === "string" &&
    typeof (value as Problem).title === "string" &&
    typeof (value as Problem).status === "number"
  );
}

async function readProblem(response: Response): Promise<Problem | null> {
  if (!response.headers.get("content-type")?.includes("json")) return null;
  try {
    const body: unknown = await response.json();
    return isProblem(body) ? body : null;
  } catch {
    return null;
  }
}

function readRetryAfter(response: Response): number | null {
  const value = response.headers.get("retry-after")?.trim() ?? "";
  return /^\d+$/.test(value) ? Number(value) : null;
}

export async function apiGet<T>(path: string, init: RequestInit = {}): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    ...init,
    method: "GET",
    credentials: "same-origin",
    headers: { Accept: "application/json", ...init.headers },
  });
  if (!response.ok) {
    throw new ApiError(response.status, await readProblem(response), readRetryAfter(response));
  }
  return (await response.json()) as T;
}
