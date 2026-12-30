/**
 * Who is signed in. The access token lives only in this module's memory (ADR-006); the refresh
 * token is an HttpOnly cookie that no script can read.
 */
import { useSyncExternalStore } from "react";

import {
  apiDelete,
  ApiError,
  apiPost,
  type ConsentChoices,
  type DeletionResponse,
  jsonBody,
  readJson,
  sendRequest,
  type SessionResponse,
  setTokenSource,
  type UserResponse,
} from "../../api/client";

export type Session =
  | { status: "restoring" | "signed-out"; user: null }
  | { status: "signed-in"; user: UserResponse };

const SIGNED_OUT: Session = { status: "signed-out", user: null };
/** The API accepts the cookie only with this header, which other sites cannot send. */
const FROM_APP = { "X-Requested-With": "moodmusic" };

let session: Session = SIGNED_OUT;
let accessToken: string | null = null;
let renewal: Promise<string | null> | null = null;
const storeListeners = new Set<() => void>();
const userListeners = new Set<() => void>();

function setSession(next: Session, token: string | null) {
  const previous = session;
  session = next;
  accessToken = token;
  for (const listener of storeListeners) listener();
  if (previous.status !== "restoring" && previous.user?.id !== next.user?.id) {
    for (const listener of userListeners) listener();
  }
}

function signedIn(answer: SessionResponse): string {
  setSession({ status: "signed-in", user: answer.user }, answer.access_token);
  return answer.access_token;
}

/** A refresh token works once, so tabs that share the cookie must take turns. */
async function oneTabAtATime<T>(work: () => Promise<T>): Promise<T> {
  return "locks" in navigator ? await navigator.locks.request("moodmusic-session", work) : work();
}

function renew(): Promise<string | null> {
  renewal ??= oneTabAtATime(async () => {
    const response = await sendRequest("/auth/refresh", { method: "POST", headers: FROM_APP });
    if (response.status === 401) {
      setSession(SIGNED_OUT, null);
      return null;
    }
    return signedIn(await readJson<SessionResponse>(response));
  }).finally(() => {
    renewal = null;
  });
  return renewal;
}

/** Called once at start-up: a page load starts without an access token. */
export async function restoreSession(): Promise<void> {
  setSession({ status: "restoring", user: null }, null);
  try {
    await renew();
  } catch {
    setSession(SIGNED_OUT, null); // The API is unreachable; the cookie is kept for the next load.
  }
}

setTokenSource({
  current: async () => {
    if (session.status === "restoring") await renewal?.catch(() => null);
    return accessToken;
  },
  // Another request may have renewed the token while this one was on its way.
  renew: async (rejected) => (accessToken !== rejected ? accessToken : renew()),
});

export interface Registration {
  email: string;
  password: string;
  display_name: string | null;
  age_confirmed: boolean;
}

export async function register(details: Registration): Promise<void> {
  const body = { ...details, timezone: browserTimezone() };
  const response = await sendRequest("/auth/register", { method: "POST", ...jsonBody(body) });
  signedIn(await readJson<SessionResponse>(response));
}

export async function signIn(email: string, password: string): Promise<void> {
  const response = await sendRequest("/auth/login", { method: "POST", ...jsonBody({ email, password }) });
  signedIn(await readJson<SessionResponse>(response));
}

/** Opens an account that is waiting for its deletion again, and signs in. */
export async function keepAccount(email: string, password: string): Promise<void> {
  const response = await sendRequest("/auth/deletion/cancel", { method: "POST", ...jsonBody({ email, password }) });
  signedIn(await readJson<SessionResponse>(response));
}

/** Saves the privacy choices of the welcome screen, which is then not shown again. */
export async function finishWelcome(consents: ConsentChoices): Promise<void> {
  const user = await apiPost<UserResponse>("/me/onboarding", { consents });
  if (session.user?.id === user.id) setSession({ status: "signed-in", user }, accessToken);
}

/** Ends every session of the user. Returns until when the deletion can be cancelled. */
export async function deleteAccount(password: string): Promise<string> {
  const { grace_period_ends } = await apiDelete<DeletionResponse>("/me", { password });
  setSession(SIGNED_OUT, null);
  return grace_period_ends;
}

/** Throws if the server did not confirm, because then the cookie would still be valid. */
export async function signOut(): Promise<void> {
  await oneTabAtATime(async () => {
    const response = await sendRequest("/auth/logout", { method: "POST", headers: FROM_APP });
    if (!response.ok) throw new ApiError(response.status, null);
  });
  setSession(SIGNED_OUT, null);
}

function browserTimezone(): string {
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  return zone && zone !== "Etc/Unknown" ? zone : "UTC";
}

function subscribe(listener: () => void) {
  storeListeners.add(listener);
  return () => void storeListeners.delete(listener);
}

export function useSession(): Session {
  return useSyncExternalStore(subscribe, () => session);
}

/** Runs when a different user, or nobody, is signed in. Not when a page load restores the user. */
export function onUserChange(listener: () => void) {
  userListeners.add(listener);
  return () => void userListeners.delete(listener);
}
