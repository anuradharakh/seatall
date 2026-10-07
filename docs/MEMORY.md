# SeatAll — Memory & User Data Design

**Scope:** what SeatAll stores, where, for how long, who can see it, and how the agent remembers things.
**Related:** [`ARCHITECTURE.md`](./ARCHITECTURE.md) (overall design), [`ERD.md`](./ERD.md) (diagram), [`PRODUCTION_PLAN.md`](./PRODUCTION_PLAN.md) (order of work).
**Inputs:** team data-flow sheet (`data flow.xlsx`: Beste — data points, Alberto — integrations, Edge cases, Minhae — UX action items).
**Platform:** GCP — Cloud SQL for PostgreSQL (+ pgvector), Firestore, Vertex AI, Cloud Tasks, Cloud KMS.

---

## 1. Principles

1. **The database is the truth; agent memory is a view.** Votes, RSVPs, bookings and preferences are rows in Postgres. The LLM never "remembers" them from chat — it reads them.
2. **Short-term memory is per plan**, never per group or per user. Plan #6 cannot inherit plan #5's state.
3. **Long-term memory is written in the background**, after a plan finishes — not mid-conversation.
4. **One person's data is never quoted in the group.** The group sees aggregates ("one vegetarian", "free for all 5 on Friday"), not individuals' details.
5. **Nothing becomes part of someone's profile without their own tap.**
6. **Context is rebuilt every run**, with a fixed budget, so a two-year-old group costs the same as a new one.
7. **Collect data when it's needed, not before.** Phone at the reservation step, travel limits from chat, timezone assigned by SeatAll — never asked.

---

## 2. Layers at a glance

| Layer | Purpose | Store | Scope | Written by | Read by | Retention |
|---|---|---|---|---|---|---|
| **Persistent** | System of record | Cloud SQL Postgres | Users, groups, guests, plans | API, worker | API, worker, agent | Life of account / group |
| **Realtime projection** | Show chat + live plan cards on phones | Firestore | Group | API, worker only | Phones (read-only) | Messages: life of group |
| **Short-term** | One plan's working state; pause/resume | LangGraph `PostgresSaver` | Plan (`thread_id = plan_id`) | Agent graph | Agent graph | 30 days after plan closes |
| **Long-term** | Things learned across plans | LangGraph `PostgresStore` + pgvector, plus derived tables | User / group | Background job | Agent `load_context` | Until deleted; unused 12 months → removed |
| **Run context** | What the LLM sees this run | In memory only | One run | `load_context` | LLM | Discarded after run |

```
 PERSISTENT (Postgres) ──────────────────────────────────────────────────┐
   users · prefs · friends · groups · members · guests · plans ·          │
   participants · candidates · votes · bookings · rejections ·            │
   venue history · calendar · notifications · consents                    │
        │                         │                                      │
        │ projected to            │ read each run                        │ consolidated
        ▼                         ▼                                      ▼ after plan ends
 FIRESTORE                  RUN CONTEXT  ◄───────────────────────  LONG-TERM (PostgresStore)
   messages, plan cards,     plan state + recent msgs +             user/{uid}/notes
   vote progress, roles      summary + top-k memories               group/{gid}/facts
                                  │                                 + user_signals table
                                  ▼
                            SHORT-TERM (PostgresSaver, thread = plan_id)
                              stage, pending vote/confirmation/hold, this run's data
```

---

## 3. Persistent memory — Postgres tables

Types are PostgreSQL. `uuid` keys unless noted. All tables have `created_at timestamptz default now()`; mutable ones also `updated_at`. Migrations via Alembic. "Sheet" notes refer to the team data-flow sheet.

### 3.1 People

**`users`**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | Assigned by SeatAll |
| `firebase_uid` | text unique | From Firebase Auth (replaces the mock password); null only for seeded dev users |
| `first_name` | text not null | Onboarding. Shown in groups |
| `last_name` | text null | Onboarding |
| `handle` | citext unique | `@username`, onboarding. Used for mentions and "which Sam?" disambiguation |
| `email` | citext unique null | Onboarding. Never shown to other members |
| `phone` | text null | **Collected at the reservation step**, not onboarding (sheet). Never shown to other members |
| `photo_url` | text null | |
| `home_city` | text default `'Chicago'` | |
| `timezone` | text default `'America/Chicago'` | **Assigned by SeatAll from the device — never asked** (sheet) |
| `status` | text | `active` \| `deleted` |
| `deleted_at` | timestamptz null | Soft delete → hard delete after 30 days (§8.3) |

