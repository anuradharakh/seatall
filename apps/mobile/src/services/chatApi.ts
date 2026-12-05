// Client for the live-chat, friends, groups and voting endpoints (S8).
// Who is asking is the session cookie (S12b), sent with every request; the `userId` argument is kept so screens need no change, but it is not sent.
import { API_BASE_URL } from "../constants/api";
import { notifySignedOut } from "./authApi";
import type { Mood } from "../moods";
import type { PrefField, Prefs } from "../prefs";
import { AppNotification, ConvMessage, CuratedSection, ConversationItem, FriendPerson, MyGroup, Noticed, Person, PlanAgain, PlanRecap, PlanSummary, RecapCandidates, RecapVideo, PlanView, PrivateChat, Suggestion, Together, VoteSummary } from "../types";

async function call<T>(path: string, userId: string, init?: RequestInit, params: Record<string, string> = {}): Promise<T> {
  const qs = new URLSearchParams(params).toString();
  const res = await fetch(`${API_BASE_URL}${path}${qs ? `?${qs}` : ""}`, {
    credentials: "include",
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
  });
  const body = await res.json().catch(() => ({}));
  if (res.status === 401) notifySignedOut();                      // the session ended: back to the sign-in screen
  // `status` lets a screen tell "not yours / gone" (403, 404) from a server it couldn't reach (no status)
  if (!res.ok) throw Object.assign(new Error(body.detail || `Request failed (${res.status})`), { status: res.status });
  return body as T;
}

const post = (body: unknown): RequestInit => ({ method: "POST", body: JSON.stringify(body) });

export const getMe = (u: string) =>
  call<Person & { full_name?: string; assistant_conversation_id: string | null }>("/api/me", u);
// Your own full name and/or @username (B-V1): 409 when the @username is taken, 422 for a bad one.
export const updateMe = (u: string, change: { full_name?: string; handle?: string }) =>
  call<Person & { full_name: string }>("/api/me", u, { method: "PUT", body: JSON.stringify(change) });
export const getFriends = (u: string) => call<{ friends: FriendPerson[] }>("/api/me/friends", u).then((r) => r.friends);
export const getMyPlans = (u: string, past = false, all = false) =>
  call<{ plans: PlanSummary[] }>("/api/me/plans", u, undefined,
    past ? { past: "true" } : all ? { all: "true" } : {}).then((r) => r.plans);
export const getNotifications = (u: string) =>
  call<{ unread: number; notifications: AppNotification[] }>("/api/me/notifications", u);
// No ids = mark everything read.
export const markNotificationsRead = (u: string, ids?: string[]) =>
  call<{ unread: number }>("/api/me/notifications/read", u, post({ ids: ids ?? null }));
export const getGroups = (u: string) => call<{ groups: MyGroup[] }>("/api/me/groups", u).then((r) => r.groups);
export const searchUsers = (u: string, q: string) =>
  call<{ users: Person[] }>("/api/users/search", u, undefined, { q }).then((r) => r.users);
export const addFriend = (u: string, handle: string) => call<Person>("/api/me/friends", u, post({ handle }));
// After a group is made (B-V6): any member adds a friend; the admin hands the role on; anyone leaves (409 with the
// reason when the admin or an open plan's organizer tries).
export const addGroupMember = (u: string, groupId: string, memberId: string) =>
  call<MyGroup>(`/api/groups/${groupId}/members`, u, post({ user_id: memberId }));
export const makeGroupAdmin = (u: string, groupId: string, memberId: string) =>
  call<MyGroup>(`/api/groups/${groupId}/admin`, u, post({ user_id: memberId }));
export const leaveGroup = (u: string, groupId: string) =>
  call<{ left: boolean; declined_plans: string[] }>(`/api/groups/${groupId}/leave`, u, { method: "POST" });
// Rhythm (readiness plan C7, C11): the admin's "we usually meet…", Home's "SeatAll noticed", nights out with a friend.
export const setGroupRhythm = (u: string, groupId: string, r: { frequency: string | null; day?: string | null }) =>
  call<MyGroup>(`/api/groups/${groupId}/rhythm`, u, { method: "PUT", body: JSON.stringify(r) });
// `first`: the "SeatAll noticed" group, so Home's one card can show its events
export const getCurated = (u: string, first?: string) =>
  call<{ status: "ok" | "unavailable"; sections: CuratedSection[] }>("/api/me/curated", u, undefined, first ? { first } : {});
export const getNoticed = (u: string) => call<{ noticed: Noticed[] }>("/api/me/noticed", u).then((r) => r.noticed);
export const getTogether = (u: string, friendId: string) => call<Together>(`/api/me/friends/${friendId}/together`, u);
export const createGroup = (u: string, name: string, memberIds: string[]) =>
  call<MyGroup>("/api/groups", u, post({ name, member_ids: memberIds }));

