# SeatAll — Entity Relationship Diagram

Matches the table definitions in [`MEMORY.md`](./MEMORY.md) §3 and §5.3. If the two ever disagree, update both in the same change.

Three groups of storage:

1. **App tables** (Cloud SQL Postgres, owned by us, migrated with Alembic) — §1
2. **LangGraph tables** (same Cloud SQL instance, schema `langgraph`, created and migrated by the library — **not** by Alembic) — §2
3. **Firestore documents** (realtime projection for phones, not source of truth) — §3

---

## 1. App tables (Postgres)

### 1a. People, groups and guests

```mermaid
erDiagram
    USERS ||--o| USER_PREFERENCES : "states"
    USERS ||--o| CALENDAR_CONNECTIONS : "connects"
    USERS ||--o{ PUSH_TOKENS : "registers"
    USERS ||--o{ CONSENTS : "grants"
    USERS ||--o{ FRIENDSHIPS : "has"
    USERS ||--o{ GROUP_MEMBERS : "joins"
    GROUPS ||--o{ GROUP_MEMBERS : "has"
    USERS ||--o{ GROUPS : "creates"
    GROUPS ||--o{ GUESTS : "invites"
    USERS ||--o{ GUESTS : "invited by"

    USERS {
        uuid id PK
        text firebase_uid UK
        text first_name
        text last_name
        citext handle UK "@username"
        citext email UK "never shown to others"
        text phone "collected at reservation step"
        text photo_url
        text home_city
        text timezone "assigned, never asked"
        text status "active or deleted"
        timestamptz deleted_at
        timestamptz created_at
        timestamptz updated_at
    }

    USER_PREFERENCES {
        uuid user_id PK, FK
        text_array dietary
        text_array allergies "user-stated only"
        text_array cuisines
        text_array avoid
        text_array vibes
        int budget_per_person
        jsonb budget_by_activity
        text home_neighborhood
        int max_distance_miles
        boolean max_travel_strict
        text_array transport_modes
        jsonb preferred_times
        text_array declined_fields "prefer not to say"
        jsonb field_sources
        timestamptz updated_at
    }

    FRIENDSHIPS {
        uuid user_id PK, FK
        uuid friend_id PK, FK
        text source "contacts, invite, group, manual"
        timestamptz created_at
    }

    CALENDAR_CONNECTIONS {
        uuid user_id PK, FK
        text provider
        text account_email
        bytea encrypted_refresh_token "Cloud KMS"
        text kms_key_version
        text_array scopes
        text status "active, broken, revoked"
        timestamptz connected_at
        timestamptz last_used_at
    }

    PUSH_TOKENS {
        uuid id PK
        uuid user_id FK
        text token UK
        text platform
        timestamptz last_seen_at
    }

    CONSENTS {
        uuid id PK
        uuid user_id FK
        text kind "terms, privacy, calendar, contacts, memory"
        text version
        timestamptz granted_at
        timestamptz revoked_at
    }

    GROUPS {
        uuid id PK "also Firestore chat id"
        text kind "personal, pair, group"
        text name
        text_array aliases
        text cadence "one_off, weekly, biweekly, monthly, ad_hoc"
        text status "active or archived"
        text_array norms
        timestamptz last_meetup_at
        uuid created_by FK
        text summary "group profile"
        timestamptz summary_updated_at
        timestamptz last_processed_msg_at "worker cursor"
        timestamptz created_at
    }

    GROUP_MEMBERS {
        uuid group_id PK, FK
        uuid user_id PK, FK
        text role "admin or member"
        text status "invited, active, left, removed"
        text notify_level "all, mentions, none"
        timestamptz joined_at
        timestamptz left_at
    }

    GUESTS {
        uuid id PK
        uuid group_id FK
        uuid invited_by FK
        text name
        text contact
        text invite_token_hash UK
        timestamptz token_expires_at
        jsonb prefs
        text prefs_source "friend or self"
        text status "invited, responded, joined"
        uuid joined_user_id FK
        timestamptz created_at
    }
```

### 1b. Plans, voting and booking