**`user_preferences`** — stated by the user, owned by the user

| Column | Type | Collected | Notes |
|---|---|---|---|
| `user_id` | uuid PK → users | | One row per user |
| `dietary` | text[] | Onboarding | `vegetarian`, `vegan`, `halal`, … |
| `allergies` | text[] | Onboarding / chat | Only ever user-stated; **never inferred** |
| `cuisines` | text[] | Chat | Liked, most liked first |
| `avoid` | text[] | Chat | Disliked cuisines / venue types (`seafood`, `steakhouse`) |
| `vibes` | text[] | Later, not onboarding | "Event atmosphere" in Figma |
| `budget_per_person` | int null | Onboarding | Default budget (USD) |
| `budget_by_activity` | jsonb null | Onboarding / later | `{"dining": 40, "drinks": 25}` — overrides the default per activity (Figma) |
| `home_neighborhood` | text null | Onboarding | Used to pick a fair meeting area |
| `max_distance_miles` | int null | Chat | Soft preference… |
| `max_travel_strict` | boolean default false | Chat | …unless the person says it's a hard limit (sheet) |
| `transport_modes` | text[] | Chat | `walk`, `transit`, `drive`, `rideshare` |
| `preferred_times` | jsonb null | Onboarding or later | `{"weeknights": ["18:00-21:00"], "weekends": ["any"]}` |
| `declined_fields` | text[] | Onboarding | Fields the user chose "prefer not to say" — SeatAll doesn't ask again |
| `field_sources` | jsonb | System | Per field: `onboarding` \| `chat` \| `accepted_suggestion` (sheet: "value source") |

**`friendships`**

| Column | Type | Notes |
|---|---|---|
| `user_id`, `friend_id` | PK (composite) → users | Stored both directions |
| `source` | text | `contacts` \| `invite` \| `group` \| `manual` |
| `created_at` | timestamptz | |

Contacts sync stores **only matches** (people already on SeatAll), never the user's raw address book. "Recent contacts" is derived from `plan_participants`, not stored.

**`calendar_connections`**

| Column | Type | Notes |
|---|---|---|
| `user_id` | uuid PK → users | |
| `provider` | text | `google` (Outlook / Apple out of scope — sheet) |
| `account_email` | text | |
| `encrypted_refresh_token` | bytea | Encrypted with **Cloud KMS** |
| `kms_key_version` | text | For key rotation |
| `scopes` | text[] | Free/busy only, unless the team chooses calendar write (§12) |
| `status` | text | `active` \| `broken` \| `revoked` |
| `connected_at`, `last_used_at` | timestamptz | |

Busy times are **fetched live and never stored.**

**`push_tokens`** — `user_id` → users, `token` text unique, `platform` (`ios` \| `android` \| `web`), `last_seen_at`. Expo push.

**`consents`**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `user_id` | uuid → users | |
| `kind` | text | `terms` \| `privacy` \| `calendar` \| `contacts` \| `memory` |
| `version` | text | Policy version agreed to |
| `granted_at`, `revoked_at` | timestamptz | |

### 3.2 Groups, membership and guests

**`groups`**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | Also the Firestore group chat ID |
| `kind` | text | `personal` (you + SeatAll) \| `pair` (1:1 with a friend) \| `group` |
| `name` | text | |
| `aliases` | text[] | "uni crew", "the girls" — used to resolve "plan something with the uni crew" |
| `cadence` | text | `one_off` \| `weekly` \| `biweekly` \| `monthly` \| `ad_hoc` — "how often are you meeting?" |
| `status` | text | `active` \| `archived`. `one_off` groups archive after their meetup (sheet) |
| `norms` | text[] | Stated rules: "we split evenly", "no chains" |
| `last_meetup_at` | timestamptz null | For cadence reminders ("you usually meet monthly — it's been 6 weeks") |
| `created_by` | uuid → users | |
| `summary` | text null | Group profile, refreshed by consolidation (§5.4) |
| `summary_updated_at` | timestamptz null | |
| `last_processed_msg_at` | timestamptz null | Worker cursor |

**`group_members`**

| Column | Type | Notes |
|---|---|---|
| `group_id`, `user_id` | PK (composite) | |
| `role` | text | `admin` \| `member` |
| `status` | text | `invited` \| `active` \| `left` \| `removed` |
| `notify_level` | text | `all` \| `mentions` \| `none` (group-wide default) |
| `joined_at`, `left_at` | timestamptz | |

