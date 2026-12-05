export type User = {
  user_id: string;
  name: string;
  email?: string;
  member_type: string;
  account_label?: string;
  last_name?: string | null;
  preferences?: {
    cuisines?: string[];
    dietary?: string[];
    budget_per_person?: number;
    vibe?: string[];
    avoid?: string[];
    max_distance_miles?: number;
  };
};

export type GroupMember = {
  user_id: string;
  name: string;
  role?: "owner" | "admin" | "member";
};

export type Group = {
  group_id: string;
  name: string;
  type?: "friends" | "recurring" | "one_off";
  aliases?: string[];
  recurring?: { day: string; time: string; frequency: string } | null;
  chat_id?: string;
  my_role?: "owner" | "admin" | "member";
  member_ids: string[];
  member_count: number;
  members: GroupMember[];
  pending_ids?: string[];
};

export type Message = {
  id: string;
  sender: "user" | "agent";
  text: string;
  // Set when this turn invited someone: the plan's shared chat the conversation can carry on in.
  sharedChat?: { conversation_id: string; with: string[] };
};

export type Reservation = {
  status: "reservable" | "walk_in_only" | "unknown";
  for_date?: string;
  for_time?: string;
  party_size?: number;
  opentable_search_url?: string;
  note?: string;
  live_checked?: boolean;
};

export type Place = {
  place_id: string;
  option_id?: string;
  // an event card (kind "event"): when, where, price, the ticket link, who listed it, and how well the group's time fits
  kind?: "place" | "event"; when?: string; venue?: string; price?: string | null; is_free?: boolean | null; link?: string | null;
  listed_by?: string[]; sources?: string[]; confirmed?: boolean; category?: string; fits?: string; ongoing?: boolean; until?: string | null;

  name: string;
  rating?: number;
  price_level?: string;
  address?: string;
  group_match_score?: number;
  maps_url?: string;
  reservation?: Reservation;
};

// ── Live group chat (S8) ─────────────────────────────────────────────────────
export type OptionVenue = {
  table_check?: { status: string; near?: string | null; times?: string[]; party?: number | null };   // the scout's check (A6)
  option_id?: string;
  place_id?: string;
  name: string;
  address?: string;
  rating?: number;
  price_level?: string;
  group_match_score?: number;
  match_reasons?: string[];
  // an event card (kind "event"): when, where, price, the ticket link, who listed it, and how well the group's time fits
  kind?: "place" | "event"; when?: string; venue?: string; price?: string | null; is_free?: boolean | null; link?: string | null;
  listed_by?: string[]; sources?: string[]; confirmed?: boolean; category?: string; fits?: string; ongoing?: boolean; until?: string | null;
};

export type VoteSummary = {
  plan_id: string;
  options: { option_id: string; name: string; votes: number }[];
  leading_option_ids: string[];
  voted: number;
  eligible: number;
  all_voted: boolean;
  waiting?: number;      // who "Remind to vote" would reach: not voted, not the organizer, not declined
};

export type ConvMessage = {
  id: number;
  conversation_id: string;
  plan_id: string | null;
  sender_type: "user" | "guest" | "agent" | "system";
  sender_user_id: string | null;
  sender_name: string | null;
  text: string | null;
  card: any;
  card_type: "options" | "vote" | "rsvp" | "suggestion" | "booking" | "availability" | "recap" | null;
  mentions_agent: boolean;
  client_msg_id: string | null;
  created_at: string;
  trigger_kind?: string | null;    // SeatAll spoke up on its own (an event-driven nudge), which event (B-V4)
};

export type Person = { id: string; handle: string; display_name: string; photo_url?: string | null };
export type FriendPerson = Person & { via: "friend" | "group" };
export type MyGroup = {
  id: string;
  name: string;
  conversation_id: string | null;
  is_admin: boolean;
  members: (Person & { role: string })[];
  recurring?: { frequency: "weekly" | "biweekly" | "monthly"; day?: string; time?: string } | null;
  rhythm?: Rhythm;
};

// How often a group (or two friends) usually go out (readiness plan C7): stated by the admin or learned from 3+ outings.
export type Rhythm = {
  label: string | null; source: "stated" | "learned" | null; period_days: number | null; outings: number;
  last_at: string | null; days_since: number | null; overdue: boolean;
  usually?: { key: string; name: string; count: number }[];   // a group's usual kinds of outing (past outings)
};
// Curated events (C6): the best events of the next two weeks for one of your groups (or just you), counts only.
export type CuratedEvent = { id: string; title: string; category?: string; when: string; venue?: string | null; price?: string | null;
  is_free?: boolean | null; link?: string | null; fits?: string | null; confirmed?: boolean;
  listed_by?: string[]; sources?: string[] };    // where it came from: the little source icon (src/eventSources.ts)
export type CuratedSection = { kind: "group" | "you"; group_id: string | null; name: string | null; conversation_id: string | null; events: CuratedEvent[] };
export type Noticed = { group_id: string; group_name: string; conversation_id: string | null; rhythm: Rhythm; faces: string[] };
export type Together = { nights_out: number; rhythm: Rhythm; outings: { plan_id: string; title: string; venue: string | null; start_at: string }[] };