```mermaid
erDiagram
    GROUPS ||--o{ PLANS : "contains"
    USERS ||--o{ PLANS : "hosts"
    PLANS ||--o{ PLAN_PARTICIPANTS : "invites"
    USERS |o--o{ PLAN_PARTICIPANTS : "attends as user"
    GUESTS |o--o{ PLAN_PARTICIPANTS : "attends as guest"
    PLANS ||--o{ PLAN_CANDIDATES : "proposes"
    PLAN_CANDIDATES ||--o{ VOTES : "receives"
    USERS ||--o{ VOTES : "casts"
    PLANS ||--o{ SUGGESTION_REJECTIONS : "rejects"
    USERS |o--o{ SUGGESTION_REJECTIONS : "rejected by"
    PLANS ||--o{ BOOKINGS : "booked as"
    USERS ||--o{ BOOKINGS : "books"
    PLANS ||--o| PLAN_SUMMARIES : "summarized by"

    GROUPS {
        uuid id PK
    }
    USERS {
        uuid id PK
    }
    GUESTS {
        uuid id PK
    }

    PLANS {
        uuid id PK "also LangGraph thread_id"
        uuid group_id FK
        text title
        uuid host_id FK "only host can book"
        text stage
        int revision "plus 1 on reschedule"
        text activity
        text occasion
        date date
        text time_of_day
        text time_flexibility
        int duration_minutes
        text area
        int party_size
        int budget_per_person
        text_array dietary "attendees only"
        text special_requests
        text selected_place_id
        timestamptz selected_time
        int version "optimistic lock"
        uuid created_by FK
        timestamptz completed_at
        timestamptz created_at
        timestamptz updated_at
    }

    PLAN_PARTICIPANTS {
        uuid id PK
        uuid plan_id FK
        uuid user_id FK "user or guest"
        uuid guest_id FK "user or guest"
        text rsvp "invited, going, maybe, declined"
        int plus_ones
        text notify_level "all or final_only"
        timestamptz responded_at
        boolean attended
    }

    PLAN_CANDIDATES {
        uuid plan_id PK, FK
        text place_id PK "Google place_id or Luma id"
        text source "google_places or luma"
        int rank
        numeric score
        jsonb reasons
        jsonb snapshot "incl phone, reservable, photo refs"
        timestamptz created_at
    }

    VOTES {
        uuid plan_id PK, FK
        uuid user_id PK, FK
        text place_id FK "one of plan_candidates"
        timestamptz created_at
        timestamptz updated_at
    }

    SUGGESTION_REJECTIONS {
        uuid id PK
        uuid plan_id FK
        text place_id
        uuid rejected_by FK "null means group vote"
        text reason_code
        text reason_text
        timestamptz created_at
    }

    BOOKINGS {
        uuid id PK
        uuid plan_id FK
        text place_id
        uuid booked_by FK "must equal plans.host_id"
        timestamptz time
        int party_size
        text provider "mock, opentable, luma"
        text status "held, confirmed, failed, not_reservable, cancelled"
        timestamptz hold_expires_at "5 min hold"
        text confirmation_number
        boolean deposit_required
        text cancellation_policy
        text venue_phone
        text signup_url
        text external_ref
        text idempotency_key UK
        timestamptz created_at
    }

    PLAN_SUMMARIES {
        uuid plan_id PK, FK
        text summary
        timestamptz covers_until_msg_at
        timestamptz updated_at
    }
```

### 1c. History, memory, notifications and audit

```mermaid
erDiagram
    PLANS ||--o{ VENUE_FEEDBACK : "rated in"
    USERS ||--o{ VENUE_FEEDBACK : "gives"
    GROUPS ||--o{ VENUE_HISTORY : "records"
    PLANS ||--o| VENUE_HISTORY : "becomes"
    USERS ||--o{ USER_SIGNALS : "has learned"
    USERS ||--o{ MEMORY_SUGGESTIONS : "is about"
    PLANS ||--o{ MEMORY_SUGGESTIONS : "came from"
    USERS ||--o{ NOTIFICATIONS : "receives"
    PLANS |o--o{ NOTIFICATIONS : "about"
    PLANS ||--o{ EVENTS : "logs"
    USERS ||--o{ EVENTS : "acts in"

    GROUPS {
        uuid id PK
    }
    USERS {
        uuid id PK
    }
    PLANS {
        uuid id PK
    }

    VENUE_FEEDBACK {
        uuid plan_id PK, FK
        uuid user_id PK, FK
        text place_id
        smallint rating "plus or minus 1"
        text comment
        timestamptz created_at
    }

    VENUE_HISTORY {
        uuid group_id PK, FK
        uuid plan_id PK, FK
        text place_id
        date visited_on
        int thumbs_up
        int thumbs_down
    }

    USER_SIGNALS {
        uuid user_id PK, FK
        text signal PK "e.g. cuisine:thai, rejects:too_far"
        numeric weight "decays"
        int evidence_count
        timestamptz last_seen_at
    }

    MEMORY_SUGGESTIONS {
        uuid id PK
        uuid user_id FK "only they can accept"
        uuid group_id FK
        uuid plan_id FK
        text field
        text value
        text quote
        text status "pending, accepted, dismissed"
        timestamptz created_at
        timestamptz resolved_at
    }

    NOTIFICATIONS {
        uuid id PK
        uuid user_id FK
        uuid group_id FK
        uuid plan_id FK
        text type "plan_created, host_nudge, vote_needed, ..."
        text status "sent, failed, opened"
        timestamptz sent_at
    }

    EVENTS {
        uuid id PK
        uuid plan_id FK
        uuid actor_id FK
        text type
        jsonb payload
        timestamptz created_at
    }
```