**`guests`** — people invited who aren't on SeatAll

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `group_id` | uuid → groups | |
| `invited_by` | uuid → users | |
| `name` | text | |
| `contact` | text null | Phone or email if provided, for the invite only |
| `invite_token_hash` | text unique | Generated link; only the hash is stored |
| `token_expires_at` | timestamptz | |
| `prefs` | jsonb null | Diet, budget, cuisines |
| `prefs_source` | text | `friend` (stated by the inviter) \| `self` (filled in via the link) |
| `status` | text | `invited` \| `responded` \| `joined` |
| `joined_user_id` | uuid null → users | Set when the guest signs up; their data moves to `users` |

### 3.3 Plans

**`plans`**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | Also the LangGraph `thread_id` |
| `group_id` | uuid → groups | |
| `title` | text | "Friday dinner", auto-named, editable |
| `host_id` | uuid → users | **Only the host can book.** Defaults to the plan's creator (proposer); can be handed to any attendee |
| `stage` | text | `DRAFT` … `VOTING` … `BOOKED`, `COMPLETED`, `CANCELLED` |
| `revision` | int default 1 | Incremented when the plan is **rescheduled** (restarts from `DRAFT`) |
| `activity` | text | `dining`, `drinks`, `event`, … |
| `occasion` | text null | Birthday, farewell, … |
| `date`, `time_of_day` | date, text | |
| `time_flexibility` | text null | `exact` \| `±1h` \| `any evening` |
| `duration_minutes` | int null | |
| `area` | text null | Neighborhood chosen for the plan |
| `party_size` | int | Derived: `going` participants + their plus-ones + guests |
| `budget_per_person` | int null | |
| `dietary` | text[] | Union of **attending** participants |
| `special_requests` | text null | |
| `selected_place_id` | text null | Final option after voting |
| `selected_time` | timestamptz null | |
| `version` | int | Optimistic locking |
| `created_by` | uuid → users | |
| `completed_at` | timestamptz null | |

No voting deadline and no cancellation reason (team decision).

**`plan_participants`**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `plan_id` | uuid → plans | |
| `user_id` | uuid null → users | Exactly one of `user_id` / `guest_id` is set |
| `guest_id` | uuid null → guests | |
| `rsvp` | text | `invited` \| `going` \| `maybe` \| `declined` |
| `plus_ones` | int default 0 | Extra unnamed guests ("I'm bringing my partner") |
| `notify_level` | text | `all` \| `final_only` (default `final_only` once declined) |
| `responded_at` | timestamptz null | |
| `attended` | boolean null | Set after the event (post-event check) |

Unique `(plan_id, user_id)` and `(plan_id, guest_id)`.

**`plan_candidates`**

| Column | Type | Notes |
|---|---|---|
| `plan_id`, `place_id` | PK | Google `place_id`, or event ID for Luma |
| `source` | text | `google_places` \| `luma` |
| `rank`, `score` | int, numeric | From `consensus.py` |
| `reasons` | jsonb | "fits vegetarian + budget" |
| `snapshot` | jsonb | Display fields: name, area, price level, phone, reservable, photo references (several). Refresh from Places rather than keeping long-term — check Places caching terms |

**`votes`**

| Column | Type | Notes |
|---|---|---|
| `plan_id`, `user_id` | PK (composite) | One vote per member per plan; changing a vote updates the row |
| `place_id` | text | Must be one of the plan's candidates |
| `created_at`, `updated_at` | timestamptz | |

Voting rule: §3.6.

**`bookings`**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `plan_id` | uuid → plans | |
| `place_id` | text | |
| `booked_by` | uuid → users | Must equal `plans.host_id` at booking time |
| `time`, `party_size` | timestamptz, int | |
| `provider` | text | `mock` \| `opentable` \| `luma` |
| `status` | text | `held` \| `confirmed` \| `failed` \| `not_reservable` \| `cancelled` |
| `hold_expires_at` | timestamptz null | 5-minute hold while the host confirms (Alberto) |
| `confirmation_number` | text null | |
| `deposit_required` | boolean null | Shown to the group before confirming |
| `cancellation_policy` | text null | Shown to the group before confirming |
| `venue_phone` | text null | For `not_reservable`: the host calls to book |
| `signup_url` | text null | Events (Luma): link-only, no direct booking |
| `external_ref` | text null | |
| `idempotency_key` | text unique | Prevents double-booking on retry |

