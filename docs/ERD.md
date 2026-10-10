# SeatAll — Entity Relationship Diagram (v2)

Matches [`DATA_MODEL.md`](./DATA_MODEL.md) v2 (column types, required/optional, constraints and descriptions are there). If the two disagree, `DATA_MODEL.md` wins — update both in the same change.

Storage groups:

1. **App tables** — one Cloud SQL Postgres database, owned by us, migrated with Alembic (§1)
2. **LangGraph tables** — same database, schema `langgraph`, created by the library (§2)

No Firestore: chat messages are Postgres rows; live delivery is SSE + LISTEN/NOTIFY.

---

## 1a. People, login and groups

```mermaid
erDiagram
    USERS ||--o| USER_PREFERENCES : "states"
    USERS ||--o| CALENDAR_CONNECTIONS : "connects"
    USERS ||--o{ USER_SESSIONS : "signs in"
    USERS ||--o{ PASSWORD_RESET_TOKENS : "resets"
    USERS ||--o{ CONSENTS : "grants"
    USERS ||--o{ FRIENDS : "adds"
    USERS ||--o{ GROUP_MEMBERS : "joins"
    GROUPS ||--o{ GROUP_MEMBERS : "has"
    USERS ||--o{ GROUPS : "creates"

    USERS {
        uuid id PK
        citext email UK
        text password_hash "argon2id, null if Google only"
        text google_sub UK
        text full_name
        text display_name
        citext handle UK
        text photo_url
        text phone_e164 "added at reservation step"
        text timezone "from browser"
        text status "active, locked, deleted"
        int failed_login_count
        timestamptz locked_until
        timestamptz last_login_at
        timestamptz deleted_at
    }
    USER_PREFERENCES {
        uuid user_id PK, FK
        text_array dietary "null = never answered"
        text_array cuisines_like
        text_array cuisines_dislike
        text_array vibes
        text_array activity_interests
        smallint budget_tier "1 to 4"
        text home_address "owner only"
        numeric home_lat
        numeric home_lng
        text home_area "shown to others"
        text home_city
        text_array preferred_times "6 weekday/weekend toggles"
        text_array declined_fields
        jsonb field_meta "source + updated_at per field"
    }
    USER_SESSIONS {
        uuid id PK
        uuid user_id FK
        text refresh_token_hash UK
        text user_agent
        timestamptz expires_at
        timestamptz revoked_at
    }
    PASSWORD_RESET_TOKENS {
        uuid id PK
        uuid user_id FK
        text token_hash UK
        timestamptz expires_at
        timestamptz used_at
    }
    CONSENTS {
        uuid id PK
        uuid user_id FK
        text kind "terms, privacy, calendar, memory"
        text version
        timestamptz granted_at
        timestamptz revoked_at
    }
    FRIENDS {
        uuid user_id PK, FK "who added"
        uuid friend_id PK, FK
        text source "contacts or handle, no request flow"
        timestamptz created_at
    }
    CALENDAR_CONNECTIONS {
        uuid user_id PK, FK
        text provider
        text account_email
        bytea encrypted_refresh_token "Cloud KMS"
        text kms_key_version
        text_array selected_calendar_ids
        text status "active, expired, revoked"
        timestamptz last_synced_at
    }
    GROUPS {
        uuid id PK
        text name
        text status "active, archived"
        jsonb recurring
        text_array aliases
        jsonb norms "budget_tier, home_area, vibe, split"
        text summary "written by memory job"
        timestamptz last_meetup_at
        uuid created_by FK
    }
    GROUP_MEMBERS {
        uuid group_id PK, FK
        uuid user_id PK, FK
        text role "admin or member, one admin"
        text status "invited, active, left"
        timestamptz joined_at
        timestamptz left_at
    }
```

## 1b. Plans, guests and booking

