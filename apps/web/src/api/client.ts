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
export type ListenerMood = components["schemas"]["ListenerMood"];
export type SongMood = components["schemas"]["SongMood"];
export type SongMoodResponse = components["schemas"]["SongMoodResponse"];
export type UserResponse = components["schemas"]["UserResponse"];
export type SessionResponse = components["schemas"]["SessionResponse"];
export type HistoryEntry = components["schemas"]["HistoryEntry"];
export type HistoryResponse = components["schemas"]["HistoryResponse"];
export type PlayReport = components["schemas"]["PlayReport"];
export type PlayResponse = components["schemas"]["PlayResponse"];
export type Checkin = components["schemas"]["Checkin"];
export type CheckinRequest = components["schemas"]["CheckinRequest"];
export type CheckinChange = components["schemas"]["CheckinChange"];
export type CheckinOptions = components["schemas"]["CheckinOptions"];
export type CheckinsResponse = components["schemas"]["CheckinsResponse"];
export type ConsentChoices = components["schemas"]["ConsentChoices"];
export type ConsentResponse = components["schemas"]["ConsentResponse"];
export type ConsentsResponse = components["schemas"]["ConsentsResponse"];
export type AccountExport = components["schemas"]["AccountExport"];
export type DeletionResponse = components["schemas"]["DeletionResponse"];
export type Track = components["schemas"]["Track"];
export type TrackPage = components["schemas"]["TrackPage"];
export type Artist = components["schemas"]["Artist"];
export type Album = components["schemas"]["Album"];
export type Marks = components["schemas"]["Marks"];
export type ItemRef = components["schemas"]["Item"];
export type LibraryItem = components["schemas"]["LibraryItem"];
export type LibraryPage = components["schemas"]["LibraryPage"];
export type Playlist = components["schemas"]["Playlist"];
export type PlaylistChange = components["schemas"]["PlaylistChange"];
export type PlaylistList = components["schemas"]["PlaylistList"];
export type PlaylistSummary = components["schemas"]["PlaylistSummary"];
export type NewPlaylist = components["schemas"]["NewPlaylist"];
export type AddedItems = components["schemas"]["AddedItems"];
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

/** How requests get the access token. Set by the session module, which imports this one. */
export interface TokenSource {
  /** Resolves once it is known whether someone is signed in. */
  current: () => Promise<string | null>;
  /** Called when the server refused `rejected`. Null means nobody is signed in any more. */
  renew: (rejected: string) => Promise<string | null>;
}

let tokens: TokenSource | null = null;

export function setTokenSource(source: TokenSource | null) {
  tokens = source;
}

export function sendRequest(path: string, init: RequestInit, token: string | null = null) {
  return fetch(`${API_BASE}${path}`, {
    ...init,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      ...(token === null ? {} : { Authorization: `Bearer ${token}` }),
      ...init.headers,
    },
  });
}

/** Sends the access token, and renews it once if it has expired. */
async function sendSignedIn(path: string, init: RequestInit): Promise<Response> {
  const token = (await tokens?.current()) ?? null;
  const response = await sendRequest(path, init, token);
  if (response.status !== 401 || token === null || tokens === null) return response;
  return sendRequest(path, init, await tokens.renew(token));
}

export async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    throw new ApiError(response.status, await readProblem(response), readRetryAfter(response));
  }
  return (await response.json()) as T;
}

export async function apiGet<T>(path: string, init: RequestInit = {}): Promise<T> {
  return readJson<T>(await sendSignedIn(path, { ...init, method: "GET" }));
}

export function jsonBody(body: unknown): RequestInit {
  return { body: JSON.stringify(body), headers: { "Content-Type": "application/json" } };
}

function optionalBody(body: unknown): RequestInit {
  return body === undefined ? {} : jsonBody(body);
}

export async function apiPut<T>(path: string, body: unknown): Promise<T> {
  return readJson<T>(await sendSignedIn(path, { ...jsonBody(body), method: "PUT" }));
}

export async function apiPatch<T>(path: string, body: unknown): Promise<T> {
  return readJson<T>(await sendSignedIn(path, { ...jsonBody(body), method: "PATCH" }));
}

export async function apiPost<T>(path: string, body?: unknown): Promise<T> {
  return readJson<T>(await sendSignedIn(path, { ...optionalBody(body), method: "POST" }));
}

export async function apiDelete<T>(path: string, body?: unknown): Promise<T> {
  return readJson<T>(await sendSignedIn(path, { ...optionalBody(body), method: "DELETE" }));
}

/** For requests that are answered without content. */
export async function apiSend(
  method: "PUT" | "PATCH" | "DELETE",
  path: string,
  body?: unknown,
  init: RequestInit = {},
): Promise<void> {
  const response = await sendSignedIn(path, { ...init, ...optionalBody(body), method });
  if (!response.ok) await readJson(response);
}