**`suggestion_rejections`** — why the group said no (a strong learning signal)

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `plan_id` | uuid → plans | |
| `place_id` | text | |
| `rejected_by` | uuid null → users | Null = rejected by the group vote |
| `reason_code` | text | `too_far` \| `too_pricey` \| `cuisine` \| `vibe` \| `dietary` \| `been_there` \| `other` |
| `reason_text` | text null | |

**`plan_summaries`** — `plan_id` PK, `summary` text, `covers_until_msg_at` timestamptz.

### 3.4 History, notifications, audit

**`venue_feedback`** (private, per user) — `plan_id` + `user_id` PK, `place_id`, `rating` (+1 / −1), `comment`.

**`venue_history`** (group-level aggregate) — `group_id` + `plan_id` PK, `place_id`, `visited_on`, `thumbs_up`, `thumbs_down` (from `venue_feedback`).

**`notifications`**

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `user_id` | uuid → users | Recipient |
| `group_id`, `plan_id` | uuid null | |
| `type` | text | `plan_created` \| `host_nudge` \| `vote_needed` \| `booking_confirmed` \| `plan_cancelled` \| `plan_rescheduled` \| `cadence_reminder` |
| `status` | text | `sent` \| `failed` \| `opened` |
| `sent_at` | timestamptz | |

**`events`** — audit log: `id`, `plan_id`, `actor_id`, `type`, `payload jsonb`, `created_at`. Every RSVP, vote, host change, reschedule and booking action. Also feeds the analytics funnel.

### 3.5 Firestore documents (projection, not source of truth)

| Path | Fields | Written when |
|---|---|---|
| `groups/{groupId}` | `name`, `kind`, `memberUids[]`, `adminUids[]` | Membership/role changes |
| `groups/{groupId}/messages/{msgId}` | `senderId`, `senderName`, `text`, `planId?`, `replyTo?`, `cards?`, `createdAt` | Every message |
| `groups/{groupId}/plans/{planId}` | `title`, `stage`, `date`, `venue`, `hostUid`, `voteCounts`, `votesNeeded`, `rsvpCounts`, `bookingStatus` | Every plan change |

Security rules: members of `memberUids` can read; **no client writes**. `hostUid` lets the app show the **Book** button only to the host; the API enforces it (§7).

Chat history always stays visible; booked plans move to a collapsed **History** section once completed (sheet).

### 3.6 Voting rule (majority, no deadline)

Eligible voters = plan participants with `rsvp in ('going','maybe')`. A venue wins as soon as its votes reach the threshold:

| Eligible voters | Votes needed |
|---|---|
| 1 | 1 |
| 2 | 2 (both) |
| 3 | 2 |
| 4 or more | 75%, rounded up (4 → 3, 5 → 4, 6 → 5, 8 → 6) |

There is **no voting deadline** (team decision). Votes can change until a winner is reached. If everyone has voted and nothing reaches the threshold → open question §12.

---

## 4. Short-term memory — LangGraph checkpointer

| Setting | Value |
|---|---|
| Saver | `PostgresSaver` / `AsyncPostgresSaver` (`langgraph-checkpoint-postgres`) |
| Database | Same Cloud SQL instance, separate schema `langgraph` |
| `thread_id` | `plan_id` (UUID, well under the 255-char limit) |
| Created | When a plan is created; kept across reschedules (`plans.revision` increments) |
| Pauses | `interrupt()` while a **vote** is open, while a **booking hold** waits for the host, and for **booking confirmation** |
| Resumes | Vote reaches majority (§3.6); host's Confirm / Decline; hold expiry task |

### 4.1 What the graph state holds (`PlanGraphState`)

| Field | Kept across runs? | Notes |
|---|---|---|
| `plan_id`, `group_id` | Yes | |
| `pending` | Yes | `{kind: vote \| booking_hold \| confirm_booking, since, expires_at}` |
| `last_route` | Yes | For debugging and "what were we doing" |
| `trigger` | No — cleared at `persist` | Message IDs or action that started this run |
| `update` | No | This run's `PlanUpdate` |
| `context` | No | Assembled by `load_context` (§6) |
| `tool_results` | No | Explore loop results; winners saved to `plan_candidates` |
| `explore_round` | No | Max 3 |
| `reply` | No | Written to Firestore by `persist` |

### 4.2 What the graph state never holds