export const getMessages = (u: string, conversationId: string, before?: number) =>
  call<{ messages: ConvMessage[]; has_more: boolean }>(
    `/api/conversations/${conversationId}/messages`, u, undefined, before ? { before: String(before) } : {});
export const postMessage = (u: string, conversationId: string, text: string, moodId?: string) =>
  call<{ message: ConvMessage; created: boolean }>(
    `/api/conversations/${conversationId}/messages`, u,
    post({ text, client_msg_id: uuid(), user_timezone: Intl.DateTimeFormat().resolvedOptions().timeZone, ...(moodId ? { mood_id: moodId } : {}) }));

export const getPlan = (u: string, planId: string) => call<PlanView>(`/api/plans/${planId}`, u);
// a plain link (the browser downloads the file), not a fetch
export const calendarFileUrl = (u: string, planId: string) =>
  `${API_BASE_URL}/api/plans/${planId}/calendar.ics`;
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

// One budget step for the plan ("Cheaper option"): saved on the plan, so it survives people joining.
export const stepPlanBudget = (u: string, planId: string, direction: "cheaper" | "pricier") =>
  call<{ budget_tier: number; was: number }>(`/api/plans/${planId}/budget/${direction}`, u, post({}));
// "Closer to me": the plan's area becomes the person's home area (null area = none in their profile).
export const setAreaNearMe = (u: string, planId: string) =>
  call<{ area: string | null }>(`/api/plans/${planId}/area/near-me`, u, post({}));
// The person's own answer to a plan (the plan detail's I'm in / Can't make it / Leave).
export const setRsvp = (u: string, planId: string, status: "accepted" | "declined" | "pending") =>
  call<{ status: string }>(`/api/plans/${planId}/rsvp`, u, post({ status }));
// Organizer only: cancel the whole plan (with its booking, when it has one).
export const cancelPlan = (u: string, planId: string, withBooking: boolean, expectedVersion?: number) =>
  call<{ status?: string }>(`/api/plans/${planId}/cancel-plan`, u,
    post({ with_booking: withBooking, expected_version: expectedVersion ?? null }));
// "Suggest a change" (TEST_001 T05): anyone in the plan proposes; the organizer accepts or declines.
export type PlanSuggestion = {
  id: string; kind: "time" | "venue" | "other"; status: "open" | "accepted" | "dismissed"; by: string | null;
  note: string | null; proposed_start_at: string | null; proposed_option_id: string | null;
  proposed_option_name: string | null; created_at: string;
};
export const getPlanSuggestions = (u: string, planId: string) =>
  call<{ suggestions: PlanSuggestion[] }>(`/api/plans/${planId}/suggestions`, u).then((r) => r.suggestions);
export const suggestChange = (u: string, planId: string,
  b: { kind: PlanSuggestion["kind"]; proposed_start_at?: string; proposed_option_id?: string; note?: string }) =>
  call<PlanSuggestion>(`/api/plans/${planId}/suggestions`, u, post(b));
export const decideSuggestion = (u: string, planId: string, id: string, accept: boolean, expectedVersion?: number) =>
  call<{ status: string; version: number }>(`/api/plans/${planId}/suggestions/${id}/${accept ? "accept" : "dismiss"}`, u,
    post({ expected_version: expectedVersion ?? null }));
// Organizer only: move the plan (everyone is asked again).
export const reschedulePlan = (u: string, planId: string, startAt: string, expectedVersion?: number) =>
  call<{ version: number; start_at: string }>(`/api/plans/${planId}/reschedule`, u,
    post({ start_at: startAt, expected_version: expectedVersion ?? null }));
// Organizer only: hand the plan to someone who has accepted (they become the organizer).
export const handOffPlan = (u: string, planId: string, newOrganizerId: string, expectedVersion?: number) =>
  call<{ organizer_id: string; version: number }>(`/api/plans/${planId}/organizer`, u,
    post({ new_organizer_id: newOrganizerId, expected_version: expectedVersion ?? null }));
// Time picker counts (B2): per start time, how many are free; usual times counted apart.
export type FreeTime = { start: string; end: string; label: string; free: number; of: number; fits_usual_times: number; of_usual: number };
export const getFreeTimes = (u: string, planId: string, days = 14) =>
  call<{ times: FreeTime[]; people: number; unknown: number }>(`/api/plans/${planId}/free-times`, u, undefined, { days: String(days) });
// Nearby places with a table (C14): looked up for the plan's day, time and party, nothing saved; a pick adds the place
// to the plan (a guest's pick is also suggested to the organizer).
export type NearbyPlace = { place_id: string; name: string; address?: string; rating?: number; price_level?: string;
  table_check?: { status: string; near?: string | null; times?: string[]; party?: number | null } };