### Key constraints

| Constraint | Where enforced |
|---|---|
| One vote per user per plan | PK `votes(plan_id, user_id)` |
| Vote must be for one of the plan's candidates | FK `votes(plan_id, place_id)` → `plan_candidates(plan_id, place_id)` |
| Only `going` / `maybe` participants vote | API |
| Winner = first option reaching the majority threshold (`MEMORY.md` §3.6) | API / domain code |
| Exactly one of `user_id` / `guest_id` on a participant | CHECK constraint on `plan_participants` |
| One participant row per user (or guest) per plan | Unique `(plan_id, user_id)`, unique `(plan_id, guest_id)` |
| `bookings.booked_by = plans.host_id` at booking time | API (inside the booking transaction) |
| At most one `held` or `confirmed` booking per plan | Partial unique index on `bookings(plan_id) where status in ('held','confirmed')` |
| No double booking on retry | Unique `bookings.idempotency_key` |
| Plan host must be an active group member | API |
| Concurrent plan edits | `plans.version` optimistic locking |

### Indexes worth creating up front

- `plans (group_id, stage)` — open plans in a group
- `plan_participants (plan_id, rsvp)` — attendees
- `group_members (user_id)` — "my groups"
- `groups (status, cadence, last_meetup_at)` — cadence reminders
- `bookings (status, hold_expires_at)` — expiring holds
- `guests (token_expires_at)` — expiring invites
- `events (plan_id, created_at)` — audit timeline
- `memory_suggestions (user_id, status)` — pending suggestions
- `venue_history (group_id, visited_on desc)` — recent venues
- `suggestion_rejections (plan_id)`, `notifications (user_id, sent_at desc)`

---

## 2. LangGraph-managed tables (same Cloud SQL instance)

Created by `PostgresSaver.setup()` and `PostgresStore.setup()`. Linked to app tables **logically** (by ID values), not by foreign keys. Exact columns can change between library versions — don't write migrations or queries against them; use the LangGraph APIs.

```mermaid
erDiagram
    PLANS ||..o{ LG_CHECKPOINTS : "thread_id = plans.id"
    LG_CHECKPOINTS ||--o{ LG_CHECKPOINT_WRITES : "has"
    LG_CHECKPOINTS ||--o{ LG_CHECKPOINT_BLOBS : "has"
    USERS ||..o{ LG_STORE : "prefix user.id.notes"
    GROUPS ||..o{ LG_STORE : "prefix group.id.facts"
    LG_STORE ||--o{ LG_STORE_VECTORS : "embedded as"

    PLANS {
        uuid id PK
    }
    USERS {
        uuid id PK
    }
    GROUPS {
        uuid id PK
    }
    LG_CHECKPOINTS {
        text thread_id PK "plan id"
        text checkpoint_ns PK
        text checkpoint_id PK
        text parent_checkpoint_id
        jsonb checkpoint "small graph state"
        jsonb metadata
    }
    LG_CHECKPOINT_WRITES {
        text thread_id PK
        text checkpoint_ns PK
        text checkpoint_id PK
        text task_id PK
        int idx PK
        text channel
    }
    LG_CHECKPOINT_BLOBS {
        text thread_id PK
        text checkpoint_ns PK
        text channel PK
        text version PK
    }
    LG_STORE {
        text prefix PK "namespace"
        text key PK
        jsonb value "text, kind, source_plan_id, confidence"
        timestamptz created_at
        timestamptz updated_at
    }
    LG_STORE_VECTORS {
        text prefix PK
        text key PK
        text field_name PK
        vector embedding "pgvector, Vertex AI embeddings"
    }
```

Dotted lines = logical link only (no FK). Deletion must therefore be done in code:
- Plan cleanup → delete the thread via the checkpointer API.
- Account deletion → delete the `("user", <id>, …)` namespace via the store API.

---

## 3. Firestore documents (projection)

Not relational and not the source of truth. Rebuilt from Postgres if ever lost (except message text, which is backed up).

```
groups/{groupId}                        ← groups + group_members
  name, kind
  memberUids[]                          ← group_members where status = active
  adminUids[]                           ← group_members where role = admin

groups/{groupId}/messages/{msgId}       ← chat (source of truth for message text)
  senderId, senderName, text
  planId?                               → plans.id (set by plan resolver)
  replyTo?, cards?, createdAt

groups/{groupId}/plans/{planId}         ← plans + participants + votes + bookings
  title, stage, date, venue
  hostUid                               ← plans.host_id (drives Book button)
  voteCounts{place_id: n}               ← votes
  votesNeeded                           ← majority threshold (MEMORY.md §3.6)
  rsvpCounts{going, maybe, declined}    ← plan_participants
  bookingStatus                         ← bookings.status (held, confirmed, …)
```

Security rules: read if `request.auth.uid in memberUids`; no client writes.
