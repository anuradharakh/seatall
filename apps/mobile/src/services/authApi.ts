// Sign in with an email and a password; the server keeps you signed in with a cookie (S12a). `credentials: "include"` lets the browser
// store and send that cookie to the API, which is on another port.
import { API_BASE_URL } from "../constants/api";

export type SignedIn = { id: string; handle: string; display_name: string; full_name: string };

// Any request that comes back "please sign in" (the session ended) tells the app, which returns to the sign-in screen.
let onSignedOut: (() => void) | null = null;
export const setSignedOutHandler = (fn: (() => void) | null) => { onSignedOut = fn; };
export const notifySignedOut = () => onSignedOut?.();

async function send(path: string, init?: RequestInit) {
  return fetch(`${API_BASE_URL}${path}`, { credentials: "include", headers: { "Content-Type": "application/json" }, ...init });
}

/** The person, or the server's plain message ("Email or password is wrong", or the lock notice). A network failure says so. */
export async function login(email: string, password: string): Promise<{ user: SignedIn } | { error: string }> {
  let res: Response;
  try {
    res = await send("/api/auth/login", { method: "POST", body: JSON.stringify({ email, password }) });
  } catch {
    return { error: "Couldn't reach SeatAll. Check your connection and try again." };
  }
  const body = await res.json().catch(() => ({}));
  if (res.ok && body.user) return { user: body.user as SignedIn };
  return { error: typeof body.detail === "string" ? body.detail : "Couldn't sign in. Please try again." };
}

/** Who the cookie says is signed in, or null (no cookie, expired, or the server is not reachable). */
export async function whoAmI(): Promise<SignedIn | null> {
  try {
    const res = await send("/api/auth/me");
    if (!res.ok) return null;
    return ((await res.json()) as { user: SignedIn }).user;
  } catch {
    return null;
  }
}

export async function logout(): Promise<void> {
  try { await send("/api/auth/logout", { method: "POST" }); } catch { /* the page forgets them either way */ }
}