export const getNearby = (u: string, planId: string) =>
  call<{ status: string; venues: NearbyPlace[]; message?: string; date?: string | null; time?: string | null }>(`/api/plans/${planId}/nearby`, u);
export const pickNearby = (u: string, planId: string, placeId: string) =>
  call<{ option_id: string; name: string; suggested: boolean }>(`/api/plans/${planId}/nearby/${encodeURIComponent(placeId)}`, u, post({}));
// Read up to a message (default: the chat's newest); only moves forward (B1).
export const markConversationRead = (u: string, conversationId: string, upTo?: number) =>
  call<{ unread: number; last_read_message_id: number }>(`/api/conversations/${conversationId}/read`, u,
    post({ up_to: upTo ?? null }));
// Your own preferences with their state (B4); a change replaces each given field ([] = none) and `declined`
// marks "prefer not to say".
export const getMyPreferences = (u: string) =>
  call<{ fields: Prefs; choices: { dietary: string[]; preferred_times: string[] } }>("/api/me/preferences", u);
export const saveMyPreferences = (u: string, changes: Partial<Record<PrefField, unknown>>, declined: PrefField[] = [],
  source: "profile" | "onboarding" = "profile") =>
  call<{ fields: Prefs }>("/api/me/preferences", u, { method: "PUT", body: JSON.stringify({ changes, declined, source }) });
// Your saved mood boards (B5): only yours.
export const getMyMoods = (u: string) => call<{ moods: Mood[] }>("/api/me/moods", u).then((r) => r.moods);
export const saveMood = (u: string, m: { title: string; pictures: string[]; vibes: string[]; context?: string | null }) =>
  call<Mood>("/api/me/moods", u, post(m));
export const updateMood = (u: string, id: string, m: { title: string; pictures: string[]; vibes: string[]; context?: string | null }) =>
  call<Mood>(`/api/me/moods/${id}`, u, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify(m) });
export const deleteMood = (u: string, id: string) => call<{ deleted: boolean }>(`/api/me/moods/${id}`, u, { method: "DELETE" });
export const getConversations = (u: string) =>
  call<{ conversations: ConversationItem[] }>("/api/me/conversations", u).then((r) => r.conversations);
export const getPrivateChat = (u: string, planId: string) => call<PrivateChat>(`/api/me/private-chats/${planId}`, u);
export const castVote = (u: string, planId: string, optionId: string) =>
  call<VoteSummary & { my_vote: string }>(`/api/plans/${planId}/votes`, u, post({ option_id: optionId }));
// Organizer only: a bell alert to everyone who hasn't voted (once an hour; the error says when to try again).
export const remindToVote = (u: string, planId: string) =>
  call<{ reminded: number; voted: number; eligible: number }>(`/api/plans/${planId}/remind-votes`, u, post({}));

// A past plan's "Plan it again": SeatAll's line in the group chat, or for your private chat (nothing booked or created)
export const planAgain = (u: string, planId: string) => call<PlanAgain>(`/api/plans/${planId}/again`, u, post({}));

// The recap card of a past plan: made once (a few seconds the first time), then the saved one. getRecap is null while there is none.
export const makeRecap = (u: string, planId: string) => call<PlanRecap>(`/api/plans/${planId}/recap`, u, post({}));
export const getRecap = (u: string, planId: string) =>
  call<PlanRecap>(`/api/plans/${planId}/recap`, u).catch((e: any) => (e?.status === 404 ? null : Promise.reject(e)));

// Draw the card both ways (two pictures, so it costs two; asking again returns the same two), then keep the one that was picked.
export const compareRecap = (u: string, planId: string) => call<RecapCandidates>(`/api/plans/${planId}/recap/compare`, u, post({}));
export const getRecapCandidates = (u: string, planId: string) => call<RecapCandidates>(`/api/plans/${planId}/recap/candidates`, u);
export const pickRecap = (u: string, planId: string, characters: string) =>
  call<PlanRecap>(`/api/plans/${planId}/recap/pick`, u, post({ characters }));

// The card's clip: start it once (about a minute at Veo), then ask how it is going; the check keeps the clip when it is ready.
export const startRecapVideo = (u: string, planId: string) => call<RecapVideo>(`/api/plans/${planId}/recap/video`, u, post({}));
export const getRecapVideo = (u: string, planId: string) => call<RecapVideo>(`/api/plans/${planId}/recap/video`, u);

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
// What SeatAll remembers about you (long-term notes, only you see them) and forgetting one.
export type MemoryNote = { key: string; text: string; kind: string | null; last_used_at: string | null };
export const getMemoryNotes = (u: string) => call<{ notes: MemoryNote[] }>("/api/me/notes", u).then((r) => r.notes);
export const forgetMemoryNote = (u: string, key: string) =>
  call<{ deleted: boolean }>(`/api/me/notes/${encodeURIComponent(key)}`, u, { method: "DELETE" });
