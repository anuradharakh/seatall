// Google Calendar connection (S16a): status, connect, disconnect and which calendars count.
// Who is asking is the session cookie (S12b); the routes with a person in the path only answer for yourself.
import { Linking } from "react-native";

import { API_BASE_URL } from "../constants/api";
import { notifySignedOut } from "./authApi";

const withCookie = (init: RequestInit = {}): RequestInit => ({ credentials: "include", ...init });
async function ask(path: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(`${API_BASE_URL}${path}`, withCookie(init));
  if (res.status === 401) notifySignedOut();
  return res;
}

export type CalendarStatus = {
  connected: boolean;
  status: "none" | "active" | "expired" | "revoked";
  needs_reconnect: boolean;
  email?: string | null;
  selected_calendar_ids: string[];
  last_synced_at?: string | null;
  configured: boolean;
};

export type GoogleCalendar = { id: string; summary: string; primary: boolean; selected: boolean };

export const getCalendarStatus = (userId: string): Promise<CalendarStatus> =>
  ask(`/users/${userId}/calendar/status`).then((r) => r.json());

/** Opens Google's consent page; resolves to an error message, or null when it was opened. */
export async function startCalendarConnect(userId: string): Promise<string | null> {
  try {
    const data = await ask("/calendar/google/connect").then((r) => r.json());
    if (data.auth_url) {
      Linking.openURL(data.auth_url);
      return null;
    }
    return data.error || "Calendar sync isn't configured on the server.";
  } catch {
    return "Couldn't reach the server.";
  }
}

export const disconnectCalendar = (userId: string) =>
  ask(`/users/${userId}/calendar/disconnect`, { method: "POST" }).catch(() => {});

export async function getCalendars(userId: string): Promise<GoogleCalendar[]> {
  const res = await ask("/api/me/calendars");
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || "Couldn't load your calendars");
  return (await res.json()).calendars;
}

export async function selectCalendars(userId: string, calendarIds: string[]): Promise<void> {
  const res = await ask("/api/me/calendars", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ calendar_ids: calendarIds }),
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || "Couldn't save that choice");
}