export type Suggestion = { id: string; field: string; value: string; quote: string; status: string };

export type PlanView = {
  id: string;
  title?: string | null;
  group_id?: string | null;
  status: string;
  is_past?: boolean;
  organizer_id: string;
  votes: VoteSummary;
  my_vote: string | null;
  book_option_ids: string[];
  timezone?: string;
  start_at?: string | null;
  version?: number;
  party_size?: number | null;
  selected_option_id?: string | null;
  add_to_calendar?: { google_url: string } | null;
  cancelled_at?: string | null;
  my_rsvp?: "pending" | "accepted" | "declined" | null;
  participants?: {
    user_id: string | null; name: string | null; is_guest: boolean; is_organizer: boolean;
    response_status: "pending" | "accepted" | "declined";
  }[];
  options?: {
    id: string; name: string; area?: string | null; rank?: number; price_tier?: number | null; venue_cancelled_at?: string | null; place_id?: string | null;
    // an event from the events list (not a place): when, where, price and the ticket link; never booked here
    kind?: "place" | "event"; link?: string | null; when?: string | null; venue?: string | null; price?: string | null; confirmed?: boolean;
  }[];
  bookings?: {
    id: string; option_id: string; status: string; start_at: string; party_size: number;
    confirmation_number: string | null; cancelled_reason?: string | null;
    cancellation_policy?: { fee_cents: number; free_cancellation_hours: number; free_cancellation_until?: string } | null;
  }[];
};

export type PlanSummary = {
  id: string; title: string | null; status: string; venue_name: string | null; booked: boolean;
  venue_place_id?: string | null;      // for the venue photo (B3)
  confirmation_number: string | null; start_at: string | null; timezone: string;
  accepted: number; people: number;
  my_rsvp?: "pending" | "accepted" | "declined" | null;   // this person's answer (null: not in the plan)
  // the Plans tab (QA §5c)
  is_organizer?: boolean; organizer_name?: string | null; people_names?: string[];
  party_size?: number | null; i_voted?: boolean; created_at?: string | null;
  group_id: string | null; group_name: string | null;
  plan_chat_id: string | null; // the plan's own shared chat, for plans not made in a group chat
  is_past?: boolean;           // its time has gone by: the Plans tab's Past chip, read-only (PastPlan)
  seen?: boolean;              // you've opened it (or organize it): no longer an invitation on the Plans tab
  decided?: boolean;           // booked, or an event picked with a time: Upcoming on the Plans tab
  stale?: boolean;
  // the same name and place on every screen (src/planDisplay.ts): never named after a place being voted on
  name?: string;
  place_status?: "booked" | "chosen" | "leading" | "none";
  top_votes?: number | null;
  options_count?: number;
  outing?: { key: string; name: string; category: string } | null;      // the plan's kind of outing (routing)             // no time, no booking, nothing said for two weeks: folded away (Plans tab), left off Home
};

export type AppNotification = {
  id: string; type: string; body: string; plan_id: string | null; group_id: string | null;
  created_at: string; read_at: string | null;
};

// The Messages hub (GET /api/me/conversations): every chat a person can open, newest first.
export type ConversationItem = {
  kind: "group" | "plan" | "private";
  conversation_id: string | null;    // group and plan chats
  group_id: string | null;
  plan_id: string | null;
  thread_id?: string | null;         // private: the 1:1 chat id to continue with
  title: string;
  plan_status?: string;
  last_text: string | null;
  last_sender: string | null;
  last_at: string | null;
  unread?: number;                   // messages from others since you last read it (B1)
};

export type PrivateChat = { plan_id: string; thread_id: string; title: string; messages: ConvMessage[] };

// "Plan it again" on a past plan (POST /api/plans/{id}/again): where SeatAll's line went
export type PlanAgain = { where: "group" | "private"; conversation_id: string | null; line: string };
export type AgainPrompt = { planId: string; line: string };     // the private chat opening with that line

// The funny card after an outing (POST /api/plans/{id}/recap): a caption and one cartoon picture, one per plan.
export type PlanRecap = { id: string; plan_id: string; kind: "preview" | "recap"; caption: string; image_url: string; created: boolean; created_at: string };

// The card's short clip (POST/GET /api/plans/{id}/recap/video): started once, then checked every few seconds until ready.
export type RecapVideo = { enabled: boolean; status: "none" | "making" | "ready" | "failed"; seconds?: number; url?: string; error?: string };

// The card drawn both ways to pick from (POST /api/plans/{id}/recap/compare): neutral (no gender cues) and original (the model decides).
export type RecapCandidate = { characters: "neutral" | "original"; label: string; kind: "preview" | "recap"; caption: string; image_url: string };
export type RecapCandidates = { plan_id: string; has_card: boolean; default: string; candidates: RecapCandidate[] };
