// One live stream (SSE) per browser tab, shared by every screen that wants messages.
// The browser reconnects by itself and sends Last-Event-ID, so missed messages are replayed.
import { API_BASE_URL } from "../constants/api";
import { ConvMessage } from "../types";

type Listener = (m: ConvMessage) => void;

let source: EventSource | null = null;
let streamUser: string | null = null;
const listeners = new Set<Listener>();

function open(userId: string) {
  if (typeof EventSource === "undefined") return; // the app ships as a web app
  source = new EventSource(`${API_BASE_URL}/api/me/stream`, { withCredentials: true });      // the session cookie says who
  streamUser = userId;
  source.onmessage = (e) => {
    try {
      const message: ConvMessage = JSON.parse(e.data);
      listeners.forEach((fn) => fn(message));
    } catch {
      /* ignore a malformed event */
    }
  };
}

function close() {
  source?.close();
  source = null;
  streamUser = null;
}

/** Listen to every message for this user; returns the unsubscribe function. */
export function subscribe(userId: string, fn: Listener): () => void {
  if (streamUser && streamUser !== userId) close();
  if (!source) open(userId);
  listeners.add(fn);
  return () => {
    listeners.delete(fn);
    if (listeners.size === 0) close();
  };
}