```mermaid
erDiagram
    USERS ||--o{ PLANS : "organizes"
    GROUPS |o--o{ PLANS : "contains"
    PLANS ||--o{ PLAN_PARTICIPANTS : "invites"
    USERS |o--o{ PLAN_PARTICIPANTS : "joins as member"
    GUESTS |o--o{ PLAN_PARTICIPANTS : "joins as guest"
    PLANS ||--o{ PLAN_SUGGESTIONS : "receives"
    PLAN_PARTICIPANTS ||--o{ PLAN_SUGGESTIONS : "suggests"
    PLANS ||--o{ AVAILABILITY_SLOTS : "collects"
    PLAN_PARTICIPANTS ||--o{ AVAILABILITY_SLOTS : "offers"
    PLANS ||--o{ PLAN_OPTIONS : "proposes"
    PLAN_OPTIONS ||--o{ BOOKINGS : "booked as"
    PLAN_OPTIONS ||--o{ PLAN_VOTES : "receives"
    PLAN_PARTICIPANTS ||--o| PLAN_VOTES : "casts one"
    PLANS ||--o{ BOOKINGS : "has"
    PLAN_OPTIONS ||--o{ EVENT_REGISTRATIONS : "registered for"
    PLAN_PARTICIPANTS ||--o{ EVENT_REGISTRATIONS : "registers"
    PLANS ||--o{ PLAN_INVITES : "shared via"
    PLAN_INVITES |o--o{ GUESTS : "brings"
    PLANS ||--o| PLAN_SUMMARIES : "summarized by"

    USERS {
        uuid id PK
    }
    GROUPS {
        uuid id PK
    }
    PLANS {
        uuid id PK "also LangGraph thread_id"
        uuid organizer_id FK "only organizer books"
        uuid group_id FK "null for ad hoc plans"
        text title
        text status "draft, planning, ready_to_book, booked, completed, cancelled"
        int revision "plus 1 on reschedule"
        text intent "dining, event, surprise"
        text category
        text subcategory
        text occasion
        uuid honoree_user_id FK
        timestamptz start_at
        timestamptz end_at
        text timezone "venue timezone"
        text time_flexibility
        text area_preference
        int party_size
        smallint budget_tier
        text_array vibes
        uuid selected_option_id FK
        int version "optimistic lock"
        timestamptz completed_at
        timestamptz cancelled_at
    }
    PLAN_PARTICIPANTS {
        uuid id PK
        uuid plan_id FK
        uuid user_id FK "member or guest"
        uuid guest_id FK "member or guest"
        boolean is_organizer
        text response_status "pending, accepted, declined"
        timestamptz responded_at
        smallint plus_ones
        jsonb plan_prefs "per-plan overrides or guest prefs"
        text plan_prefs_source "self, stated_by_friend"
        uuid invited_by FK
        timestamptz last_reminded_at
        boolean attended
    }
    PLAN_SUGGESTIONS {
        uuid id PK
        uuid plan_id FK
        uuid participant_id FK
        text kind "time, venue, other"
        timestamptz proposed_start_at
        uuid proposed_option_id FK
        text note
        text status "open, accepted, dismissed"
        timestamptz resolved_at
    }
    AVAILABILITY_SLOTS {
        uuid id PK
        uuid plan_id FK
        uuid participant_id FK
        timestamptz start_at
        timestamptz end_at
    }
    PLAN_OPTIONS {
        uuid id PK
        uuid plan_id FK
        text source "google_places, luma"
        text external_id "place_id or event id"
        text name
        text area
        smallint price_tier "1 to 4"
        smallint rank
        numeric match_score
        jsonb match_reasons
        jsonb snapshot
        timestamptz snapshot_at
        text rejected_reason
    }
    PLAN_VOTES {
        uuid plan_id PK, FK
        uuid participant_id PK, FK "same plan"
        uuid option_id FK "same plan"
        timestamptz created_at
        timestamptz updated_at
    }
    BOOKINGS {
        uuid id PK
        uuid plan_id FK
        uuid option_id FK
        uuid booked_by FK "must be organizer"
        text provider "mock, opentable"
        text status "held, confirmed, failed, not_reservable, cancelled"
        timestamptz start_at
        int party_size
        timestamptz hold_expires_at
        text booking_phone_e164
        text confirmation_number
        int deposit_cents
        jsonb cancellation_policy
        text deep_link
        text provider_venue_id
        text provider_hold_id
        text external_ref
        text idempotency_key UK
        text cancelled_reason "by_user, by_venue"
        timestamptz end_at
        timestamptz confirmed_at
        timestamptz cancelled_at
        int cancellation_fee_cents
        char currency
        text provider_slot_id
        text provider_status "confirmed, cancelled"
        timestamptz last_synced_at
        text special_requests
    }
    EVENT_REGISTRATIONS {
        uuid plan_id PK, FK
        uuid participant_id PK, FK
        uuid option_id FK
        text status "not_registered, registered, waitlisted, approval_pending, rejected"
        timestamptz updated_at
    }
    PLAN_INVITES {
        uuid id PK
        uuid plan_id FK
        uuid created_by FK
        text token_hash UK
        timestamptz expires_at "7 days"
        timestamptz revoked_at
    }
    GUESTS {
        uuid id PK
        text display_name
        uuid invite_id FK
        uuid invited_by FK
        uuid converted_user_id FK
    }
    PLAN_SUMMARIES {
        uuid plan_id PK, FK
        text summary
        bigint covers_until_msg_id FK
    }
```

