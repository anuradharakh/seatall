// Client for the live-chat, friends, groups and voting endpoints (S8).
// `user_id` is a query parameter until real login lands (S12).
import { API_BASE_URL } from "../constants/api";
import { AppNotification, ConvMessage, FriendPerson, MyGroup, Person, PlanSummary, PlanView, Suggestion, VoteSummary } from "../types";

async function call<T>(path: string, userId: string, init?: RequestInit, params: Record<string, string> = {}): Promise<T> {
  const qs = new URLSearchParams({ user_id: userId, ...params }).toString();
  const res = await fetch(`${API_BASE_URL}${path}?${qs}`, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.detail || `Request failed (${res.status})`);
  return body as T;
}

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const getMe = (u: string) =>
  call<Person & { assistant_conversation_id: string | null }>("/api/me", u);
export const getFriends = (u: string) => call<{ friends: FriendPerson[] }>("/api/me/friends", u).then((r) => r.friends);
export const getMyPlans = (u: string) => call<{ plans: PlanSummary[] }>("/api/me/plans", u).then((r) => r.plans);
export const getNotifications = (u: string) =>
  call<{ unread: number; notifications: AppNotification[] }>("/api/me/notifications", u);
// No ids = mark everything read.
export const markNotificationsRead = (u: string, ids?: string[]) =>
  call<{ unread: number }>("/api/me/notifications/read", u, post({ ids: ids ?? null }));
export const getGroups = (u: string) => call<{ groups: MyGroup[] }>("/api/me/groups", u).then((r) => r.groups);
export const searchUsers = (u: string, q: string) =>
  call<{ users: Person[] }>("/api/users/search", u, undefined, { q }).then((r) => r.users);
export const addFriend = (u: string, handle: string) => call<Person>("/api/me/friends", u, post({ handle }));
export const createGroup = (u: string, name: string, memberIds: string[]) =>
  call<MyGroup>("/api/groups", u, post({ name, member_ids: memberIds }));

export const getMessages = (u: string, conversationId: string, before?: number) =>
  call<{ messages: ConvMessage[]; has_more: boolean }>(
    `/api/conversations/${conversationId}/messages`, u, undefined, before ? { before: String(before) } : {});
export const postMessage = (u: string, conversationId: string, text: string) =>
  call<{ message: ConvMessage; created: boolean }>(
    `/api/conversations/${conversationId}/messages`, u,
    post({ text, client_msg_id: uuid(), user_timezone: Intl.DateTimeFormat().resolvedOptions().timeZone }));

export const getPlan = (u: string, planId: string) => call<PlanView>(`/api/plans/${planId}`, u);
export type BookResult = {
  booked: boolean; reason?: string; message?: string; missing?: string[]; alternatives?: string[];
  confirmation?: { summary: string }; confirmation_code?: string; venue_name?: string;
  cancellation_policy?: { fee_cents: number; free_cancellation_hours: number } | null;
};
export type BookOverrides = { date?: string; time?: string; party_size?: number; phone?: string };
// The organizer's Book button: without `confirm` it only says what would be booked.
export const bookPlan = (u: string, planId: string, optionId: string, confirm: boolean, o: BookOverrides = {}) =>
  call<BookResult>(`/api/plans/${planId}/book`, u, post({ option_id: optionId, confirm, ...o }));
export type CancelResult = { cancelled?: boolean; needs_confirmation?: boolean; message: string; fee_cents?: number; reason?: string };
export const cancelBooking = (u: string, planId: string, confirm: boolean) =>
  call<CancelResult>(`/api/plans/${planId}/cancel`, u, { method: "POST" }, { confirm: String(confirm) });

export const castVote = (u: string, planId: string, optionId: string) =>
  call<VoteSummary & { my_vote: string }>(`/api/plans/${planId}/votes`, u, post({ option_id: optionId }));

function uuid(): string {
  const c: any = (globalThis as any).crypto;
  if (c?.randomUUID) return c.randomUUID();
  return "xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx".replace(/[xy]/g, (ch) => {
    const r = (Math.random() * 16) | 0;
    return (ch === "x" ? r : (r & 0x3) | 0x8).toString(16);
  });
}

export const getSuggestions = (u: string) =>
  call<{ suggestions: Suggestion[] }>("/api/me/suggestions", u).then((r) => r.suggestions);
export const resolveSuggestion = (u: string, id: string, accept: boolean) =>
  call<Suggestion>(`/api/me/suggestions/${id}/${accept ? "accept" : "dismiss"}`, u, { method: "POST" });

export type StreetCam = { label: string; distance_m: number; age_min: number; image_path: string };
// Public traffic cameras near the booked venue (street context only). Empty when none is close.
export const getStreetCams = (u: string, planId: string) =>
  call<{ cameras: StreetCam[] }>(`/api/plans/${planId}/street-cams`, u).then((r) => r.cameras);

export type GalleryItem = { image_path: string; credit?: string; label?: string; distance_m?: number; age_min?: number };
export type PlaceGallery = { name: string; address: string | null; maps_url: string | null; photos: GalleryItem[]; cameras: GalleryItem[] };
// Google photos and live street cameras for one option (the place popup).
export const getGallery = (u: string, planId: string, optionId: string) =>
  call<PlaceGallery>(`/api/plans/${planId}/options/${optionId}/gallery`, u);