Chat messages (Firestore); votes, RSVPs, bookings and holds (Postgres); preferences (Postgres); long-term memories (Store). These are **loaded fresh each run**, so a vote cast while the graph is paused is always counted.

### 4.3 Retention

- Keep the latest checkpoint plus the last 20 per thread for debugging; prune older nightly.
- Delete all checkpoints for a plan **30 days after `COMPLETED` / `CANCELLED`**.

---

## 5. Long-term memory

### 5.1 Scopes

| Scope | Examples | Where | Visible to | Used when |
|---|---|---|---|---|
| **User — stated** | Vegetarian, $40 dining budget, lives in Hyde Park | `user_preferences` | User (editable) | User is `going`/`maybe` on the plan |
| **User — learned signals** | Votes for Thai 4 of 5 times; often rejects "too far" | `user_signals` table | User ("What SeatAll remembers") | Same |
| **User — notes** | "Prefers quiet places on weeknights" | Store `("user", uid, "notes")` | User only | Same; only ever used in aggregate |
| **Group — facts** | "Usually Fridays", "loved Kinmont", "skip Wicker Park" | Store `("group", gid, "facts")` + `groups.summary` + `groups.norms` + `venue_history` | Group members | Any plan in that group |
| **App — procedural** | Prompt versions, eval results | Repo + LangSmith | Developers | Deploy time |

### 5.2 Store items (`PostgresStore`)

```
("user", <user_id>, "notes")     key: uuid
("group", <group_id>, "facts")   key: uuid

value = {
  "text":           "Prefers quiet places on weeknights",
  "kind":           "preference | habit | venue | norm",
  "source_plan_id": "<uuid>",
  "confidence":     0.0–1.0,
  "created_at":     "...",
  "last_used_at":   "..."
}
```

Semantic search: `PostgresStore` index on `text`, embeddings from **Vertex AI text embeddings**, vectors in **pgvector** in the same Cloud SQL instance.

### 5.3 Derived tables

**`user_signals`** — recomputed nightly from votes, bookings, feedback, **rejections and attendance**

| Column | Type | Notes |
|---|---|---|
| `user_id`, `signal` | PK | e.g. `cuisine:thai`, `vibe:quiet`, `budget:~45`, `rejects:too_far` |
| `weight` | numeric | Decays with time |
| `evidence_count` | int | |
| `last_seen_at` | timestamptz | |

**`memory_suggestions`** — profile-level candidates waiting for the user's tap

| Column | Type | Notes |
|---|---|---|
| `id` | uuid PK | |
| `user_id` | uuid → users | Who it's about (and the only one who can accept) |
| `group_id`, `plan_id` | uuid | Where it came from |
| `field`, `value` | text | e.g. `dietary`, `vegan` |
| `quote` | text | What they said |
| `status` | text | `pending` \| `accepted` \| `dismissed` |
| `resolved_at` | timestamptz null | |

### 5.4 Write path (background consolidation)

Triggered by Cloud Tasks when a plan reaches `COMPLETED` (and a nightly sweep):

1. Input: plan summary, plan messages, votes, rejections with reasons, feedback, attendance, booking.
2. Gemini extracts candidate memories, each labelled `group_fact`, `user_note`, or `profile_candidate`.
3. `group_fact` → upsert into `("group", gid, "facts")`; near-duplicates (high similarity) update the existing item instead of adding.
4. `user_note` → `("user", uid, "notes")` for that user only.
5. `profile_candidate` (dietary, allergies, budget, avoid, max travel) → `memory_suggestions` → the person sees **Save to my profile?** → only their tap writes `user_preferences`.
6. Refresh `groups.summary` and `groups.last_meetup_at`; recompute `venue_history` and `user_signals`.

Rules: allergies and health-related items are never inferred, only suggested from the person's own words. Fields in `declined_fields` are never suggested. Messages from members who have `left` the group are not consolidated after they leave. Guest preferences are **not** consolidated into long-term memory (they stay plan-scoped) unless the guest joins SeatAll.

### 5.5 Read path (each run)

1. Participants = plan participants with `rsvp in ('going','maybe')`, including guests.
2. Namespaces searched: `("group", gid, "facts")` + `("user", uid, "notes")` for each participating **user**. **Declined or absent members' notes are not searched.**
3. Query text = plan summary + current request.
4. Top 3 group facts + top 1–2 notes per participant, overall cap 8, drop low-similarity results.
5. Structured preferences override notes when they conflict; newer explicit statements override older ones.
6. Update `last_used_at` on items used.