## 1c. Chat, learning and system

```mermaid
erDiagram
    USERS |o--o{ CONVERSATIONS : "owns assistant chat"
    PLANS |o--o| CONVERSATIONS : "has plan thread"
    GROUPS |o--o| CONVERSATIONS : "has group chat"
    CONVERSATIONS ||--o{ MESSAGES : "contains"
    USERS |o--o{ MESSAGES : "sends"
    GUESTS |o--o{ MESSAGES : "sends"
    PLANS |o--o{ MESSAGES : "about"
    USERS ||--o{ USER_SIGNALS : "has learned"
    USERS ||--o{ MEMORY_SUGGESTIONS : "is about"
    PLANS |o--o{ MEMORY_SUGGESTIONS : "came from"
    PLANS ||--o{ VENUE_FEEDBACK : "rated in"
    USERS ||--o{ VENUE_FEEDBACK : "gives"
    USERS ||--o{ NOTIFICATIONS : "receives"
    PLANS |o--o{ NOTIFICATIONS : "about"
    PLANS |o--o{ ACTIVITY_EVENTS : "logs"
    GROUPS |o--o{ ACTIVITY_EVENTS : "logs"

    USERS {
        uuid id PK
    }
    GROUPS {
        uuid id PK
    }
    GUESTS {
        uuid id PK
    }
    PLANS {
        uuid id PK
    }
    CONVERSATIONS {
        uuid id PK
        text kind "assistant, plan, group"
        uuid owner_user_id FK "assistant only"
        uuid plan_id FK "plan only, unique"
        uuid group_id FK "group only, unique"
        bigint last_message_id
    }
    MESSAGES {
        bigint id PK "ordering and SSE event id"
        uuid conversation_id FK
        uuid plan_id FK
        text sender_type "user, guest, agent, system"
        uuid sender_user_id FK
        uuid sender_guest_id FK
        text text
        jsonb card
        text card_type "options, vote, rsvp, suggestion, booking, availability"
        boolean mentions_agent
        bigint reply_to_id FK
        uuid client_msg_id "dedupe"
        timestamptz deleted_at
    }
    USER_SIGNALS {
        uuid user_id PK, FK
        text signal PK "cuisine:thai, rejects:too_far"
        numeric weight "decays"
        int evidence_count
        timestamptz last_seen_at
    }
    MEMORY_SUGGESTIONS {
        uuid id PK
        uuid user_id FK "only they accept"
        uuid plan_id FK
        text field
        text value
        text quote
        text status "pending, accepted, dismissed"
        timestamptz resolved_at
    }
    VENUE_FEEDBACK {
        uuid plan_id PK, FK
        uuid user_id PK, FK
        smallint rating "plus or minus 1"
        text comment
    }
    NOTIFICATIONS {
        uuid id PK
        uuid user_id FK
        uuid plan_id FK
        uuid group_id FK
        text type
        text body
        text batch_key
        timestamptz read_at
    }
    ACTIVITY_EVENTS {
        bigint id PK
        uuid plan_id FK
        uuid group_id FK
        text actor_type "user, guest, agent, system"
        uuid actor_id
        text type
        jsonb payload
    }
```

---

## 2. LangGraph-managed tables (schema `langgraph`)

Created by `PostgresSaver.setup()` and `PostgresStore.setup()`. Linked to app tables **logically** (by ID values), not by foreign keys. Columns can change between library versions — use the LangGraph API, not SQL.

```mermaid
erDiagram
    PLANS ||..o{ LG_CHECKPOINTS : "thread_id = plans.id"
    CONVERSATIONS ||..o{ LG_CHECKPOINTS : "thread_id before a plan exists"
    LG_CHECKPOINTS ||--o{ LG_CHECKPOINT_WRITES : "has"
    LG_CHECKPOINTS ||--o{ LG_CHECKPOINT_BLOBS : "has"
    USERS ||..o{ LG_STORE : "prefix user.id.notes"
    GROUPS ||..o{ LG_STORE : "prefix group.id.facts"
    LG_STORE ||--o{ LG_STORE_VECTORS : "embedded as"

    PLANS {
        uuid id PK
    }
    CONVERSATIONS {
        uuid id PK
    }
    USERS {
        uuid id PK
    }
    GROUPS {
        uuid id PK
    }
    LG_CHECKPOINTS {
        text thread_id PK
        text checkpoint_ns PK
        text checkpoint_id PK
        text parent_checkpoint_id
        jsonb checkpoint "agent working state"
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
        vector embedding "pgvector, Vertex AI"
    }
```

Dotted lines = logical link only. Deleting a plan's checkpoints or a user's memories goes through the LangGraph API.
