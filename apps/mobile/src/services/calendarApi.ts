// Google Calendar connection (S16a): status, connect, disconnect and which calendars count.
// `user_id` is a parameter until real login lands (S12).
import { Linking } from "react-native";

import { API_BASE_URL } from "../constants/api";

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
  fetch(`${API_BASE_URL}/users/${userId}/calendar/status`).then((r) => r.json());

/** Opens Google's consent page; resolves to an error message, or null when it was opened. */
export async function startCalendarConnect(userId: string): Promise<string | null> {
  try {
    const data = await fetch(`${API_BASE_URL}/calendar/google/connect?user_id=${userId}`).then((r) => r.json());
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
  fetch(`${API_BASE_URL}/users/${userId}/calendar/disconnect`, { method: "POST" }).catch(() => {});

export async function getCalendars(userId: string): Promise<GoogleCalendar[]> {
  const res = await fetch(`${API_BASE_URL}/api/me/calendars?user_id=${userId}`);
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || "Couldn't load your calendars");
  return (await res.json()).calendars;
}

export async function selectCalendars(userId: string, calendarIds: string[]): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/api/me/calendars?user_id=${userId}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ calendar_ids: calendarIds }),
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || "Couldn't save that choice");
}