### 5.6 Decay

- Items unused for 12 months → deleted by a monthly task.
- `user_signals.weight` decays so last month's votes matter more than last year's.

---

## 6. Run context (what the LLM sees)

Assembled by `load_context`, budget ~3–4K tokens:

| Part | Approx. size |
|---|---|
| Plan state (stage, revision, date, area, attendees + RSVP, candidates, vote progress, booking status) | 350 |
| Last ~20 messages tagged with this plan | 1,500 |
| Rolling plan summary (`plan_summaries`) | 250 |
| One line per other open plan in the group | 50 each |
| Group summary, norms, cadence + recent venue history | 250 |
| Attendees' stated preferences (aggregated, incl. guests) | 200 |
| Top-k long-term memories (§5.5) | 300 |

Nothing else — in particular, not the full group transcript and not other plans' messages.

---

## 7. Roles and permissions

| Action | Group admin | Plan host | Member (going/maybe) | Member (declined) |
|---|---|---|---|---|
| Chat, suggest | ✅ | ✅ | ✅ | ✅ |
| RSVP / change RSVP, add plus-ones | ✅ | ✅ | ✅ | ✅ |
| Invite a guest (link) | ✅ | ✅ | ✅ | ❌ |
| Vote | if attending | if attending | ✅ | ❌ |
| Start a plan | ✅ | — | ✅ | ✅ |
| Send a nudge notification to the plan | ❌ unless host | ✅ (anytime) | ❌ | ❌ |
| Choose **reschedule** after someone cancels | ❌ unless host | ✅ | ❌ | ❌ |
| **See and use Book / modify / cancel booking** | ❌ unless host | ✅ | ❌ | ❌ |
| Hand off host | ✅ | ✅ (to an attendee) | ❌ | ❌ |
| Add / remove members, change roles, group settings (cadence, norms) | ✅ | ❌ | ❌ | ❌ |

Enforcement: the API checks `plans.host_id` for host actions and `group_members.role` for admin actions, returns **403** otherwise, and writes an `events` row. The Firestore `hostUid` / `adminUids` fields only control what the app shows.

When a plan is created, `host_id` = the creator (sheet: "the original proposer makes the reservation"). If the host can't go, they — or a group admin — hand off hosting to an attendee in the chat.

---

## 8. User data inventory

### 8.1 What we store about each user

