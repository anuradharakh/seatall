# SeatAll — Data Model

**Status:** Proposed. Reflects the latest direction: **Postgres only** (no Firebase / Firestore), **own email + password login**, and the app delivered as a **web URL**. Where `MEMORY.md`, `ERD.md` or `ARCHITECTURE.md` still mention Firebase or Firestore, this file takes precedence until they're updated.

---

# Section 1 — Architecture decisions

## 1.1 Persistent storage

| Decision | Detail |
|---|---|
| Database | **One Cloud SQL for PostgreSQL instance** in the university GCP project |
| Environments | Two databases on that instance: `seatall_staging`, `seatall_prod` |
| Owned by us | All tables in Section 2.1–2.6, created with **SQLAlchemy models + Alembic migrations** |
| Owned by LangGraph | Checkpoint and store tables (Section 2.7) in a separate schema `langgraph`, created by the library — never migrated or queried directly by us |
| Extensions | `pgcrypto` (UUIDs), `citext` (case-insensitive email/handle), `vector` (pgvector) |
| Backups | Cloud SQL automated backups; point-in-time recovery on prod |
| Secrets | Secret Manager; calendar tokens encrypted with Cloud KMS before storing |

## 1.2 Login

| Decision | Detail |
|---|---|
| Method | Email + password, stored in `users` (no Firebase) |
| Password storage | **argon2id** hash only; plain passwords never stored or logged |
| Session | Short-lived access token + refresh token, sent as `HttpOnly`, `Secure`, `SameSite=Lax` cookies (works for the web app and the live-update stream) |
| Revocation | Refresh tokens stored hashed in `user_sessions`; logout / password change revokes them |
| Protection | Rate limit + temporary lockout after repeated failed logins; CSRF token on state-changing requests |
| Library | A proven auth library (e.g. FastAPI-Users or Authlib + passlib), not hand-written crypto |
| Password reset | `password_reset_tokens` table; needs an email provider — optional for the capstone |

## 1.3 Live chat sync (web)

| Decision | Detail |
|---|---|
| Delivery | The web app and API are served from the **same Cloud Run service and URL** (`/` = app, `/api` = API) |
| Live updates | **Server-Sent Events (SSE)**: each browser tab opens one stream, `GET /api/me/stream`, carrying events for all the user's groups |
| Fan-out across instances | **Postgres LISTEN/NOTIFY**: after saving a message, the API sends `NOTIFY group_events` with only IDs; every instance receives it and forwards to its connected users who are members of that group |
| Source of truth | Messages are rows in `messages` (Section 2.3). Notifications carry IDs only (NOTIFY payload limit 8 KB) |
| Ordering | By `messages.id` (database sequence), never by client clock |
| Reconnect / gaps | Each event is sent with its message ID; the browser reconnects automatically and sends `Last-Event-ID`; the server replays newer rows |
| History | `GET /api/groups/{id}/messages?before=<id>` loads older messages page by page |
| Event types | `message`, `plan_updated`, `agent_step` (SeatAll "thinking"), `notification` |
| Duplicate sends | `messages.client_msg_id` — a retried send with the same ID is ignored |
| Cloud Run settings | High concurrency (100+), `min-instances=1`, heartbeat every ~25 s, buffering off; one dedicated DB connection per instance for LISTEN |
| Agent replies | Sending a message queues an agent run (Cloud Tasks); the worker writes SeatAll's reply to `messages` and NOTIFYs — same path as human messages |

## 1.4 Short-term memory

| Decision | Detail |
|---|---|
| What it is | One plan's working state between agent runs: stage, what it's waiting on, this run's data |
| Technology | LangGraph **`PostgresSaver`** (`langgraph-checkpoint-postgres`) in the same Cloud SQL instance |
| Thread | **`thread_id = plans.id`** — one thread per plan, never per group or user |
| Pauses | Waits (`interrupt()`) for an open vote to reach majority, a 5-minute booking hold, and the host's confirmation |
| Never stored in it | Messages, votes, RSVPs, bookings, preferences, long-term memories — always read fresh from tables, so nothing goes stale while paused |
| Retention | Latest checkpoint + last 20 kept per plan; all deleted 30 days after the plan is completed or cancelled |

## 1.5 Long-term memory

