# SeatAll — Data Model (v2)

**Status:** Current. The tables below are what the migrations build (0001–0005) for SeatAll's own schema (`public`); the booking service's tables are in [`BOOKING_SERVICE_DATA_MODEL.md`](./BOOKING_SERVICE_DATA_MODEL.md). Tables for features not built yet (guests by invite link, Luma events, `user_sessions`) are in the schema design but mostly unused.

**Built from three inputs:**
1. The team's data inventory — `Seatall_Data_Inputs_v9.xlsx` (200 data points, 19 field decisions, 16 Figma decisions, 66 edge cases, Figma ver3 mapping)
2. `User Case Scenarios.xlsx` (onboarding, planning, availability, venues, invites, groups, large groups, preference evolution)
3. Our design docs (`ARCHITECTURE.md`, `MEMORY.md`, `AGENT_DESIGN.md`)

**Decisions taken in chat that override v9:** group roles are **admin | member** (one admin per group for now) and the plan has an **organizer**; the app is a **web app with in-app alerts only** (no push, no SMS codes).

---

# Section 1 — Architecture decisions

## 1.1 Storage

| Decision | Detail |
|---|---|
| Database | **One** Cloud SQL for PostgreSQL 16 database in the university GCP project |
| Development | Same Postgres 16 + pgvector locally in Docker; nobody develops against the GCP database |
| Schema changes | **Alembic migrations only**, run locally first, then on Cloud SQL after an on-demand backup |
| Extensions | `pgcrypto` (UUIDs), `citext` (case-insensitive email/handle), `vector` (pgvector) |
| LangGraph tables | Separate schema `langgraph`, created by the library (Section 2.10) |
| Secrets | Secret Manager; calendar tokens encrypted with Cloud KMS |
| Backups | Cloud SQL automated backups + point-in-time recovery |
| Deployment | Serverless web: Cloud Run (API + web app, booking service, later a worker), Cloud Tasks, Cloud Scheduler. Cloud SQL is the one always-on piece (smallest tier, stoppable) |
| Voting | Advisory voting (decision 2026-10-08): each accepted/pending participant has one vote per plan and can change it; the option with the most votes is **leading**; SeatAll posts a "most popular" card and the **organizer** sees **Book** on the leading option (on each tied option if there's a tie). No deadline and no automatic booking at a threshold |
| Friends & groups | `friends` table: one-sided adds (from synced contacts or @handle), no request/accept flow. Friends shown = `friends` rows + shared-group members. Groups are created by the admin from their friends. Contacts: search by @handle / email first; Google Contacts import later (proposed) — only matches with existing users are stored (decisions 2026-10-08) |
| Agent | LangGraph ReAct agent is the only agent (the legacy node pipeline was removed 2026-10-11) |

## 1.2 Login

| Decision | Detail |
|---|---|
| Methods | Email + password (argon2id hash). **Google sign-in** optional (v9 U-13), stored as `users.google_sub` — no Firebase |
| Session | One random token in an `HttpOnly`, `SameSite=Lax` cookie (`Secure` in production), 14 days; only its SHA-256 is stored, in `user_sessions.refresh_token_hash` (built in S12a; no separate access token) |
| Protection | Rate limit + temporary lockout; CSRF token on state-changing requests |
| Phone | Collected at the reservation step only; **no SMS verification** (web-only decision) |

## 1.3 Chat and live sync (web)

| Decision | Detail |
|---|---|
| Conversations | One `conversations` table with three kinds: **`assistant`** (a user's 1:1 chat with SeatAll), **`plan`** (group thread per plan — v9 decision), **`group`** (Friends-tab group chat — user scenarios). **All three are in scope now** (decision 2026-10-07). Same `messages` table for all |
| Chat ↔ wizard | Chat and the plan wizard edit the **same `plans` row** (v9 FC#15). Last write wins; the UI shows "updated by SeatAll" |
| Delivery | Web app and API served from one Cloud Run URL; each browser tab opens one **SSE** stream (`/api/me/stream`) |
| Fan-out | **Postgres LISTEN/NOTIFY** with IDs only; every Cloud Run instance forwards to its connected users |
| Reconnect | Events carry `messages.id`; the browser resends `Last-Event-ID`; the server replays newer rows |
| Agent in shared threads | Speaks only when tagged (`@SeatAll`) or an action is needed (v9 CV-10) |
| Alerts | In-app only: `notifications` table + SSE `notification` event + bell badge |

## 1.4 Short-term memory

| Decision | Detail |
|---|---|
| Technology | LangGraph `PostgresSaver` in the same database |
| Thread | `thread_id = plans.id` when a plan is in context; `conversations.id` for browsing with no plan yet ("just looking for ideas") |
| Holds | The agent's working fields — intent, slots, missing info, asked-once flags, which-Sam clarifications, aggregated plan profile, match scores, booking gate result (v9 AG-01…AG-20, "Stored where = agent short-term memory") |
| Never holds | Facts that live in tables: plans, RSVPs, suggestions, options, bookings, preferences, messages |
| Retention | Latest + last 20 checkpoints per thread; deleted 30 days after the plan is completed or cancelled |

## 1.5 Long-term memory

| Decision | Detail |
|---|---|
| Structured | Our tables: `user_preferences` (stated), `user_signals` (learned from RSVPs, selections, rejections, feedback, attendance), `memory_suggestions` (waiting for the person's OK) |
| Loose facts | LangGraph `PostgresStore` + pgvector + Vertex AI embeddings: `("user", id, "notes")`, `("group", id, "facts")` |
| Writing | Background job after a plan completes + nightly — never mid-chat |
| Chat-stated dislikes | Permanent statements ("I hate sushi") → saved to the profile with `source = chat` (v9 decision PR-04); unclear or one-off ("not sushi tonight") → this plan only, or a `memory_suggestion` |
| Reading | Only for participants who **accepted** or are still **pending**; declined members' data is not used |
| Privacy | Group sees aggregates only ("4/5 free", "one vegetarian") — v9 Figma decision #14 |

## 1.6 How the model was chosen

| Principle | Applied as |
|---|---|
| Model the full product, but not features the team cut | No tables for mood boards, saved items, blocked users, allergies (all cut in v9). Each can be added later with one migration |
| Real foreign keys over generic IDs | Participants and senders use `user_id` **or** `guest_id` with a CHECK constraint, instead of an untyped `person_id` |
| Coarse status in the DB, fine-grained steps in the agent | `plans.status` drives the UI (draft → planning → ready to book → booked…); the agent's internal steps live in the checkpoint |
| Store instants, display in local time | `timestamptz` for all times + `plans.timezone` = venue timezone (v9 FC#11/#12) |
| "Never answered" ≠ "none" | All preference lists are **nullable**: `NULL` = never answered, `'{}'` = answered "none", `declined_fields` = "prefer not to say" (v9 FC#5, applied to every list for consistency) |
| One place for per-plan overrides | `plan_participants.plan_prefs` holds both a member's per-plan changes ("different neighborhood this time") and a guest's preferences |
| Least PII | No guest phone/email, no raw address book, busy times never stored, home address visible only to its owner |

---

# Section 2 — Data model

## Conventions

| Convention | Rule |
|---|---|
| Keys | `uuid` default `gen_random_uuid()`; `messages.id` is `bigint` identity (ordering + SSE event ID) |
| Timestamps | `timestamptz`. Every table has `created_at not null default now()`; mutable tables also `updated_at` (omitted below) |
| Enumerations | `text` + `CHECK (col IN (...))` |
| Required | **Yes** = `NOT NULL`, **No** = nullable |
| Budget | `budget_tier smallint` 1–4. Labels: $ ~$15 · $$ ~$35 · $$$ ~$60 · $$$$ $100+ per person (display only) |

---

## 2.1 People and login

### `users`

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | U-01 |
| `email` | citext | Yes | | UNIQUE | Login; never shown to others | U-05 |
| `password_hash` | text | No | | Required unless `google_sub` set | argon2id | U-07 |
| `google_sub` | text | No | | UNIQUE | Google sign-in subject | U-13 |
| `full_name` | text | Yes | | 1–100 chars | Single "Full name" field (no first/last split) | U-02, FC#6 |
| `display_name` | text | Yes | | 1–50 chars | Defaults to first word of `full_name`; editable | FC#6 |
| `handle` | citext | Yes | | UNIQUE, `^[a-z0-9_]{3,30}$` | `@username`; first disambiguator for "which Sam?" | U-04 |
| `photo_url` | text | No | | | | U-12 |
| `phone_e164` | text | No | | E.164 (`+13125550123`) | Added at the reservation step; country code is part of E.164 | U-06, U-14 |
| `timezone` | text | Yes | `'America/Chicago'` | IANA name | From the browser; never asked | U-09 |
| `status` | text | Yes | `'active'` | IN (`active`, `locked`, `deleted`) | | |
| `failed_login_count` | int | Yes | `0` | ≥ 0 | Lockout | |
| `locked_until` | timestamptz | No | | | | Set for 15 minutes after 5 wrong passwords in a row (`failed_login_count` counts them) |
| `last_login_at` | timestamptz | No | | | | |
| `deleted_at` | timestamptz | No | | | Soft delete; hard delete after 30 days | SYS-07 |

### `user_sessions`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `user_id` | uuid | Yes | | FK → `users` | |
| `refresh_token_hash` | text | Yes | | UNIQUE | SHA-256 of the cookie's session token (never the token). The name is from the first design; there is one token, not a refresh pair |
| `user_agent` | text | No | | | |
| `expires_at` | timestamptz | Yes | | | |
| `revoked_at` | timestamptz | No | | | Logout / password change |

### `password_reset_tokens` *(optional for the capstone — needs an email provider)*

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `user_id` | uuid | Yes | | FK → `users` | |
| `token_hash` | text | Yes | | UNIQUE | |
| `expires_at` | timestamptz | Yes | | | ~1 hour |
| `used_at` | timestamptz | No | | | |

### `user_preferences` — one row per user; `NULL` = never answered

| Column | Type | Required | Default | Constraints | Description | Collected | v9 |
|---|---|---|---|---|---|---|---|
| `user_id` | uuid | Yes | | PK, FK → `users` | | | |
| `dietary` | text[] | No | | values IN (`vegetarian`, `vegan`, `gluten_free`, `halal`, `kosher`, `dairy_free`, `pescatarian`) | `'{}'` = "No restrictions" | Onboarding 2 | PR-01 |
| `cuisines_like` | text[] | No | | | Most liked first | Onboarding 2 + chat | PR-03 |
| `cuisines_dislike` | text[] | No | | No overlap with `cuisines_like` (API) | Adding a dislike removes it from likes | Onboarding + chat | PR-04 |
| `vibes` | text[] | No | | e.g. `cozy`, `lively`, `quiet` | Optional | Later / per plan | PR-05 |
| `activity_interests` | text[] | No | | | What you love to do: activity ids from `app/registry/outings.yaml` (onboarding's tiles, `PUT /api/me/preferences`, UX v2 B-V2). Tri-state like the other lists. The agent sees it counted (never who) while no outing is named (A1, `agents/outing_ideas.py`) | Onboarding + profile | PR-17 |
| `budget_tier` | smallint | No | | 1–4 | Single budget | Onboarding 3 | PR-06 |
| `home_address` | text | No | | | **Visible only to the user** | Onboarding 3 | PR-20 |
| `home_lat`, `home_lng` | numeric(9,6) | No | | Both or neither | Geocoded from address | System | PR-20 |
| `home_area` | text | No | | | Neighborhood derived from the address; the only location others see | System | PR-07 |
| `home_city` | text | No | | | Pilot check ("not in your city yet") | System | FC#13 |
| `preferred_times` | text[] | No | | values IN `monday_morning` … `sunday_evening` (each day × morning / afternoon / evening, 21 values) | Usual times: the onboarding grid and the Profile. Per day since migration `0011` (2026-11-01, UX v2 B-V3), which turned weekday_ / weekend_ values into their days | Onboarding + profile | PR-10 |
| `declined_fields` | text[] | Yes | `'{}'` | | "Prefer not to say" — never asked again | Onboarding | PR-11 |
| `field_meta` | jsonb | Yes | `'{}'` | | Per field `{source: onboarding\|profile\|chat\|accepted_suggestion\|inferred, updated_at}` — for "is this stale?" | System | PR-12 |

### `friends`

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `user_id` | uuid | Yes | | PK (with `friend_id`), FK → `users` | The person who added the friend | GR-15 |
| `friend_id` | uuid | Yes | | PK, FK → `users`, ≠ `user_id` | The friend | GR-15 |
| `source` | text | Yes | | IN (`contacts`, `handle`) | Matched from the user's synced contacts, or added by @handle | GR-15, GR-18 |

Table named `friends` to match the app's Friends tab and v9 "Friend list"; not `friendships` (implies mutual agreement) or `contacts` (confused with the phone address book, which is never stored). **No request / accept flow** (v9 GR-15, decision 2026-10-08). Adding is one-sided: it lets you put someone in a group or invite them to a plan; they can always leave a group or decline a plan. **Friends shown in the app** = rows here **plus** everyone the user shares a group with (derived by query, not stored). **Groups are created by the admin**, picking members from these friends. Contacts sync stores **only matches with existing SeatAll users**, never the raw address book. "Recent contacts" (GR-16) is derived from `plan_participants`, not stored.

### `calendar_connections`

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `user_id` | uuid | Yes | | PK, FK → `users` | | CAL-01 |
| `provider` | text | Yes | `'google'` | IN (`google`) | | |
| `account_email` | text | Yes | | | | CAL-02 |
| `encrypted_refresh_token` | bytea | Yes | | | Only the long-lived refresh token, encrypted (Cloud KMS in production, a local Fernet key in development, `app/security/crypto.py`); access tokens are minted per call and never stored | CAL-01 |
| `kms_key_version` | text | Yes | | | The KMS key version that encrypted it, or `local-v1` for the development key | |
| `selected_calendar_ids` | text[] | Yes | `'{primary}'` | | Which calendars count for availability (scenario: Personal / Work / Family) | |
| `status` | text | Yes | `'active'` | IN (`active`, `expired`, `revoked`) | Expired → non-blocking "reconnect" banner | CAL-03 |
| `last_synced_at` | timestamptz | No | | | | |

Busy times are fetched live and never stored (CAL-04).

### `consents`

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | SYS-06 |
| `user_id` | uuid | Yes | | FK → `users` | | |
| `kind` | text | Yes | | IN (`terms`, `privacy`, `calendar`, `memory`) | | |
| `version` | text | Yes | | | | |
| `granted_at` | timestamptz | Yes | `now()` | | | |
| `revoked_at` | timestamptz | No | | | | |

---

## 2.2 Groups

### `groups`

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | GR-01 |
| `name` | text | Yes | | 1–80 chars | | GR-02 |
| `status` | text | Yes | `'active'` | IN (`active`, `archived`) | | GR-05 |
| `recurring` | jsonb | No | | | `{"frequency": "weekly" \| "biweekly" \| "monthly", "day": "thu", "time": "19:00"}`; used for "my Thursday group", and as the group's stated **rhythm**: set by the admin in Group info (`PUT /api/groups/{id}/rhythm`, 2026-11-02); with past outings it drives Home's "SeatAll noticed" (`app/services/rhythm.py`) | GR-11 |
| `aliases` | text[] | Yes | `'{}'` | | Other names members use ("wine night") — used to resolve group references | GR-03 |
| `norms` | jsonb | Yes | `'{}'` | | Structured defaults: `{"budget_tier": 3, "home_area": "West Loop", "vibe": [...], "split": "even"}` — budget and area fallbacks for plans. Optional `"source": "inferred"` when SeatAll learned them from past outings (the agent confirms before using) | GR-13 |
| `summary` | text | No | | | Group profile, written by memory consolidation | |
| `last_meetup_at` | timestamptz | No | | | | GR-14 |
| `created_by` | uuid | Yes | | FK → `users` | | |

Group type, icon and last-active are not in scope (v9 GR-04, GR-19, GR-20). `aliases` and structured `norms` were added in migration `0002` because the group-resolution logic already uses them (decision 2026-10-09).

### `group_members`

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `group_id` | uuid | Yes | | PK (with `user_id`), FK → `groups` | | |
| `user_id` | uuid | Yes | | PK, FK → `users` | Groups require accounts (Figma decision #15) | |
| `role` | text | Yes | `'member'` | IN (`admin`, `member`); **partial unique index: one `admin` per group** (for now) | Admin manages members and settings | GR-07 |
| `status` | text | Yes | `'invited'` | IN (`invited`, `active`, `left`) | | GR-08 |
| `joined_at` | timestamptz | No | | | | GR-09 |
| `left_at` | timestamptz | No | | | | |

Allowing several admins later = drop the partial unique index.

Membership changes (UX v2 / B-V6, decided 2026-11-02; `app/social/service.py`, no schema change):
- **Add** (`POST /api/groups/{id}/members`): any active member adds one of their friends (friends rows ∪ group mates). Someone who `left` comes back as `active` `member`. Already active = 409.
- **Hand on admin** (`POST /api/groups/{id}/admin`): only the admin, to another active member; the old admin steps down first (one-admin index). `is_admin` in the API is read from `role`, not `groups.created_by`.
- **Leave** (`POST /api/groups/{id}/leave`): `status = 'left'`, `left_at` set. Refused for the admin while others remain (hand on admin first) and for the organizer of one of the group's open plans (hand it off or cancel it). On the group's other open plans the person answers "can't make it" (vote dropped, organizer told, as any decline). The last one out sets `groups.status = 'archived'`.
- Each change is a system line in the group chat ("Beste added Sam.", "Sam left the group.", "Sam is now the group admin."). The person added gets no bell alert (no alert type for it).

---

## 2.3 Plans

### `plans`

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | Also the LangGraph `thread_id` | PL-01 |
| `organizer_id` | uuid | Yes | | FK → `users` | **Only the organizer books.** Can be handed to an accepted participant | PL-04 |
| `thread_id` | text | No | | Index `(thread_id, status)` | The chat the plan was made in; how a chat finds its plans after a restart and which chat's messages and cards a plan's news goes to. Added in migration `0003` (S7b). The agent's memory key is `plans.id`, not this column (decision 2026-10-10, plan-scoped memory); this stays the chat's id | AG-01 |
| `group_id` | uuid | No | | FK → `groups` | Null for ad-hoc plans ("dinner with Sarah and Mike") | |
| `title` | text | No | | | "Friday Dinner"; auto-named | PL-02 |
| `status` | text | Yes | `'draft'` | IN (`draft`, `planning`, `ready_to_book`, `booked`, `completed`, `cancelled`) | Drives the UI; agent steps live in the checkpoint | PL-03, PL-27 |
| `revision` | int | Yes | `1` | ≥ 1 | +1 on reschedule (back to `planning`) | |
| `intent` | text | No | | IN (`dining`, `event`, `surprise`) | Wizard step 1 | PL-25 |
| `category` | text | No | | IN (`dining`, `event`) | Resolved category (registry) | PL-05, FC#10 |
| `subcategory` | text | No | | The outing type: an activity key from the outing sheet (`restaurant_meal`, `bar`, `activity_venue`, …; `app/registry/outings.yaml`). Saved by routing when Jev is sure (status clear / changed / flip_flop), so it follows the chat; feeds the plan's picture, `does:` signals and a group's "usually" | | PL-26 |
| `occasion` | text | No | | | birthday, farewell… | PL-06 |
| `honoree_user_id` | uuid | No | | FK → `users` | Birthday: honoree's preferences win (scenario) | |
| `start_at` | timestamptz | No | | | | PL-07/08 |
| `end_at` | timestamptz | No | | > `start_at` | | PL-08 |
| `timezone` | text | Yes | `'America/Chicago'` | IANA | Venue timezone for display | FC#12 |
| `time_flexibility` | text | No | | | "±1h", "any evening" | PL-09 |
| `area_preference` | text | No | | | Neighborhood for this plan | PR-07 |
| `party_size` | int | No | | > 0 | Derived: accepted participants + plus-ones | PL-12 |
| `budget_tier` | smallint | No | | 1–4 | The outing's budget when someone sets one: in chat (`set_plan_budget`, anyone in the plan: "somewhere cheaper") or in the plan editor (organizer). When set it wins over everyone's profile budgets in the combined plan profile (`source = plan`), so a change of who is coming never undoes it. Null = from profiles | PL-17 |
| `vibes` | text[] | Yes | `'{}'` | | Optional chips (separate from budget — Figma #2) | |
| `selected_option_id` | uuid | No | | FK → `plan_options` | Chosen venue / event | PL-21 |
| `version` | int | Yes | `1` | | Optimistic locking (chat + wizard edits) | CV-13 |
| `completed_at` | timestamptz | No | | | | |
| `cancelled_at` | timestamptz | No | | | | |

`plans.selected_option_id` and `plan_options.plan_id` reference each other; the migration adds the `selected_option_id` foreign key after both tables exist.

### `plan_participants`

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | PL-13 |
| `plan_id` | uuid | Yes | | FK → `plans` | | |
| `user_id` | uuid | No | | FK → `users` | Exactly one of `user_id` / `guest_id` | FC#17 |
| `guest_id` | uuid | No | | FK → `guests` | | |
| `is_organizer` | boolean | Yes | `false` | One `true` per plan (partial unique index) | | |
| `response_status` | text | Yes | `'pending'` | IN (`pending`, `accepted`, `declined`) | UI: Going · Waiting · Can't make it | PL-14, FC#9 |
| `responded_at` | timestamptz | No | | | | PL-24 |
| `plus_ones` | smallint | Yes | `0` | 0–10 | | PL-15 |
| `plan_prefs` | jsonb | No | | | Per-plan overrides (members) or preferences (guests): `{dietary, cuisines_like, cuisines_dislike, budget_tier, area}`; for people described in chat (guests without an invite) also `budget_per_person` in dollars as said | PR-13, GU-05 |
| `plan_prefs_source` | text | No | | IN (`self`, `stated_by_friend`) | A friend's statement never reaches the friend's profile (edge case #55) | GU-05 |
| `invited_by` | uuid | No | | FK → `users` | | GU-03 |
| `last_reminded_at` | timestamptz | No | | | "Jen hasn't responded — remind?" | |
| `seen_at` | timestamptz | No | | | When this person first opened the plan: its plan screen (`GET /api/plans/{id}`), its plan chat, or the group chat it was started in (`chat/reads.mark_read`). Until then it's an **invitation** on the Plans tab; the organizer is set at creation. Migration `0012` (2026-11-02) filled it for the organizer and anyone who had answered | |
| `attended` | boolean | No | | | After the event | SYS-08 |

CHECK: exactly one of `user_id`, `guest_id`. UNIQUE `(plan_id, user_id)`, UNIQUE `(plan_id, guest_id)`.

### `plan_suggestions` — "Suggest a change"

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | PL-31 |
| `plan_id` | uuid | Yes | | FK → `plans` | | |
| `participant_id` | uuid | Yes | | FK → `plan_participants` | Who suggested | |
| `kind` | text | Yes | | IN (`time`, `venue`, `other`) | | |
| `proposed_start_at` | timestamptz | No | | | For `time` | |
| `proposed_option_id` | uuid | No | | FK → `plan_options` | For `venue` | |
| `note` | text | No | | ≤ 500 chars | | |
| `status` | text | Yes | `'open'` | IN (`open`, `accepted`, `dismissed`) | **Organizer decides** | |
| `resolved_at` | timestamptz | No | | | | |

### `availability_slots` — times a participant offers for this plan

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | PL-16 |
| `plan_id` | uuid | Yes | | FK → `plans` | | |
| `participant_id` | uuid | Yes | | FK → `plan_participants` | Members without a calendar, and guests via the web RSVP | |
| `start_at` | timestamptz | Yes | | | | |
| `end_at` | timestamptz | Yes | | > `start_at` | | |

Availability precedence (FC#14): connected calendar → these slots → `preferred_times` → SeatAll proposes 2–3 times.

### `plan_options` — candidate venues and events

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | PL-19 |
| `plan_id` | uuid | Yes | | FK → `plans` | | |
| `source` | text | Yes | | IN (`google_places`, `luma`) | | |
| `external_id` | text | Yes | | UNIQUE `(plan_id, source, external_id)` | Google `place_id` or Luma event ID | PLC-01, LUM-02 |
| `name` | text | Yes | | | | PLC-02 |
| `area` | text | No | | | | |
| `price_tier` | smallint | No | | 1–4 | Converted at ingestion (Places `PRICE_LEVEL_*`, Luma price) | PLC-05, FC#18 |
| `rank` | smallint | Yes | | ≥ 1 | | |
| `match_score` | numeric(5,2) | Yes | | 0–100 | Group fit | AG-16 |
| `match_reasons` | jsonb | Yes | `'[]'` | | "fits vegetarian + budget" | AG-17 |
| `snapshot` | jsonb | Yes | | | Address, lat/lng, rating, reviews, photos refs, maps URL, reservable, phone; for Luma: start/end, capacity, sold out, approval required, URL. `recommended_by` (names): someone recommended this option to the group (`recommend_place`); kept through re-ranking, which keeps it on top | PLC-02…15, LUM-03…10 |
| `snapshot_at` | timestamptz | Yes | `now()` | | Refresh before booking; never show a stale slot | |
| `rejected_reason` | text | No | | IN (`too_far`, `too_pricey`, `cuisine`, `vibe`, `dietary`, `been_there`, `other`) | Rejected suggestion + reason — learning signal | SYS-09 |

### `plan_votes` — advisory votes

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `plan_id` | uuid | Yes | | PK (with `participant_id`), FK → `plans` | | PL-20 |
| `participant_id` | uuid | Yes | | PK; composite FK `(plan_id, participant_id)` → `plan_participants(plan_id, id)` | One vote per participant per plan; voter must belong to this plan | PL-20 |
| `option_id` | uuid | Yes | | Composite FK `(plan_id, option_id)` → `plan_options(plan_id, id)` | Must be one of **this** plan's options | PL-20 |
| `created_at`, `updated_at` | timestamptz | Yes | `now()` | | Changing a vote updates the row | |

Only `accepted` / `pending` participants vote (API). **Leading option** = most votes (`GROUP BY option_id`). SeatAll posts a "most popular" card when the count changes and when everyone eligible has voted; the **organizer** sees **Book** on the leading option (each tied option on a tie) and decides. No deadline, no automatic booking. To support the composite FKs, `plan_participants` and `plan_options` each have `UNIQUE (plan_id, id)`.

### `bookings` — dining reservations (demo provider for now)

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | RES-01 |
| `plan_id` | uuid | Yes | | FK → `plans` | | |
| `option_id` | uuid | Yes | | FK → `plan_options` | | |
| `booked_by` | uuid | Yes | | FK → `users`; must equal `plans.organizer_id` | | |
| `provider` | text | Yes | `'mock'` | IN (`mock`, `opentable`) | | |
| `status` | text | Yes | `'held'` | IN (`held`, `confirmed`, `failed`, `not_reservable`, `cancelled`) | | RES-01 |
| `start_at` | timestamptz | Yes | | | | |
| `party_size` | int | Yes | | > 0 | | |
| `hold_expires_at` | timestamptz | No | | | 5-minute hold | |
| `booking_phone_e164` | text | Yes | | E.164 | Phone given at the reservation step (may differ from profile) | RES-10 |
| `confirmation_number` | text | No | | | | RES-07 |
| `deposit_cents` | int | No | | ≥ 0 | Deposit shown before confirming (NULL = none; the demo never asks for one). Replaced `deposit_required` in migration `0005` | RES-08 |
| `cancellation_policy` | jsonb | No | | | `{fee_cents, currency, free_cancellation_hours}` — same shape as `apps/fake_booking` | RES-08 |
| `deep_link` | text | No | | | OpenTable / venue link | RES-02 |
| `provider_venue_id` | text | No | | | Provider's venue ID (fake_booking maps `place_id` → `venue_id`) | |
| `provider_hold_id` | text | No | | | Provider's hold ID while `held` | |
| `external_ref` | text | No | | | Provider's reservation ID | |
| `idempotency_key` | text | Yes | | UNIQUE | Double-tap / two people confirming | Scenario |
| `cancelled_reason` | text | No | | IN (`by_user`, `by_venue`) | Venue-side cancellation → notify group, resurface options (provider `guest` → `by_user`, `venue` → `by_venue`) | Scenario |
| `end_at` | timestamptz | No | | | End of the sitting, from the provider (migration `0005`) | |
| `confirmed_at` | timestamptz | No | | | When the provider confirmed it | |
| `cancelled_at` | timestamptz | No | | | When it was cancelled | |
| `cancellation_fee_cents` | int | No | | ≥ 0 | Fee actually recorded at cancellation (NULL until cancelled; 0 = free, also always 0 for a venue cancellation) | |
| `currency` | char(3) | Yes | `'USD'` | | For every money field | |
| `provider_slot_id` | text | No | | | The exact sitting at the provider (audit trail) | |
| `provider_status` | text | No | | IN (`confirmed`, `cancelled`) | What the provider last said: the reconciliation signal | |
| `last_synced_at` | timestamptz | No | | | When SeatAll last read the reservation (a read happens when a plan is opened or worked on and this is older than `BOOKING_SYNC_SECONDS`, 5 minutes; always before booking or cancelling) | |
| `special_requests` | text | No | | ≤ 500 chars | What the person asked the venue for | |

Partial unique index: at most one `held` or `confirmed` booking per plan **per option** (allows two tables / dinner + event later).

**Reconciliation** (`app/services/booking_sync.py`): the provider can cancel without SeatAll asking. When it says `cancelled`, the booking becomes `cancelled` (`cancelled_reason = by_venue`, fee 0), the plan goes back to `planning` with its options kept, everyone in the plan gets a `booking_cancelled` alert and a system line in the chat, and the agent's plan block tells it to offer another table. The provider's own data lives in its own schema; see `BOOKING_SERVICE_DATA_MODEL.md`.

### `pending_actions` — an action waiting for the person's own "yes"

Added in migration `0004` (decision 2026-10-10). The agent proposes booking, cancelling, rescheduling or handing over a plan; the proposal is stored here and the server executes it only when the same person confirms in a later message (`app/persistence/confirmations.py`). Direct API calls from a person's own button are their own confirmation and do not use this table.

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `plan_id` | uuid | Yes | | FK → `plans` (cascade) | |
| `user_id` | uuid | Yes | | FK → `users` (cascade) | Who must confirm; nobody else's yes counts |
| `kind` | text | Yes | | IN (`book`, `cancel_booking`, `cancel_plan`, `reschedule`, `hand_off`) | |
| `params` | jsonb | Yes | | | Exactly what was proposed (venue option, date, time, party size, fee, target...). A changed detail is a new proposal |
| `summary` | text | Yes | | | What the person was shown, including any cancellation fee |
| `status` | text | Yes | `'pending'` | IN (`pending`, `confirmed`, `superseded`) | A proposal can be confirmed once; a newer proposal of the same kind supersedes the older |
| `created_at` | timestamptz | Yes | `now()` | | A confirming message must come from a later agent run than this |
| `expires_at` | timestamptz | Yes | | | Ten minutes after creation |
| `resolved_at` | timestamptz | No | | | |

Index `(plan_id, user_id, kind, status)`.

### `agent_triggers` — plan events the agent spoke up about unprompted

Added in migration `0006` (S21e, 2026-10-12). A background job (`scripts/run_agent_triggers.py`, `make triggers`) watches open group plans with pure rules (`app/agents/triggers.py`) and, when one holds, posts one agent message in the plan's chat plus bell alerts (existing types: `plan_updated`, `ready_to_book`, `reminder`). The message is written by a ReAct agent whose only tool is the read-only `get_plan_status` and that has no memory (a fixed sentence if Gemini fails). It replies to nobody, so it opens no answer window.

`weather_risk` (migration `0007`, S24e) is the one rule that also covers **booked** plans: about a day before a booked or ready-to-book plan that is exposed to the weather (outdoor seating, a rooftop, an outdoor outing), when the National Weather Service forecasts rain, wind, cold or heat. Its fingerprint is `date:risk`, so the same risk fires once and a changed one once more.

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `plan_id` | uuid | Yes | | FK → `plans` (cascade) | |
| `kind` | text | Yes | | IN (`all_responded`, `vote_tie`, `vote_winner`, `pending_too_long`, `start_approaching`, `weather_risk`) | The rule that fired (`weather_risk` added in migration `0007`, S24e) |
| `fingerprint` | text | Yes | | | The state it fired on (the winning option, the tied options, who is silent, the start time): the same state never fires twice |
| `fired_at` | timestamptz | Yes | | | From `clock.utc_now()` (fast-forwardable for demos and tests); drives the cooldown |
| `message_id` | bigint | No | | FK → `messages` (set null) | The agent message that was posted. Set in the same transaction as the message (`save_message(trigger_id=)`); the chat API reads it back as each message's `trigger_kind`, so the app draws nudges dashed (UX v2 / B-V4, no schema change) |

Unique `(plan_id, kind, fingerprint)` (a second scanner can't post the same nudge); index `(plan_id, fired_at)`. Limits: a cooldown between two nudges in a plan (`SEATALL_TRIGGER_COOLDOWN_MINUTES`, 120) and a cap per plan (`SEATALL_TRIGGER_MAX_PER_PLAN`, 4). Fires and skips are logged as `agent_decision` events (`point = trigger`).

### `event_registrations` — Luma events (link-only)

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `plan_id` | uuid | Yes | | PK (with `participant_id`), FK → `plans` | | LUM-12 |
| `participant_id` | uuid | Yes | | PK, FK → `plan_participants` | | |
| `option_id` | uuid | Yes | | FK → `plan_options` | The Luma event | |
| `status` | text | Yes | `'not_registered'` | IN (`not_registered`, `registered`, `waitlisted`, `approval_pending`, `rejected`) | Self-reported or from Luma | LUM-11/12 |
| `updated_at` | timestamptz | Yes | `now()` | | | |

### `plan_summaries`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `plan_id` | uuid | Yes | | PK, FK → `plans` | |
| `summary` | text | Yes | | | Rolling summary of older plan messages |
| `covers_until_msg_id` | bigint | Yes | | FK → `messages` | |

### `plan_recaps` (migration `0013`, `kind` added in `0014`; the recap / preview card)

The funny card SeatAll shares for an outing: a short caption and one cartoon picture. A **preview** while a booked plan is still to come,
a **recap** once its day has passed (never for a cancelled plan). One per plan (`plan_id` is unique), so a second request returns the
first and the picture is made and paid for once; only the recap replaces a preview. Made only when someone in the plan asks
(`POST /api/plans/{id}/recap`, `app/services/recap.py`); the group sees it as a chat message card of type `recap`. Only people in the plan
can read it (`GET /api/plans/{id}/recap`, `.../recap/image`). The caption and the picture request are built from group-visible facts only
(place, kind of outing, weekday, party size, occasion): never a name, a diet, a budget, a calendar or a preference.

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `plan_id` | uuid | Yes | | FK → `plans` (cascade), unique | |
| `kind` | text | Yes | `'recap'` | IN (`preview`, `recap`) | A preview looks forward (booked, still to come); a recap looks back |
| `caption` | text | Yes | | 1–300 chars | Two short lines, checked for names and private needs |
| `image` | bytea | Yes | | 1 byte – 3 MB | The picture itself, a few hundred KB |
| `image_mime` | text | Yes | | | `image/png` or `image/jpeg` |
| `image_model` | text | Yes | | | Which model drew it |
| `created_by` | uuid | No | | FK → `users` (set null) | Who asked for it |
| `created_at` | timestamptz | Yes | `now()` | | |

### `plan_recap_candidates` (migration `0016`, compare the ways of drawing the friends)

We store no gender and never guess one, so the card draws the friends gender-neutral by default (`SEATALL_RECAP_CHARACTERS`). To
compare, someone in the plan taps "Compare two styles" (`POST /api/plans/{id}/recap/compare`): SeatAll writes one caption and draws the
card both ways (`neutral`, `original`) at once and keeps both here, up to one per way per plan. Asking again within 30 minutes returns the
same two, so tapping twice pays once; if either picture fails neither is kept. `POST .../recap/pick` makes one the plan's card (it replaces
the current card and deletes its clip, is posted in the chat like any card) and deletes the candidates. The pictures stay on the server:
the browser only says which way to keep, never sends a picture.

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `plan_id` | uuid | Yes | | FK → `plans` (cascade), unique with `characters` | |
| `characters` | text | Yes | | IN (`neutral`, `original`) | How the friends were drawn |
| `kind` | text | Yes | | IN (`preview`, `recap`) | What the card would be |
| `caption` | text | Yes | | 1–300 chars | The same caption for both ways |
| `image` | bytea | Yes | | 1 byte – 3 MB | |
| `image_mime` | text | Yes | | | |
| `image_model` | text | Yes | | | Which model drew it |
| `created_by` | uuid | No | | FK → `users` (set null) | |
| `created_at` | timestamptz | Yes | `now()` | | Candidates older than 30 minutes are not offered |

### `plan_recap_videos` (migration `0015`, the card's clip)

A short clip (4 seconds, no sound, 16:9) that Veo makes from a card's own picture, one per card (`recap_id` is unique; it goes with the
card, and a recap that replaces a preview deletes the old clip). Made in two steps so it works where nothing may run after a reply
(Cloud Run): `POST /api/plans/{id}/recap/video` keeps a `making` row and starts the Veo job (its name in `operation`); the screen then asks
`GET /api/plans/{id}/recap/video` every few seconds, and each ask checks Veo and keeps the clip (`ready`) or the reason (`failed`). A job
still `making` after 10 minutes is marked failed. Only people in the plan; only once the card exists; a second ask returns the first (a
failed one can be asked again); `GET .../recap/video/file` serves the bytes with Range support. `SEATALL_RECAP_VIDEO=off` switches it off
(`app/services/recap_video.py`).

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `recap_id` | uuid | Yes | | FK → `plan_recaps` (cascade), unique | The card it animates |
| `status` | text | Yes | `'making'` | IN (`making`, `ready`, `failed`) | |
| `operation` | text | No | | | Veo's name for the running job; cleared when finished |
| `video` | bytea | No | | present exactly when `ready`; ≤ 10 MB | The clip, a few MB |
| `video_mime` | text | No | | | `video/mp4` |
| `video_model` | text | Yes | | | Which Veo model |
| `seconds` | smallint | Yes | | | Length of the clip |
| `error` | text | No | | | A short reason when it failed |
| `requested_by` | uuid | No | | FK → `users` (set null) | Who asked for it |
| `created_at` | timestamptz | Yes | `now()` | | |
| `finished_at` | timestamptz | No | | | |

---

## 2.4 Guests and invites

### `plan_invites` — shareable link per plan

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | GU-06 |
| `plan_id` | uuid | Yes | | FK → `plans` | | |
| `created_by` | uuid | Yes | | FK → `users` | | |
| `token_hash` | text | Yes | | UNIQUE | Only the hash is stored | GU-06 |
| `expires_at` | timestamptz | Yes | `now() + interval '7 days'` | | Scenario: link expiry | |
| `revoked_at` | timestamptz | No | | | | |

After a plan is booked or cancelled, the link shows the final state and accepts no RSVPs (edge case #64).

### `guests` — people without an account, created when they RSVP on the web page

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | GU-01 |
| `display_name` | text | Yes | | 1–50 chars | | GU-02 |
| `invite_id` | uuid | No | | FK → `plan_invites` | Link used | |
| `invited_by` | uuid | No | | FK → `users` | Null if added by the organizer by name | GU-03 |
| `converted_user_id` | uuid | No | | FK → `users` | Set when they sign up; their `plan_prefs` prefill the new profile | Scenario |

No guest phone or email is stored (Figma decision #15). Deleted 30 days after their last plan ends, unless converted.

---

## 2.5 Chat — 1:1 with SeatAll, plan threads and group chats

### `conversations`

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | CV-01 |
| `kind` | text | Yes | | IN (`assistant`, `plan`, `group`) | | |
| `owner_user_id` | uuid | No | | FK → `users`; required for `assistant` | 1:1 chat with SeatAll | |
| `plan_id` | uuid | No | | FK → `plans`, UNIQUE; required for `plan` | Group thread per plan | FC#16 |
| `group_id` | uuid | No | | FK → `groups`, UNIQUE; required for `group` | Friends-tab group chat | Scenario |
| `last_message_id` | bigint | No | | | For list ordering | |

CHECK: exactly the key matching `kind` is set. Who can read: `assistant` → owner; `plan` → plan participants (incl. guests via link); `group` → active members.

### `messages`

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | bigint | Yes | identity | PK | Ordering + SSE event ID | |
| `conversation_id` | uuid | Yes | | FK → `conversations` | | |
| `plan_id` | uuid | No | | FK → `plans` | Plan this message is about (needed in `assistant` and `group` chats) | CV-13 |
| `sender_type` | text | Yes | | IN (`user`, `guest`, `agent`, `system`) | | CV-03, FC#19 |
| `sender_user_id` | uuid | No | | FK → `users`; required when `user` | | |
| `sender_guest_id` | uuid | No | | FK → `guests`; required when `guest` | | |
| `text` | text | No | | ≤ 2000 chars | | CV-02 |
| `card` | jsonb | No | | | Structured card: venue options, RSVP, suggestion, booking | CV-11 |
| `card_type` | text | No | | IN (`options`, `vote`, `rsvp`, `suggestion`, `booking`, `availability`, `recap`) | | |
| `mentions_agent` | boolean | Yes | `false` | | `@SeatAll` | CV-07 |
| `reply_to_id` | bigint | No | | FK → `messages` | | |
| `client_msg_id` | uuid | No | | UNIQUE `(conversation_id, client_msg_id)` | Ignore duplicate sends | |
| `deleted_at` | timestamptz | No | | | | |

CHECK: `text` or `card` present. Index `(conversation_id, id)`. Read receipts are not in scope (CV-12).

### `conversation_reads` (migration `0008`, UX refresh B1)

How far each person has read each chat, for WhatsApp-style unread counts. Private to that person: nobody else
sees it, so it is not a read receipt (CV-12).

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `conversation_id` | uuid | Yes | | PK, FK → `conversations` (cascade) | |
| `user_id` | uuid | Yes | | PK, FK → `users` (cascade) | |
| `last_read_message_id` | bigint | Yes | | no FK (like `last_message_id`) | Messages up to and including this id are read |
| `updated_at` | timestamptz | Yes | `now()` | | |

No row = nothing read yet. Unread = messages after the marker that someone else sent, not deleted
(`app/chat/reads.py`). The marker only moves forward and never past the chat's newest message. The 1:1 SeatAll chats
share one marker (the `assistant` conversation's). The migration started every existing chat as read for its current
members (decided 2026-10-29).

---

## 2.6 Learning — long-term memory tables we own

### `moods` (migration `0009`, UX refresh B5)

A saved mood board: inspiration pictures someone picked, their vibes and a few words of context. Private to its
owner (`GET/POST/DELETE /api/me/moods`, `app/memory/moods.py`; someone else's is "not found"). It never searches by
itself: the web turns it into a request typed into the person's private SeatAll chat, which they send.

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `user_id` | uuid | Yes | | FK → `users` (cascade) | The owner |
| `title` | text | Yes | | 1–60 chars | |
| `pictures` | text[] | Yes | | 1–12 items | Keys of the app's built-in pictures (`apps/mobile/assets/moods`), not URLs |
| `vibes` | text[] | Yes | `'{}'` | ≤ 5 | Our vibe words (lower case), the Profile's vocabulary |
| `context` | text | No | | ≤ 200 chars | |
| `created_at` | timestamptz | Yes | `now()` | | Index `(user_id, created_at)` |

Up to 50 moods per person (checked in code).

### `user_signals` — recomputed nightly

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `user_id` | uuid | Yes | | PK (with `signal`), FK → `users` | | AG-22 |
| `signal` | text | Yes | | PK | `cuisine:thai`, `area:west_loop`, `rejects:too_far`, `subcategory:brunch` | |
| `weight` | numeric(4,3) | Yes | | 0–1 | Decays over time | |
| `evidence_count` | int | Yes | `1` | ≥ 1 | | |
| `last_seen_at` | timestamptz | Yes | | | | |

Inputs: accepted/declined RSVPs, selected options, `plan_options.rejected_reason`, `venue_feedback`, `plan_participants.attended`.

### `memory_suggestions` — waiting for the person's OK

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `user_id` | uuid | Yes | | FK → `users` | Who it's about; only they can accept |
| `plan_id` | uuid | No | | FK → `plans` | Source |
| `field` | text | Yes | | A `user_preferences` column | e.g. `cuisines_dislike` |
| `value` | text | Yes | | | `sushi` |
| `quote` | text | Yes | | | What they said |
| `status` | text | Yes | `'pending'` | IN (`pending`, `accepted`, `dismissed`) | |
| `resolved_at` | timestamptz | No | | | |

### `venue_feedback` — after the event, private

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `plan_id` | uuid | Yes | | PK (with `user_id`), FK → `plans` | | SYS-08 |
| `user_id` | uuid | Yes | | PK, FK → `users` | | |
| `rating` | smallint | Yes | | IN (−1, 1) | 👎 / 👍 | |
| `comment` | text | No | | ≤ 500 chars | | |

Group "past outings" (GR-14) = completed `plans` with their selected option — no separate history table.

---

## 2.7 System

### `notifications` — in-app alerts (bell)

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | | SYS-12 |
| `user_id` | uuid | Yes | | FK → `users` | Recipient | |
| `plan_id` | uuid | No | | FK → `plans` | | |
| `group_id` | uuid | No | | FK → `groups` | | |
| `type` | text | Yes | | IN (`invited`, `rsvp_changed`, `suggestion_made`, `reminder`, `ready_to_book`, `booking_confirmed`, `booking_cancelled`, `plan_updated`, `plan_cancelled`, `calendar_reconnect`, `memory_suggestion`) | | |
| `body` | text | Yes | | | | |
| `batch_key` | text | No | | | Batches "4 people responded" for large groups (scenario) | |
| `read_at` | timestamptz | No | | | | |

Kept 90 days. Delivered live as an SSE `notification` event.

### `activity_events` — audit log and activity feed

| Column | Type | Required | Default | Constraints | Description | v9 |
|---|---|---|---|---|---|---|
| `id` | bigint | Yes | identity | PK | | SYS-11 |
| `plan_id` | uuid | No | | FK → `plans` | | |
| `group_id` | uuid | No | | FK → `groups` | | |
| `actor_type` | text | Yes | | IN (`user`, `guest`, `agent`, `system`) | | |
| `actor_id` | uuid | No | | | User or guest ID | |
| `type` | text | Yes | | e.g. `plan_created`, `rsvp_changed`, `suggestion_resolved`, `organizer_changed`, `booking_confirmed`, `login_failed` | | |
| `payload` | jsonb | Yes | `'{}'` | | | |

Kept 1 year. Feeds the activity feed and the analytics funnel (SYS-10). `option_turned_down` (A5): `{option_id, reason}` when someone says why a place doesn't work for them; `reason` is their own short phrase (no fixed list; the same meaning shares one phrase, `app/memory/turn_downs.py`), never their full words; it feeds `rejects:<reason>` in `user_signals`.

---

## 2.8 Configuration (not tables)

| Item | Where | v9 |
|---|---|---|
| Categories, subcategories, required slots, venue max party | `registry/categories.yaml` | AG-03, FC#10 |
| Mock availability scenarios | `registry/availability_scenarios.yaml` (dev only) | CAL-05 |
| LLM model + settings | Environment / Secret Manager | LLM-01 |

---

## 2.9 Relationships

```
users ─┬── user_preferences
       ├── calendar_connections
       ├─< user_sessions, consents, user_signals, memory_suggestions, notifications
       ├─< friends >── users
       ├─< group_members >── groups ──── conversations (kind=group)
       ├── conversations (kind=assistant)
       └─< plans (organizer) ─┬─< plan_participants >── users | guests
                              ├─< plan_suggestions
                              ├─< availability_slots
                              ├─< plan_votes >── plan_options
                              ├─< plan_options ─< bookings
                              │                └< event_registrations
                              ├─< plan_invites ─< guests
                              ├── plan_summaries
                              ├── plan_recaps
                              │     └── plan_recap_videos
                              ├── plan_recap_candidates
                              ├── conversations (kind=plan)
                              └─< venue_feedback
conversations ─< messages
plans >── groups (optional)
```

---

## 2.10 LangGraph-managed (schema `langgraph`)

| Table | Purpose | Linked by |
|---|---|---|
| `checkpoints`, `checkpoint_writes`, `checkpoint_blobs` | Short-term memory | `thread_id` = `plans.id` (or `conversations.id` before a plan exists) |
| `store`, `store_vectors` | Long-term notes and facts + embeddings | Namespaces `("user", users.id, "notes")`, `("group", groups.id, "facts")` |

Created by `PostgresSaver.setup()` / `PostgresStore.setup()`; used only through LangGraph's API.

---

## 2.11 Not modeled — features the team cut

| Item | v9 rows | Add later as |
|---|---|---|
| Voting deadline, automatic booking threshold | PL-22, PL-30 | Columns on `plans` |
| Allergies, age / 21+, accessibility | PR-02, PR-14, PR-15 | Columns on `user_preferences` |
| Max travel, transport mode, budget per category | PR-08, PR-09, PR-18 | Columns on `user_preferences` |
| Special requests, cancellation reason | PL-18, PL-23 | Columns on `plans` |
| Favorite / blocked venues, blocked users | PR-16, GR-17 | Tables |
| Group type, icon, presence | GR-04, GR-19…24 | Columns on `groups` |
| Guest contact details, invite delivery | GU-04, GU-07 | Tables |
| Push tokens, SMS verification | SYS-03, U-15 | `push_tokens`, `phone_verified_at` |
| Mood boards, saved items, read receipts | PR-22, SYS-13, CV-12 | Tables |
| Writing events to Google Calendar | CAL-06 | `.ics` invite first; `calendar_event_id` on bookings later |

---

## 2.12 Indexes to create in the first migration

| Table | Index | Serves |
|---|---|---|
| `group_members` | `(user_id)`; partial unique `(group_id) WHERE role = 'admin'` | "My groups"; one admin per group |
| `plans` | `(organizer_id, status)`, `(group_id, status)` | Plans tab, group's open plans |
| `plan_participants` | `(user_id, response_status)`, `(plan_id)` | "Plans I'm invited to", attendees |
| `plan_options` | unique `(plan_id, source, external_id)`; unique `(plan_id, id)` | No duplicate options; vote FK target |
| `plan_votes` | PK `(plan_id, participant_id)`; `(plan_id, option_id)` | One vote each; vote counts per option |
| `bookings` | partial unique `(plan_id, option_id) WHERE status IN ('held','confirmed')`; `(status, hold_expires_at)` | No double booking; hold expiry sweep |
| `messages` | `(conversation_id, id)`, `(plan_id)` | Chat paging, replay; plan's messages |
| `conversations` | unique `(owner_user_id) WHERE kind = 'assistant'` | One assistant chat per user |
| `notifications` | `(user_id, read_at, created_at DESC)` | Bell badge, inbox |
| `activity_events` | `(plan_id, id)`, `(group_id, id)` | Activity feed |
| `memory_suggestions` | `(user_id, status)` | Pending suggestions |
| `user_signals` | PK `(user_id, signal)` | Agent reads all signals for a user |
| `plan_invites` | unique `(token_hash)`; `(expires_at)` | Link lookup, expiry |

---

## 2.13 Differences from v9 to confirm with the team

| # | v9 says | This model | Why |
|---|---|---|---|
| 1 | Group roles owner \| member | `admin` \| `member`, one admin per group for now | Decided in chat; one index to drop for multiple admins |
| 2 | Push token, phone OTP = Must | Not modeled | Web-only app with in-app alerts |
| 3 | Chat belongs to a plan (`plans.thread_id`) | `conversations` table with `assistant`, `plan`, `group` kinds | Covers the 1:1 chat, plan threads **and** the Friends-tab group chats in the user scenarios, without schema changes |
| 4 | "One shared plan store: MCP tables" | Same idea, in the API's Postgres: `plans`, `plan_participants`, `plan_options`, `plan_suggestions` | `apps/mcp` is archived; its table design is reused, not the service |
| 5 | Tri-state for dietary only | Tri-state for every preference list | The agent needs "never asked" vs "none" for cuisines and vibes too |
| 6 | Phone + separate country code | One `phone_e164` column | E.164 already contains the country code |
| 7 | Per-plan override + guest prefs (separate concepts) | One `plan_participants.plan_prefs` column | Same shape, same lifetime (the plan) |
| 8 | Times "ISO 8601 with tz offset" | `timestamptz` + `plans.timezone` | Postgres stores the instant; the venue timezone is kept for display |
| 9 | Friend list derived from shared groups only (GR-15); contacts sync cut (GR-18) | `friends` table for one-sided adds (contacts / @handle) + shared-group members; admin builds groups from friends | Admin needs a way to find people before a group exists; still no request flow |
| 10 | No voting; organizer decides (PL-20 out of MVP, PL-30) | **Advisory voting**: `plan_votes`, leading option gets the organizer's Book button; still no deadline or automatic threshold | Team decision 2026-10-08 (TEST_001); the organizer keeps the final say |