| Data | Example | Collected | Where | User sees | Group sees | Retention | User control |
|---|---|---|---|---|---|---|---|
| First / last name, photo | "Mike R." | Onboarding | `users` | ✅ | First name, photo | Account life | Edit |
| Handle | @mike | Onboarding | `users` | ✅ | ✅ | Account life | Edit |
| Email | mike@… | Onboarding | `users` | ✅ | ❌ | Account life | Edit |
| Phone | +1… | **Reservation step** | `users` | ✅ | ❌ | Account life | Edit / remove |
| Timezone | America/Chicago | **Assigned, never asked** | `users` | ✅ | ❌ | Account life | Change in settings |
| Dietary, allergies | vegetarian; peanuts | Onboarding / chat | `user_preferences` | ✅ | Aggregated only ("one nut allergy") | Account life | Edit / clear |
| Cuisines liked / avoided, vibes | Thai; no seafood; quiet | Chat / later | `user_preferences` | ✅ | Aggregated only | Account life | Edit / clear |
| Budget (default + per activity) | $40 dining | Onboarding | `user_preferences` | ✅ | Range only | Account life | Edit |
| Home neighborhood | Hyde Park | Onboarding | `user_preferences` | ✅ | ❌ (only the chosen meeting area) | Account life | Edit / clear |
| Max travel, transport mode | 5 mi, transit | Chat | `user_preferences` | ✅ | ❌ | Account life | Edit / clear |
| Preferred times | weeknights after 6 | Onboarding / later | `user_preferences` | ✅ | ❌ | Account life | Edit |
| "Prefer not to say" fields | budget | Onboarding | `user_preferences.declined_fields` | ✅ | ❌ | Account life | Change |
| Friends | matched contacts | Contacts sync / invites | `friendships` | ✅ | ❌ | Account life | Remove friend; stop sync |
| Calendar connection | Google, connected | Profile | `calendar_connections` | ✅ | ❌ | Until disconnect | Disconnect (token revoked + deleted) |
| Busy times | — | Live | **Not stored** | — | Common free windows only | — | — |
| Push token | — | App install | `push_tokens` | — | — | Until app removed | OS settings |
| Consents | calendar v1 | When granted | `consents` | ✅ | ❌ | Account life + 1 year | Revoke |
| Messages | "Friday works" | Chat | Firestore | ✅ | ✅ (it's the chat) | Group life | Delete own message |
| RSVP, plus-ones, attendance | declined; +1 | Plan | `plan_participants` | ✅ | ✅ | Plan life | Change |
| Votes | Kinmont | Plan | `votes` | ✅ | Per group setting (open question) | Plan life | Change until a winner is reached |
| Rejections with reason | "too far" | Plan | `suggestion_rejections` | ✅ | Reason without name | Account life | Delete |
| Venue feedback | 👎 | After event | `venue_feedback` | ✅ | Aggregated only | Account life | Delete |
| Learned signals | likes Thai | Derived | `user_signals` | ✅ | ❌ | Rolling | View; reset |
| Notes | "prefers quiet" | Derived | Store `user/notes` | ✅ | ❌ | 12 months unused | View; delete each |
| Profile suggestions | "Save vegan?" | Derived | `memory_suggestions` | ✅ | ❌ | Until resolved | Accept / dismiss |
| Notifications log | nudge sent | System | `notifications` | — | — | 90 days | Notification settings |
| Audit events | "voted" | System | `events` | — | — | 1 year | — |

All of it is surfaced in one app screen: **Profile → What SeatAll remembers about me**.

**Not collected (team decision):** age / 21+, accessibility needs, favorite or blocked venues, blocked users, cancellation reasons, Outlook / Apple calendars.

### 8.2 Guests (not on SeatAll)

| Data | Where | Retention |
|---|---|---|
| Name, optional contact | `guests` | Until the plan completes + 30 days, unless they join |
| Preferences (stated by a friend or via the link) | `guests.prefs` | Same — plan-scoped only, never in long-term memory |
| Invite link | `guests.invite_token_hash` (hash only) | Expires with `token_expires_at` |

When a guest signs up, `joined_user_id` is set, they confirm their preferences (prefilled from the guest record), and the guest row is then deleted.

### 8.3 Example: Mike across the layers

Group "Uni Friends", 6 members, 2 years, 5 past bookings. Plan #6 is "Friday dinner"; Mike says he can't make it and chooses **opt out**.

| Layer | What's there about Mike |
|---|---|
| Persistent | `user_preferences`: vegetarian, $40 dining, Hyde Park. `plan_participants` (plan #6): `declined`, `final_only`. 5 past `votes`, 4 `venue_feedback` rows, 2 rejections ("too far") |
| Firestore | His messages; plan #6 card shows "5 going, 1 can't make it" and "votes needed: 4 of 5" |
| Short-term (plan #6) | Nothing about Mike — his RSVP is read from Postgres each run |
| Long-term | Note: "prefers quiet places". Signals: `cuisine:thai` 0.8, `rejects:too_far` 0.6. Group fact: "group loved Kinmont" (plan #3) |
| Run context for plan #6 | **None of Mike's preferences or notes**; party size 5; his neighborhood isn't used for the meeting area |

If the host had chosen **reschedule** instead, plan #6 returns to `DRAFT` with `revision = 2`, Mike stays `invited`, and planning starts over with everyone. If Mike later switches to `going`, his preferences are included again and options are re-ranked (or the host is prompted to update the booking).

### 8.4 Deletion flows

| Action | What happens |
|---|---|
| Delete one memory | Store item removed; signals recomputed nightly |
| Disconnect calendar | Token revoked with Google, row deleted |
| Stop contacts sync | `friendships` with `source = contacts` deleted |
| Leave a group | `group_members.status = left`; messages stay (attributed to them, like any chat app); no further consolidation from that group |
| Delete account | Soft delete now; within 30 days hard-delete prefs, friendships, signals, notes (`("user", uid, …)` namespace), suggestions, rejections, feedback, calendar connection, push tokens; messages re-attributed to "Deleted user"; votes and bookings kept with an anonymized user reference for plan integrity; consents kept 1 year as proof |

---

## 9. Retention and backups

| Data | Retention | Backup |
|---|---|---|
| Postgres domain tables | Life of account / group | Cloud SQL automated backups + point-in-time recovery (prod) |
| Guest records | Plan completed + 30 days (unless they join) | Cloud SQL backups |
| LangGraph checkpoints | 30 days after plan closes | Cloud SQL backups |
| Long-term store items | Deleted after 12 months unused | Cloud SQL backups |
| Notifications log | 90 days | Cloud SQL backups |
| Firestore messages | Life of group | Firestore scheduled backups (prod) |
| Audit `events` | 1 year | Cloud SQL backups |
| LangSmith traces | Per LangSmith plan; emails and phones masked | — |

---

## 10. GCP mapping

| Need | Service |
|---|---|
| Domain tables, checkpoints, store, vectors | Cloud SQL for PostgreSQL + `pgvector` (HA in prod, single-zone in staging) |
| Realtime chat projection | Firestore (Native mode) |
| Booking hold expiry, cadence reminders, consolidation, plan completion, pruning, decay | Cloud Tasks + Cloud Scheduler → `seatall-worker` |
| Push notifications | Expo push (tokens in `push_tokens`) |
| LLM + embeddings | Vertex AI (Gemini, text embeddings) |
| Token encryption | Cloud KMS |
| Secrets | Secret Manager |
| Locks | Postgres advisory locks (no Redis at first) |

---

## 11. Decisions

| # | Decision | Alternatives | Why |
|---|---|---|---|
| M1 | Postgres is the source of truth; agent memory is derived | Keep facts in graph state | Queryable, displayable, testable; state stays small |
| M2 | `thread_id = plan_id` | Per group; per user | Many plans per group; no state leaking between plans |
| M3 | Votes, RSVPs, bookings never in graph state | Store in checkpoint | Always current when the graph resumes |
| M4 | Long-term memory via `PostgresStore` + pgvector in Cloud SQL | Vertex AI Memory Bank; Mem0/Zep; separate vector DB | One database; full control of per-user privacy scopes |
| M5 | Structured preferences as tables, loose facts in the Store | Everything in the Store | App needs to show and edit preferences |
| M6 | Background consolidation after plan completes | Write memories during chat | Faster replies; fewer accidental permanent memories |
| M7 | Profile changes only via the person's own tap | Auto-save | Consent; temporary preferences stay temporary |
| M8 | Only attendees' data used for a plan | All group members | Declined members don't constrain the plan; privacy |
| M9 | Booking permission = plan host, not group admin | Admin only | Works when the admin isn't attending |
| M10 | Busy times fetched live, never stored | Cache calendars | Less sensitive data held |
| M11 | Context rebuilt per run with a fixed budget | Growing transcript | Flat cost and latency as groups age |
| M12 | Majority voting with thresholds by size; no deadline | Deadline + plurality | Team decision (Edge cases tab) |
| M13 | Reschedule = same plan, `revision + 1`, back to `DRAFT` | New plan per reschedule | Keeps history and chat thread together |
| M14 | Guests in their own table with a hashed invite link; plan-scoped prefs only | Guest fields on participants | Clean conversion when they join; guest data expires |
| M15 | Contacts sync stores matches only | Store the address book | Least data needed |
| M16 | Rejection reasons stored as a learning signal | Ignore rejected options | "Too far", "been there" are the clearest preference signals |
| M17 | `personal`, `pair` and `group` are all groups (`kind`) | Separate chat models | One message, plan and memory design for all three |

---

## 12. Open questions

| # | Question | Proposed default |
|---|---|---|
| 1 | Are individual votes visible to the group, or only counts? | Names visible (like chat-app polls); "anonymous vote" option later |
| 2 | Do `maybe` participants count as eligible voters? | Yes |
| 3 | Everyone voted, nobody reached the threshold — then what? | Run-off between the top 2; if still tied, the host decides |
| 4 | Alternative plan after a failed booking — does voting restart from zero? | Yes, but only if the venue changes; a different time at the same venue needs no new vote |
| 5 | Guests: Edge cases tab says "assume everyone is on SeatAll"; Beste's and Minhae's tabs plan a guest link. Which for the capstone? | Build the guest link (it's already partly built) |
| 6 | Write the booked event into Google Calendar? Needs broader calendar permission than free/busy | Send a calendar invite file (`.ics`) instead; keep free/busy-only permission |
| 7 | One-off groups: archive right after the meetup, or after a grace period? | 7 days after the plan completes |
| 8 | Checkpoint retention after plan closes | 30 days |
| 9 | Unused long-term memory expiry | 12 months |
| 10 | Should group facts mention individuals ("Mike loved Kinmont")? | No — group-level only |