| Decision | Detail |
|---|---|
| What it is | What SeatAll learns across plans, about each user and each group |
| Loose facts | LangGraph **`PostgresStore` + pgvector**, embeddings from **Vertex AI**. Namespaces `("user", user_id, "notes")` and `("group", group_id, "facts")` |
| Structured learning | Our tables: `user_signals` (tastes from votes, rejections, feedback, attendance) and `memory_suggestions` (profile changes waiting for the person's approval) |
| When written | **In the background** after a plan completes (Cloud Tasks) + a nightly sweep — never during the chat |
| Consent | Anything that would change someone's profile becomes a suggestion; only that person's tap applies it. Allergies are never inferred |
| When read | Each agent run searches the group's facts + notes of **attending** participants only (`going` / `maybe`); declined members' data is not used |
| Privacy | One person's data is never quoted to the group — only aggregates ("one vegetarian") |
| Decay | Memories unused for 12 months are deleted; signal weights decay over time |

## 1.6 Run context (not stored)

Each agent run assembles ~3–4K tokens in code: plan state, the plan's last ~20 messages, a rolling plan summary, one line per other open plan, the group summary and norms, attendees' preferences (aggregated) and the top relevant memories. Discarded after the run.

---

# Section 2 — Data model

## Conventions

| Convention | Rule |
|---|---|
| Primary keys | `uuid` with default `gen_random_uuid()`, except `messages.id` (`bigint` identity, for ordering) |
| Timestamps | `timestamptz`. Every table has `created_at not null default now()`; mutable tables also `updated_at not null default now()` |
| Enumerations | `text` with a `CHECK (col IN (...))` constraint (allowed values listed in each table) |
| Arrays | `text[]` default `'{}'` (never null) |
| Required | **Yes** = `NOT NULL`. **No** = nullable |
| Deletes | `ON DELETE CASCADE` from parent unless noted; user deletion is a soft delete first (see `users.deleted_at`) |

Columns `created_at` / `updated_at` are omitted from the tables below for brevity.

---

## 2.1 People and login

### `users`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | Assigned by SeatAll |
| `email` | citext | Yes | | UNIQUE | Login; never shown to other members |
| `password_hash` | text | Yes | | | argon2id hash |
| `email_verified_at` | timestamptz | No | | | Set when email is verified (optional for capstone) |
| `first_name` | text | Yes | | length 1–50 | Shown in groups |
| `last_name` | text | No | | length ≤ 50 | |
| `handle` | citext | Yes | | UNIQUE, `^[a-z0-9_]{3,30}$` | `@username`; mentions and "which Sam?" |
| `phone` | text | No | | E.164 format | Collected at the reservation step only |
| `photo_url` | text | No | | | |
| `home_city` | text | Yes | `'Chicago'` | | |
| `timezone` | text | Yes | `'America/Chicago'` | IANA name | Assigned from the browser; never asked |
| `status` | text | Yes | `'active'` | IN (`active`, `locked`, `deleted`) | |
| `failed_login_count` | int | Yes | `0` | ≥ 0 | For lockout |
| `locked_until` | timestamptz | No | | | Temporary lockout end |
| `last_login_at` | timestamptz | No | | | |
| `deleted_at` | timestamptz | No | | | Soft delete; hard delete after 30 days |

### `user_sessions`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `user_id` | uuid | Yes | | FK → `users.id` | |
| `refresh_token_hash` | text | Yes | | UNIQUE | Only the hash is stored |
| `user_agent` | text | No | | | Browser info, for "your devices" |
| `expires_at` | timestamptz | Yes | | | |
| `revoked_at` | timestamptz | No | | | Set on logout / password change |
| `last_used_at` | timestamptz | No | | | |

### `password_reset_tokens` *(optional for capstone)*

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `user_id` | uuid | Yes | | FK → `users.id` | |
| `token_hash` | text | Yes | | UNIQUE | |
| `expires_at` | timestamptz | Yes | | | ~1 hour |
| `used_at` | timestamptz | No | | | One-time use |

### `user_preferences`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `user_id` | uuid | Yes | | PK, FK → `users.id` | One row per user |
| `dietary` | text[] | Yes | `'{}'` | | vegetarian, vegan, halal… (onboarding) |
| `allergies` | text[] | Yes | `'{}'` | | User-stated only; never inferred |
| `cuisines` | text[] | Yes | `'{}'` | | Liked, most liked first (chat) |
| `avoid` | text[] | Yes | `'{}'` | | Disliked cuisines / venue types (chat) |
| `vibes` | text[] | Yes | `'{}'` | | quiet, lively… (later, not onboarding) |
| `budget_per_person` | int | No | | > 0 | Default budget, USD |
| `budget_by_activity` | jsonb | No | | | `{"dining": 40, "drinks": 25}` |
| `home_neighborhood` | text | No | | | For choosing a fair meeting area |
| `max_distance_miles` | int | No | | > 0 | Soft limit… |
| `max_travel_strict` | boolean | Yes | `false` | | …unless the user says it's firm |
| `transport_modes` | text[] | Yes | `'{}'` | values IN (`walk`, `transit`, `drive`, `rideshare`) | |
| `preferred_times` | jsonb | No | | | `{"weeknights": ["18:00-21:00"]}` |
| `declined_fields` | text[] | Yes | `'{}'` | | "Prefer not to say" — never asked again |
| `field_sources` | jsonb | Yes | `'{}'` | | Per field: `onboarding` / `chat` / `accepted_suggestion` |

### `friendships`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `user_id` | uuid | Yes | | PK (with `friend_id`), FK → `users.id` | |
| `friend_id` | uuid | Yes | | PK, FK → `users.id`, ≠ `user_id` | Stored in both directions |
| `source` | text | Yes | | IN (`contacts`, `invite`, `group`, `manual`) | Contacts sync stores matches only |

### `calendar_connections`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `user_id` | uuid | Yes | | PK, FK → `users.id` | One connection per user |
| `provider` | text | Yes | `'google'` | IN (`google`) | Outlook / Apple out of scope |
| `account_email` | text | Yes | | | Google account connected |
| `encrypted_refresh_token` | bytea | Yes | | | Encrypted with Cloud KMS |
| `kms_key_version` | text | Yes | | | For key rotation |
| `scopes` | text[] | Yes | `'{}'` | | Free/busy only |
| `status` | text | Yes | `'active'` | IN (`active`, `broken`, `revoked`) | |
| `connected_at` | timestamptz | Yes | `now()` | | |
| `last_used_at` | timestamptz | No | | | |

Busy times are fetched live and never stored.

### `consents`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `user_id` | uuid | Yes | | FK → `users.id` | |
| `kind` | text | Yes | | IN (`terms`, `privacy`, `calendar`, `contacts`, `memory`) | |
| `version` | text | Yes | | | Policy version accepted |
| `granted_at` | timestamptz | Yes | `now()` | | |
| `revoked_at` | timestamptz | No | | | |

---

## 2.2 Groups and guests

### `groups`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `kind` | text | Yes | `'group'` | IN (`personal`, `pair`, `group`) | Personal = user + SeatAll; pair = 1:1 |
| `name` | text | Yes | | length 1–80 | |
| `aliases` | text[] | Yes | `'{}'` | | "uni crew" — for resolving names |
| `cadence` | text | Yes | `'ad_hoc'` | IN (`one_off`, `weekly`, `biweekly`, `monthly`, `ad_hoc`) | "How often do you meet?" |
| `status` | text | Yes | `'active'` | IN (`active`, `archived`) | `one_off` groups archive after the meetup |
| `norms` | text[] | Yes | `'{}'` | | "we split evenly" |
| `summary` | text | No | | | Group profile, written by memory consolidation |
| `summary_updated_at` | timestamptz | No | | | |
| `last_meetup_at` | timestamptz | No | | | For cadence reminders |
| `last_processed_msg_id` | bigint | No | | FK → `messages.id` | Agent worker cursor |
| `created_by` | uuid | Yes | | FK → `users.id` | |

### `group_members`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `group_id` | uuid | Yes | | PK (with `user_id`), FK → `groups.id` | |
| `user_id` | uuid | Yes | | PK, FK → `users.id` | |
| `role` | text | Yes | `'member'` | IN (`admin`, `member`) | Admin manages members and settings |
| `status` | text | Yes | `'invited'` | IN (`invited`, `active`, `left`, `removed`) | |
| `notify_level` | text | Yes | `'all'` | IN (`all`, `mentions`, `none`) | |
| `joined_at` | timestamptz | No | | | |
| `left_at` | timestamptz | No | | | |

At least one `active` admin per group (enforced in the API).

### `guests`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | Someone invited who isn't on SeatAll |
| `group_id` | uuid | Yes | | FK → `groups.id` | |
| `invited_by` | uuid | Yes | | FK → `users.id` | |
| `name` | text | Yes | | | |
| `contact` | text | No | | | Phone or email, for the invite only |
| `invite_token_hash` | text | Yes | | UNIQUE | Invite link; only the hash stored |
| `token_expires_at` | timestamptz | Yes | | | |
| `prefs` | jsonb | No | | | Diet, budget, cuisines |
| `prefs_source` | text | No | | IN (`friend`, `self`) | Stated by inviter, or filled via link |
| `status` | text | Yes | `'invited'` | IN (`invited`, `responded`, `joined`) | |
| `joined_user_id` | uuid | No | | FK → `users.id` | Set when the guest signs up |

Deleted 30 days after their last plan completes, unless they join.

---

## 2.3 Chat

### `messages`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | bigint | Yes | identity | PK | Ordering + SSE event ID |
| `group_id` | uuid | Yes | | FK → `groups.id` | |
| `plan_id` | uuid | No | | FK → `plans.id` | Set by the plan resolver; null for general chat |
| `sender_type` | text | Yes | | IN (`user`, `seatall`, `system`) | |
| `sender_user_id` | uuid | No | | FK → `users.id`; required when `sender_type = 'user'` | |
| `text` | text | No | | length ≤ 2000 | |
| `cards` | jsonb | No | | | Venue cards, vote card, booking card |
| `reply_to_id` | bigint | No | | FK → `messages.id` | |
| `mentions_seatall` | boolean | Yes | `false` | | `@SeatAll` used |
| `client_msg_id` | uuid | No | | UNIQUE (with `sender_user_id`) | Ignores duplicate sends |
| `edited_at` | timestamptz | No | | | |
| `deleted_at` | timestamptz | No | | | Sender deleted it; text cleared |

CHECK: `text` or `cards` is present. Index: `(group_id, id)`.

---

## 2.4 Plans, voting and booking

### `plans`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | Also the LangGraph `thread_id` |
| `group_id` | uuid | Yes | | FK → `groups.id` | |
| `title` | text | Yes | | | "Friday dinner"; auto-named, editable |
| `host_id` | uuid | Yes | | FK → `users.id`; must be an active member | Only the host can book. Defaults to the creator |
| `stage` | text | Yes | `'DRAFT'` | IN (`DRAFT`, `DETAILS_COMPLETE`, `OPTIONS_PROPOSED`, `VOTING`, `VENUE_SELECTED`, `AWAITING_CONFIRMATION`, `BOOKED`, `COMPLETED`, `CANCELLED`) | |
| `revision` | int | Yes | `1` | ≥ 1 | +1 on reschedule (back to `DRAFT`) |
| `activity` | text | No | | e.g. `dining`, `drinks`, `event` | |
| `occasion` | text | No | | | Birthday, farewell… |
| `date` | date | No | | | |
| `time_of_day` | text | No | | | "19:00" or "evening" |
| `time_flexibility` | text | No | | | `exact`, `±1h`, `any evening` |
| `duration_minutes` | int | No | | > 0 | |
| `area` | text | No | | | Neighborhood chosen for the plan |
| `party_size` | int | No | | > 0 | Derived from RSVPs + plus-ones + guests |
| `budget_per_person` | int | No | | > 0 | |
| `dietary` | text[] | Yes | `'{}'` | | Union of attending participants |
| `special_requests` | text | No | | | |
| `selected_place_id` | text | No | | | Winning option |
| `selected_time` | timestamptz | No | | | |
| `version` | int | Yes | `1` | | Optimistic locking |
| `created_by` | uuid | Yes | | FK → `users.id` | |
| `completed_at` | timestamptz | No | | | |

### `plan_participants`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `plan_id` | uuid | Yes | | FK → `plans.id` | |
| `user_id` | uuid | No | | FK → `users.id` | Exactly one of `user_id` / `guest_id` |
| `guest_id` | uuid | No | | FK → `guests.id` | |
| `rsvp` | text | Yes | `'invited'` | IN (`invited`, `going`, `maybe`, `declined`) | |
| `plus_ones` | int | Yes | `0` | 0–10 | Extra unnamed guests |
| `notify_level` | text | Yes | `'all'` | IN (`all`, `final_only`) | Becomes `final_only` when declined |
| `responded_at` | timestamptz | No | | | |
| `attended` | boolean | No | | | Set after the event |

CHECK: exactly one of `user_id`, `guest_id`. UNIQUE `(plan_id, user_id)`, UNIQUE `(plan_id, guest_id)`.

### `plan_candidates`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `plan_id` | uuid | Yes | | PK (with `place_id`), FK → `plans.id` | |
| `place_id` | text | Yes | | PK | Google `place_id` or Luma event ID |
| `source` | text | Yes | `'google_places'` | IN (`google_places`, `luma`) | |
| `rank` | int | Yes | | ≥ 1 | |
| `score` | numeric(5,2) | Yes | | 0–100 | Group fit from `consensus.py` |
| `reasons` | jsonb | Yes | `'[]'` | | "fits vegetarian + budget" |
| `snapshot` | jsonb | Yes | | | Name, area, price, phone, reservable, photo refs |

### `votes`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `plan_id` | uuid | Yes | | PK (with `user_id`), FK → `plans.id` | |
| `user_id` | uuid | Yes | | PK, FK → `users.id` | One vote per person per plan |
| `place_id` | text | Yes | | FK `(plan_id, place_id)` → `plan_candidates` | Must be one of the plan's options |

Only `going` / `maybe` participants can vote (API). Winner = first option reaching the majority threshold: 1 → 1, 2 → 2, 3 → 2, 4+ → 75% rounded up. No deadline.

### `suggestion_rejections`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `plan_id` | uuid | Yes | | FK → `plans.id` | |
| `place_id` | text | Yes | | | |
| `rejected_by` | uuid | No | | FK → `users.id` | Null = rejected by the group vote |
| `reason_code` | text | Yes | | IN (`too_far`, `too_pricey`, `cuisine`, `vibe`, `dietary`, `been_there`, `other`) | |
| `reason_text` | text | No | | | |

### `bookings`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `plan_id` | uuid | Yes | | FK → `plans.id` | |
| `place_id` | text | Yes | | | |
| `booked_by` | uuid | Yes | | FK → `users.id`; must equal `plans.host_id` | |
| `time` | timestamptz | Yes | | | |
| `party_size` | int | Yes | | > 0 | |
| `provider` | text | Yes | `'mock'` | IN (`mock`, `opentable`, `luma`) | |
| `status` | text | Yes | `'held'` | IN (`held`, `confirmed`, `failed`, `not_reservable`, `cancelled`) | |
| `hold_expires_at` | timestamptz | No | | | 5-minute hold |
| `confirmation_number` | text | No | | | |
| `deposit_required` | boolean | No | | | Shown before confirming |
| `cancellation_policy` | text | No | | | Shown before confirming |
| `venue_phone` | text | No | | | When the venue doesn't take reservations |
| `signup_url` | text | No | | | Events: sign-up link only |
| `external_ref` | text | No | | | Provider's reference |
| `idempotency_key` | text | Yes | | UNIQUE | Prevents double-booking on retry |

At most one `held` or `confirmed` booking per plan (partial unique index).

### `plan_summaries`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `plan_id` | uuid | Yes | | PK, FK → `plans.id` | |
| `summary` | text | Yes | | | Rolling summary of older plan messages |
| `covers_until_msg_id` | bigint | Yes | | FK → `messages.id` | Last message included |

---

## 2.5 History and learning (long-term memory tables we own)

### `venue_feedback` (private per user)

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `plan_id` | uuid | Yes | | PK (with `user_id`), FK → `plans.id` | |
| `user_id` | uuid | Yes | | PK, FK → `users.id` | |
| `place_id` | text | Yes | | | |
| `rating` | smallint | Yes | | IN (−1, 1) | 👎 / 👍 |
| `comment` | text | No | | | |

### `venue_history` (group-level aggregate)

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `group_id` | uuid | Yes | | PK (with `plan_id`), FK → `groups.id` | |
| `plan_id` | uuid | Yes | | PK, FK → `plans.id` | |
| `place_id` | text | Yes | | | |
| `visited_on` | date | Yes | | | |
| `thumbs_up` | int | Yes | `0` | ≥ 0 | From `venue_feedback` |
| `thumbs_down` | int | Yes | `0` | ≥ 0 | |

### `user_signals`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `user_id` | uuid | Yes | | PK (with `signal`), FK → `users.id` | |
| `signal` | text | Yes | | PK | `cuisine:thai`, `vibe:quiet`, `rejects:too_far` |
| `weight` | numeric(4,3) | Yes | | 0–1 | Decays over time |
| `evidence_count` | int | Yes | `1` | ≥ 1 | |
| `last_seen_at` | timestamptz | Yes | | | |

Recomputed nightly from votes, rejections, feedback and attendance.

### `memory_suggestions`

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `user_id` | uuid | Yes | | FK → `users.id` | Who it's about; only they can accept |
| `group_id` | uuid | No | | FK → `groups.id` | Where it came from |
| `plan_id` | uuid | No | | FK → `plans.id` | |
| `field` | text | Yes | | e.g. `dietary`, `avoid`, `budget_per_person` | Preference field |
| `value` | text | Yes | | | `vegan` |
| `quote` | text | Yes | | | What they said |
| `status` | text | Yes | `'pending'` | IN (`pending`, `accepted`, `dismissed`) | |
| `resolved_at` | timestamptz | No | | | |

---

## 2.6 System

### `notifications` (in-app)

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `user_id` | uuid | Yes | | FK → `users.id` | Recipient |
| `group_id` | uuid | No | | FK → `groups.id` | |
| `plan_id` | uuid | No | | FK → `plans.id` | |
| `type` | text | Yes | | IN (`plan_created`, `vote_needed`, `host_nudge`, `booking_confirmed`, `plan_cancelled`, `plan_rescheduled`, `cadence_reminder`, `memory_suggestion`) | |
| `body` | text | Yes | | | Text shown in the app |
| `read_at` | timestamptz | No | | | |

Delivered live as an SSE `notification` event; kept 90 days.

### `events` (audit log)

| Column | Type | Required | Default | Constraints | Description |
|---|---|---|---|---|---|
| `id` | uuid | Yes | `gen_random_uuid()` | PK | |
| `group_id` | uuid | No | | FK → `groups.id` | |
| `plan_id` | uuid | No | | FK → `plans.id` | |
| `actor_id` | uuid | No | | FK → `users.id`; null = SeatAll / system | |
| `type` | text | Yes | | e.g. `rsvp_changed`, `vote_cast`, `host_changed`, `booking_confirmed`, `plan_rescheduled`, `login_failed` | |
| `payload` | jsonb | Yes | `'{}'` | | Details |

Kept 1 year. Also feeds the analytics funnel.

---

## 2.7 LangGraph-managed (same instance, schema `langgraph`)

Created by `PostgresSaver.setup()` and `PostgresStore.setup()`. We use them only through LangGraph's API; columns can change between library versions.

| Table | Purpose | Linked to our data by |
|---|---|---|
| `checkpoints`, `checkpoint_writes`, `checkpoint_blobs` | Short-term memory — each plan's graph state | `thread_id` = `plans.id` (logical, no FK) |
| `store` | Long-term memory items (text, kind, source plan, confidence) | Namespace `("user", users.id, "notes")`, `("group", groups.id, "facts")` |
| `store_vectors` | Embeddings for semantic search (pgvector) | Same keys as `store` |

Deleting a plan's checkpoints or a user's memories is done through the LangGraph API, not by database cascades.

---

## 2.8 Relationships at a glance

```
users ─┬─< user_sessions
       ├─< password_reset_tokens
       ├── user_preferences
       ├── calendar_connections
       ├─< consents
       ├─< friendships >─ users
       ├─< group_members >─ groups ─┬─< guests
       │                            ├─< messages
       │                            ├─< venue_history
       │                            └─< plans ─┬─< plan_participants >─ users | guests
       │                                       ├─< plan_candidates ─< votes >─ users
       │                                       ├─< suggestion_rejections
       │                                       ├─< bookings
       │                                       ├── plan_summaries
       │                                       └─< venue_feedback >─ users
       ├─< user_signals
       ├─< memory_suggestions
       ├─< notifications
       └─< events
```

`─<` = one-to-many, `──` = one-to-one.
