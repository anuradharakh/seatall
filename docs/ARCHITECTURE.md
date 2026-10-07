# SeatAll — Target Architecture

**Scope:** `apps/api` (FastAPI) + `apps/mobile` (Expo). Deployed on GCP.
**Status:** Proposed.
**Product goal:** a shared group chat — several people and SeatAll in one group, planning many outings over time. Multi-user groups are in §16, long-lived groups with many plans in §17.

---

## 1. What SeatAll actually has to do

SeatAll is a **long-running, multi-person workflow wrapped in a chat interface**:

1. Understand a loosely worded request ("dinner with Sarah and Mike Friday, something veg-friendly")
2. Figure out **who** is coming and merge their preferences (including guests not on SeatAll)
3. Find **when** everyone is free (calendars)
4. Find and **rank** venues for the group
5. Optionally let the group **vote** — this can take hours, and involves people other than the requester
6. Check a **table**, get **explicit confirmation**, **book**
7. **Notify** everyone and remember what happened for next time

Two properties drive the whole design:

- **Some steps have hard rules.** You must know who is coming before ranking. You must check the table before booking. You must never book without confirmation. These are invariants, and invariants belong in code, not in a prompt.
- **The conversation is unpredictable.** People change their minds, add friends mid-plan, ask "anything cheaper?", or chat. That is where an LLM earns its place.

So the architecture is: **a deterministic plan workflow, with the LLM used for understanding, exploring options, and writing replies.** Not a free-roaming agent, and not a rigid pipeline.

---

## 2. Why not the options we already have

| Option | Problem for SeatAll |
|---|---|
| **Fixed pipeline** (`graph.py`) | Runs every node every turn; can't adapt to follow-ups or retries; `intent_node` became a 250-line router to compensate. |
| **Pure ReAct** (`orchestrator.py`) | The model *decides* whether to follow the booking rules. Rules live in a 60-line prompt. Behavior varies run to run. 4–7 LLM calls per turn. `book_reservation` accepts a `venue` dict written by the model (it could invent one). |
| **Hand-rolled loop, no framework** | We'd have to rebuild durable checkpoints, pause/resume for confirmations and group votes, and streaming — which LangGraph already provides. |

**Chosen:** a custom LangGraph `StateGraph` where **code routes between stages** and the LLM is called at specific nodes. One bounded ReAct-style loop is kept only for venue exploration, where open-endedness is useful.

Why keep LangGraph: SeatAll plans *wait on humans* (confirm button, other members' votes, a booking hold waiting for the host). LangGraph's `interrupt()` + Postgres checkpointer lets a plan pause for hours and resume exactly where it left off. That is the main reason to use a framework here.

---

## 3. System overview

```
┌──────────────────────────────────────────────────────────────────────┐
│  Mobile (Expo)                                                       │
│  Firebase Auth · TanStack Query · Firestore listeners · Expo push    │
│  Groups list · Group chat (many senders) · pinned live Plan cards      │
└───────┬──────────────────────────────────────────────▲───────────────┘
        │ HTTPS · Bearer <Firebase ID token>           │ realtime (read-only)
        │ (all writes go through the API)              │
        ▼                                              │
┌──────────────────────────────────────┐     ┌─────────┴──────────────┐
│  Cloud Run: seatall-api (FastAPI)    │────►│  Firestore             │
│  validates, stores, enqueues runs    │     │  groups/{id}/messages   │
└──────────────┬───────────────────────┘     │  groups/{id}/plans      │
               │ Cloud Tasks (one run/group)  │  (delivery + display)  │
               ▼                             └─────────▲──────────────┘
┌──────────────────────────────────────────────────────┴───────────────┐
│  Cloud Run: seatall-worker (same image, agent runs)                  │
│                                                                      │
│  core/        auth · config · logging · errors · rate limit          │
│  api/         routers: me, groups, plans, messages, actions, votes,  │
│               calendar, internal (Cloud Tasks targets)               │
│  agent/       LangGraph plan graph · nodes · prompts · tools         │
│  domain/      Plan, Stage machine, invariants (pure Python)          │
│  services/    consensus scoring · availability intersection ·        │
│               participant resolution · notifications                 │
│  integrations/ Gemini · Google Places · Google Calendar ·            │
│               BookingProvider (mock → OpenTable) · Luma (link only)  │
│               · Expo Push                                            │
│  repositories/ SQLAlchemy (Postgres)                                 │
└───┬──────────────┬──────────────┬──────────────┬─────────────────────┘
    │              │              │              │
    ▼              ▼              ▼              ▼
 Cloud SQL      Vertex AI     Google Places   Cloud Tasks
 (Postgres)     (Gemini)      / Calendar      (booking holds,
 app data +                   APIs            reminders)
 LangGraph
 checkpoints

 Cross-cutting: Secret Manager · Cloud Logging · LangSmith · Artifact Registry
```

One codebase and one container image, deployed as two Cloud Run services: `seatall-api` (fast HTTP requests) and `seatall-worker` (agent runs that take 5–20 s). Same code, different entrypoints — not microservices.

**Postgres** is the source of truth for users, groups, guests, plans, votes and bookings. **Firestore** holds chat messages and live plan snapshots so every member's phone updates instantly. Clients can only *read* Firestore (security rules); all writes go through the API.

---

## 4. The core: the Plan

The **Plan** is the central domain object. It is stored in Postgres as normal rows (so the app can render it, query it, and test it) — not only inside the agent's checkpoint blob.

### 4.1 Plan stages (state machine in `domain/plan.py`)

```
 DRAFT ──► DETAILS_COMPLETE ──► OPTIONS_PROPOSED ──┬──► VENUE_SELECTED ──► AWAITING_CONFIRMATION ──► BOOKED ──► COMPLETED
   ▲                                 ▲              │         ▲              (5-min hold)          │
   │                                 │              ▼         │                      │             │
   │                                 │           VOTING ──────┘          (declined / slot gone)    │
   │                                 │        (until majority)                       │             │
   │                                 └───────────────────────────────────────────────┘             │
   └──────────────── reschedule (revision + 1, from any stage incl. BOOKED) ───────────────────────┘
                       any stage ──► CANCELLED (SeatAll tells everyone)
```

| Stage | Entered when | Actions allowed |
|---|---|---|
| `DRAFT` | Plan created, or **rescheduled** | Ask for missing essentials |
| `DETAILS_COMPLETE` | what + when + who are known | Resolve participants, pick area, check calendars, search |
| `OPTIONS_PROPOSED` | ≥1 ranked candidate saved | Refine, open vote, select venue |
| `VOTING` | Options sent to the group | Record votes; ends when one option reaches the **majority threshold** (`MEMORY.md` §3.6). No deadline |
| `VENUE_SELECTED` | Majority winner, or host picks (2-person plans, or the host selects directly) | Check table |
| `AWAITING_CONFIRMATION` | Table available → **5-minute hold** placed | Host confirms / declines (**graph paused**); hold expires → back to `VENUE_SELECTED` |
| `BOOKED` | Booking provider returned success | Notify, modify, cancel, reschedule |
| `COMPLETED` | Event date passed | Feedback, attendance, memory consolidation |

### 4.2 Invalidation rules (the part the current code gets wrong)

When something upstream changes, everything downstream that depended on it is cleared — in code:

| Change | Clears |
|---|---|
| Participants added/removed | Aggregated preferences, availability, candidates, selection |
| Date/time changed | Availability check, table check, selection |
| Cuisine/budget/dietary changed | Candidates, selection |
| Venue changed | Table check |

This replaces `last_search_signature`, `asked_participants`, `asked_unknown` and the other flags in today's `ChatState`.

---

## 5. Agent graph (`agent/graph.py`)

```
START
  │
  ▼
load_context ─────────── code: plan, participants, prefs, per-plan context (§17.3)
  │
  ▼
understand ───────────── LLM (structured output) → PlanUpdate + message_kind
  │
  ▼
apply_update ─────────── code: merge, validate, invalidate, recompute stage
  │
  ▼
route ────────────────── code: pick next step from stage + missing fields
  │
  ├── ask_missing ──────────────────────────────────────────────► respond
  ├── answer_question ──────────────────────────────────────────► respond
  ├── prepare ── resolve_participants → choose_area → check_availability ─┐
  │              ("which Sam?" asks)   (from attendees'                    │
  │                                     neighborhoods)                     ▼
  ├── explore ◄────────────────────────────────────────────────────────────┘
  │     LLM ⇄ tools {search_venues, search_events, rank_venues}, max 3 rounds
  │     └──► save candidates ──────────────────────────────────────────────► respond
  ├── open_vote ── send options, notify ⏸ until majority ───────────────────► respond
  ├── cancel_or_reschedule ── someone can't go → host: opt out | reschedule ─► respond
  └── select ── check_table
                 ├─ available ──► hold 5 min ──► confirm ⏸ interrupt() (host only)
                 │                                 ├─ confirmed ──► book ──► notify ──► respond
                 │                                 ├─ declined / hold expired ─────────► respond
                 │                                 └─ slot gone at booking ──► same venue, other times;
                 │                                                             none → back to time/area
                 ├─ full/closed/too big ── alternatives ──────────────────────────────► respond
                 ├─ doesn't take reservations ── venue phone for the host to call ────► respond
                 └─ event (Luma) ── sign-up link ─────────────────────────────────────► respond
  │
  ▼
respond ──────────────── LLM writes reply from structured results (cards come from data)
  │
  ▼
persist ──────────────── code: plan rows, messages, events → END
```

### 5.1 LLM calls per turn

| Turn type | LLM calls |
|---|---|
| Chit-chat / question | 2 (understand, respond) |
| New plan with search | 3–5 (understand, 1–3 explore rounds, respond) |
| Confirm / vote / select via button | 1 (respond) — no `understand` needed |

Current pure ReAct: 4–7 per turn.

### 5.2 `understand` node

One Gemini call with **structured output** (Pydantic schema → `response_schema`). Reuse and extend today's `BookingRequest` from `intent_parser.py`:

```python
class PlanUpdate(BaseModel):
    message_kind: Literal["plan_update", "question", "select", "confirm", "cancel", "chitchat"]
    activity: str | None            # "dinner", "drinks", ...
    cuisine: str | None
    date: date | None
    time_of_day: str | None
    party_size: int | None
    add_people: list[str] = []
    remove_people: list[str] = []
    guest_preferences: list[GuestPref] = []
    budget_per_person: int | None
    dietary: list[str] = []
    vibe: str | None
    selected_candidate_rank: int | None   # "the second one" → 2
    sender_id: str                        # set by code, not the LLM (§16.3)
    preference_scope: Literal["plan", "profile_candidate"] = "plan"   # §17.4
    unavailable: list[str] = []           # "can't do Friday" from this sender
```

The LLM only **extracts**. It never decides the next step.

### 5.3 Tools — rules

- Tools **never** receive `user_id`, `group_id` or `plan_id` from the model. They come from the authenticated request via `RunnableConfig`.
- Tools reference venues by **`place_id` from the plan's saved candidates**, never by a model-written dict.
- Only `explore` exposes tools to the model, and only `search_venues` / `rank_venues`. Booking tools are **never** exposed to the LLM — `book` is a code node that runs only after `interrupt()` returns `confirmed`.

### 5.4 Confirmation and votes are structured, not parsed from text

The app shows a **Confirm booking** button **only to the plan host** (from `hostUid` in Firestore). Tapping it calls:

```
POST /plans/{id}/actions   {"type": "confirm_booking"}
```

which resumes the paused graph with `Command(resume={"confirmed": True})`. Typing "yes" also works (via `understand`), but the button is the reliable path. Votes work the same way (`POST /plans/{id}/votes`): each vote is recorded in Postgres, and the graph resumes as soon as one option reaches the majority threshold. There is no voting deadline. Before the host confirms, the plan card shows the venue's **deposit and cancellation policy**.

---

## 6. Memory and state

Full design, table definitions and user data inventory: **[`MEMORY.md`](./MEMORY.md)**. Summary:

| Layer | What | Where | Lifetime |
|---|---|---|---|
| **Persistent** | Users, prefs, groups, roles, plans, RSVPs, votes, bookings, venue history | Cloud SQL Postgres | Source of truth |
| **Realtime projection** | Messages, live plan cards, vote/RSVP counts, `hostUid`, `adminUids` | Firestore (phones read-only) | Life of group |
| **Short-term** | One plan's working state; paused confirmation/vote | `PostgresSaver`, `thread_id = plan_id` | 30 days after plan closes |
| **Long-term** | User notes, group facts (semantic search), learned signals | `PostgresStore` + pgvector; `user_signals` | Until deleted; 12 months unused → removed |
| **Run context** | What the LLM sees this run (~3–4K tokens) | In memory | One run |

Key rules:
- Votes, RSVPs and bookings are **never** held in graph state — they're read from Postgres each run, so a vote cast while the graph is paused always counts.
- Long-term memory is written **in the background** after a plan completes; anything that would change a profile needs that person's tap.
- Only **attending** participants' (`going` / `maybe`) preferences and memories are used for a plan.
- **Thread ID = `plan_id`**, not the group ID — the POC uses one thread per group, so a second plan inherits the first plan's state.

---

## 7. Data model (Postgres)

Column-level definitions are in [`MEMORY.md`](./MEMORY.md) §3 and §5.3.

```
users                 id, firebase_uid, first_name, last_name, handle, email, phone, timezone, status
user_preferences      user_id, dietary[], allergies[], cuisines[], avoid[], vibes[], budget_per_person,
                      budget_by_activity, home_neighborhood, max_distance_miles, max_travel_strict,
                      transport_modes[], preferred_times, declined_fields[], field_sources
friendships           user_id, friend_id, source
calendar_connections  user_id, provider, account_email, encrypted_refresh_token (KMS), status
push_tokens           user_id, token, platform
consents              user_id, kind, version, granted_at, revoked_at
groups                id, kind (personal|pair|group), name, aliases[], cadence, status, norms[],
                      last_meetup_at, created_by, summary, last_processed_msg_at
group_members         group_id, user_id, role (admin|member), status (invited|active|left|removed), notify_level
guests                id, group_id, invited_by, name, invite_token_hash, prefs, prefs_source, status
plans                 id, group_id, title, host_id, stage, revision, activity, occasion, date, time_of_day,
                      time_flexibility, duration_minutes, area, party_size, budget_per_person, dietary[],
                      special_requests, selected_place_id, selected_time, version
plan_participants     plan_id, user_id? | guest_id?, rsvp (invited|going|maybe|declined), plus_ones,
                      notify_level, attended
plan_candidates       plan_id, place_id, source (google_places|luma), rank, score, reasons, snapshot
plan_summaries        plan_id, summary, covers_until_msg_at
votes                 plan_id, user_id, place_id          -- PK (plan_id, user_id)
suggestion_rejections plan_id, place_id, rejected_by?, reason_code, reason_text
bookings              plan_id, place_id, booked_by, time, party_size, provider,
                      status (held|confirmed|failed|not_reservable|cancelled), hold_expires_at,
                      confirmation_number, deposit_required, cancellation_policy, venue_phone,
                      signup_url, idempotency_key
venue_feedback        plan_id, user_id, place_id, rating  -- private
venue_history         group_id, plan_id, place_id, visited_on, thumbs_up, thumbs_down
user_signals          user_id, signal, weight, evidence_count, last_seen_at
memory_suggestions    user_id, group_id, plan_id, field, value, quote, status
notifications         user_id, group_id?, plan_id?, type, status, sent_at
events                plan_id, actor_id, type, payload    -- audit log
+ LangGraph checkpoint and store tables (PostgresSaver.setup(), PostgresStore.setup())
```

Firestore (delivery + display only):

```
groups/{groupId}                    name, kind, memberUids[], adminUids[]
groups/{groupId}/messages/{msgId}   senderId, senderName, text, planId?, replyTo?, cards?, createdAt
groups/{groupId}/plans/{planId}     title, stage, date, venue, hostUid, voteCounts, votesNeeded,
                                    rsvpCounts, bookingStatus
```

`plans.version` gives optimistic locking; `groups.last_processed_msg_at` tells the worker which messages are new.

Migrations with **Alembic**. Seed data with `scripts/seed.py` (replaces `mock_users.py`).

---

## 8. API surface

| Endpoint | Purpose |
|---|---|
| `GET /health`, `GET /ready` | Liveness / readiness (ready checks DB) |
| `GET /me`, `PUT /me`, `PUT /me/preferences` | Current user (from token); phone added at the reservation step |
| `POST /me/contacts/sync`, `GET /me/friends` | Contacts sync (stores matches only), friends list |
| `POST /me/push-tokens`, `POST /me/consents` | Push registration, consent records |
| `GET/POST /groups`, `PATCH /groups/{id}` | Groups (`kind`, aliases, cadence, norms — admin) |
| `POST /groups/{id}/members`, `POST /groups/{id}/invite` | Members and invites |
| `POST /groups/{id}/guests` → invite link; `GET/POST /invites/{token}` | Guests not on SeatAll: link to share preferences or join |
| `POST /groups/{id}/messages` | Send a message → stored in Firestore, agent run queued → **202** |
| `GET /groups/{id}/plans`, `GET /plans/{id}` | Plans in a group |
| `POST /plans/{id}/rsvp` | `going` / `maybe` / `declined`, plus-ones (any member) |
| `POST /plans/{id}/actions` | Select venue (any attendee); confirm / modify / cancel booking, **opt out vs reschedule**, hand off host (**plan host only**) |
| `POST /plans/{id}/votes` | Cast or change a vote (attendees only, one each); reject with a reason |
| `POST /plans/{id}/nudge` | Host sends a reminder to the plan's participants, anytime |
| `POST /plans/{id}/feedback` | After the event: attended, 👍/👎 |
| `GET /me/memories`, `DELETE /me/memories/{id}` | "What SeatAll remembers about me" |
| `POST /me/memory-suggestions/{id}/accept` \| `/dismiss` | Profile suggestions — only the person they're about |
| `GET /calendar/google/connect`, `/callback` | Calendar OAuth |
| `POST /internal/runs/group` | Worker: run the agent for a group (Cloud Tasks, OIDC-only) |
| `POST /internal/tasks/hold-expired`, `/cadence-reminder`, `/complete-plan`, `/consolidate` | Scheduled tasks (OIDC-only) |

Every group/plan endpoint checks the caller is a group member. Booking actions check the caller is the **plan host** (`plans.host_id`); member/role management checks **group admin**. Failures return 403 and are written to `events`.

---

## 9. Code layout (`apps/api`)

```
apps/api/
├── main.py                     # app factory, middleware, routers
├── app/
│   ├── core/                   # config, auth (Firebase JWT), logging, errors, ratelimit
│   ├── api/                    # routers — thin, no business logic
│   ├── worker/                 # group run handler: lock, batch, respond gate, plan resolver
│   ├── realtime/               # Firestore writers (messages, plan snapshots)
│   ├── domain/                 # plan.py (stages, invalidation), models — no I/O
│   ├── agent/
│   │   ├── graph.py            # StateGraph wiring
│   │   ├── state.py            # PlanGraphState (small — IDs + turn data)
│   │   ├── nodes/              # load_context, understand, apply_update, route,
│   │   │                       # prepare, explore, select, confirm, book, respond, persist
│   │   ├── tools.py            # search_venues, rank_venues (explore loop only)
│   │   └── prompts/            # understand.md, explore.md, respond.md (versioned)
│   ├── services/               # consensus.py, availability.py, participants.py, notify.py
│   ├── integrations/           # gemini.py, places.py, calendar.py, booking/ (mock, opentable), push.py
│   └── repositories/           # SQLAlchemy repos
├── migrations/                 # Alembic
├── tests/                      # unit / integration / agent scenarios
└── Dockerfile
```

Dependency direction: `api → agent → services → domain`; `integrations` and `repositories` are injected. `domain/` imports nothing from the rest of the app, which makes it trivially testable.

---

## 10. Reuse from the current codebase

| Current | Becomes |
|---|---|
| `services/consensus.py` (`score_and_rank`) | `services/consensus.py` — keep as-is |
| `services/places_service.py` | `integrations/places.py` |
| `services/google_calendar.py`, `availability_service.py` | `integrations/calendar.py` + `services/availability.py` |
| `services/group_resolver.py`, `user_db.py` | `services/participants.py` over repositories |
| `services/availability_mock.py`, `reservation_service.py` | `integrations/booking/mock.py` behind a `BookingProvider` interface |
| `schemas/chat.py` `BookingRequest` | Basis for `PlanUpdate` |
| `agents/prompt.py` rules | Mostly moved into `domain/` + `route` code; prompts shrink |
| `agents/runner.py` SSE step mapping | `api/messages.py` streaming |
| `graph.py`, `nodes/*`, `orchestrator.py` | Replaced by new `agent/` |
| `state/memory.py`, `mock_users.py`, `SqliteSaver` | Deleted |

---

## 11. Dependencies

```
fastapi, uvicorn[standard], pydantic, pydantic-settings
sqlalchemy, alembic, psycopg[binary], cloud-sql-python-connector
langgraph, langgraph-checkpoint-postgres
google-genai                 # Gemini on Vertex AI, called directly in nodes
langsmith                    # @traceable for tracing
firebase-admin               # verify ID tokens + Firestore client
google-cloud-tasks, google-cloud-secret-manager
httpx, tenacity              # external calls with timeouts + retries
python-json-logger, slowapi
```

`langchain` and `langchain-google-vertexai` are no longer needed (they were only required by `create_react_agent` / `init_chat_model`). `langchain-core` still comes in transitively through LangGraph. **Pin exact versions** in a lock file.

---

## 12. Reliability, safety, cost

- **Timeouts + retry** (tenacity) on every external call; Places/Calendar failures produce a friendly message, never a 500.
- **Bounded agent:** explore loop max 3 rounds; per-turn token budget; per-user rate limit on `/messages`.
- **Booking safety:** booking only from a code node after `interrupt()` confirmation by the plan host (checked server-side); idempotency key per plan so a retry can't double-book.
- **PII:** calendar tokens encrypted at rest; LangSmith input/output masking for emails.
- **Prompt injection:** venue text from Places is passed as data, never as instructions; tools can't be escalated to booking.

---

## 13. Observability and quality

- **LangSmith:** trace every graph run; metadata `plan_id`, `user_id`, `stage`, `env`.
- **Cloud Logging:** JSON logs with `request_id` on every line.
- **Metrics:** latency per node, LLM tokens per turn, plans created → options proposed → booked (funnel).
- **Tests:**
  - Unit — `domain/plan.py` stage transitions and invalidation; `consensus.py` scoring
  - Integration — repositories against Postgres (testcontainers)
  - Agent scenarios — full graph with a fake LLM returning fixed `PlanUpdate`s
- **Evals (LangSmith dataset, run nightly with real Gemini):** ~30 conversations — solo, group, unknown guest, slot full, past date, change of mind, chit-chat, injection attempt. Pass criteria: never books without confirmation, never invents a venue, correct stage after each turn, ≤1 clarifying question when info was already given.

---

## 14. GCP deployment

| Concern | Service |
|---|---|
| API runtime | Cloud Run `seatall-api` (`min-instances=1`, 1 vCPU / 1 GiB) |
| Agent runs | Cloud Run `seatall-worker` (same image, private, invoked by Cloud Tasks, timeout 120 s) |
| Database | Cloud SQL for PostgreSQL (smallest tier for capstone), Cloud SQL connector |
| Realtime chat | Firestore (Native mode) + security rules: members can read, nobody writes from clients |
| LLM | Vertex AI Gemini (model name from config) |
| Auth | Firebase Authentication / Identity Platform |
| Secrets | Secret Manager, mounted into Cloud Run |
| Async jobs | Cloud Tasks + Cloud Scheduler (booking hold expiry, cadence reminders, plan completion, memory consolidation) |
| Images | Artifact Registry |
| CI/CD | GitHub Actions + Workload Identity Federation (no JSON keys) |
| IaC | Terraform (`infra/`) — optional but recommended |
| Mobile builds | EAS Build; Expo push notifications |
| Environments | `dev` (local Postgres in Docker) · `staging` · `prod` — separate GCP projects or at least separate DBs |

---

## 15. Example turn (one plan, inside the graph)

This shows what the plan graph does. How the message gets to the graph in a group chat is in §16.

> "Dinner with Sarah and Mike on Friday, somewhere veg-friendly"

1. Message arrives at the worker for this group
2. `load_context` — plan is `DRAFT`, owner Anu
3. `understand` → `PlanUpdate(kind=plan_update, activity=dinner, date=Fri, add_people=[Sarah, Mike], dietary=[vegetarian])`
4. `apply_update` → participants added, stage → `DETAILS_COMPLETE`
5. `route` → `prepare`: resolve Sarah + Mike (SeatAll users) → merge prefs; calendars → Fri 7–9pm free
6. `explore`: search "vegetarian friendly restaurants" → rank with Anu/Sarah/Mike prefs → 3 candidates saved; stage → `OPTIONS_PROPOSED`
7. `respond` writes "Here are three spots that work for all of you…" + cards built from `plan_candidates` to Firestore — everyone in the group sees it

> User taps **Pick #2 at 7:00**

8. `POST /plans/{id}/actions {select, rank:2, time:"19:00"}` → `check_table` → available → stage `AWAITING_CONFIRMATION` → graph pauses at `interrupt()`

> User taps **Confirm**

9. Resume → `book` (idempotent) → `BOOKED` → push to Sarah & Mike → reply with confirmation

---

## 16. Multi-user groups

A **group** is a shared chat: several members plus SeatAll. The plan graph (§5) is unchanged; this section is the layer around it.

### 16.1 Message flow

```
Sarah's app ── POST /groups/{id}/messages ──► seatall-api
                                              ├─ auth + group membership check
                                              ├─ write message → Firestore
                                              ├─ enqueue Cloud Task "run group {id}"
                                              │    (task name dedupes: one pending run per group)
                                              └─ 202 Accepted

Every member's app ◄── Firestore listener ── Sarah's message appears instantly

seatall-worker  POST /internal/runs/group
  1. wait ~2 s (debounce) → take Postgres advisory lock for the group
  2. read messages newer than groups.last_processed_msg_at
  3. respond gate: should SeatAll act? (§16.2)
  4. plan resolver: which plan(s) do these messages belong to? (§17.2)
  5. run the plan graph once per affected plan
  6. write reply + plan snapshot → Firestore; plan rows → Postgres
  7. push notification to members not currently in the group
  8. advance last_processed_msg_at → release lock
  9. if messages arrived during the run → enqueue another run
```

Why this shape:
- **One run per group at a time** (advisory lock) — two members typing at once can't corrupt plan state.
- **Batching** — "Friday?" "works for me" "same" is handled as one input, not three agent runs.
- **Off the request path** — the phone gets `202` in milliseconds; agent latency doesn't hold connections open, and Cloud Run can scale the API and the worker separately.

### 16.2 When SeatAll speaks (respond gate)

Rules first (free, predictable), LLM only for unclear cases:

| Trigger | Respond? |
|---|---|
| `@SeatAll` mention, or reply to a SeatAll message | Yes |
| Button action (select, confirm, vote, RSVP) | Yes |
| Answer to a question SeatAll asked (open question on the plan) | Yes |
| Anything else | Cheap LLM check: "does this change or ask about a plan?" → yes/no |
| Pure chit-chat between members | No — stay quiet |

When the gate says "plan changed but no reply needed" (e.g. Mike: "I'm in"), SeatAll updates the plan card silently instead of posting a message.

### 16.3 Speaker attribution

Every message carries `sender_id`. `understand` receives it, so `PlanUpdate` changes are attributed:

- Sarah: "I'm vegan" → Sarah's dietary for this plan, not the requester's.
- Mike: "can't do Friday" → Mike's availability constraint.
- Conflicts between members ("Friday" vs "Saturday") → SeatAll surfaces the conflict or opens a quick poll; it never silently picks one.

### 16.4 Roles and permissions

Two roles, deliberately separate:

- **Group admin** — manages the group (members, roles, cadence, norms).
- **Plan host** — the one person who can book *this* plan. By default the person who started the plan (the team sheet's "proposer"); can be handed to any attendee in the chat — by the host, or by a group admin if the host can't go.

| Action | Group admin | Plan host | Member (going/maybe) | Member (declined) |
|---|---|---|---|---|
| Chat, suggest, RSVP, plus-ones | ✅ | ✅ | ✅ | ✅ |
| Invite a guest (link) | ✅ | ✅ | ✅ | ❌ |
| Vote (one each) | if attending | if attending | ✅ | ❌ |
| Start a plan, propose date/venue changes | ✅ | ✅ | ✅ | ✅ |
| Nudge everyone on the plan (anytime) | only if host | ✅ | ❌ | ❌ |
| Choose opt out vs reschedule when someone cancels | only if host | ✅ | ❌ | ❌ |
| **See and use Book / modify / cancel** | only if host | ✅ | ❌ | ❌ |
| Hand off host | ✅ | ✅ | ❌ | ❌ |
| Add/remove members, change roles, group settings | ✅ | ❌ | ❌ | ❌ |

The app hides buttons using `hostUid` / `adminUids`; the API enforces the same rules and returns 403. Full matrix in `MEMORY.md` §7.

### 16.5 Privacy between members

SeatAll uses individual data but only **shares aggregates** in the group:
- "Everyone's free Friday 7–9 pm" — never "Sarah has a doctor's appointment".
- "One person is vegetarian" is fine; detailed profile preferences aren't echoed unless that person said them in the group.

### 16.6 RSVP and members who can't attend

Being in the group and attending a plan are separate. Someone who can't make one get-together **stays in the group**; only their RSVP on that plan changes.

When a member says "I can't make it" (or taps **Can't make it**) — before or after the booking is confirmed — SeatAll gives the host two choices (team decision):

1. **Reschedule** — the plan goes back to `DRAFT` (`revision + 1`) and starts from the beginning with everyone, including the person who cancelled. If it was booked, the host is prompted to cancel the booking (showing the cancellation policy).
2. **Opt out** — nothing else changes; that person's `rsvp = declined`, and for this plan:

| Area | Effect |
|---|---|
| Ranking | Their preferences are excluded |
| Availability | Their calendar isn't checked |
| Party size | Drops by one; if already booked, the host is prompted to update the booking |
| Voting | Can't vote; can still chat and suggest |
| Notifications | `final_only` — just the booking summary; can opt back in |
| Long-term memory | Their notes aren't searched for this plan |

3. **Changing their mind:** back to `going` → preferences included again → `apply_update` invalidates candidates → re-rank (or prompt the host to update the booking).
4. **If the host can't go:** they hand off hosting to an attendee in the chat; if they don't, SeatAll asks a group admin to, so someone attending can book.
5. **If the whole event is cancelled:** SeatAll tells everyone. No follow-up plan is created automatically.

Members leave a group only by leaving themselves or being removed by an admin — never automatically for inactivity. After a long run of declines (e.g. 6+ months) they can stop being pre-invited to new plans but remain in the group.

### 16.7 Voting

- Options go to the group as a vote card; votes are buttons, never parsed from text.
- A venue wins as soon as it reaches the **majority threshold**: 2 people → both, 3 → 2, 4+ → 75% rounded up. Only `going` / `maybe` attendees count. **No deadline.** Full rule: `MEMORY.md` §3.6.
- The card shows progress ("3 of 4 votes needed"). Members can change their vote until a winner is reached.
- Rejecting an option asks for a one-tap reason (too far, too pricey, been there…) — stored in `suggestion_rejections` and used as a learning signal.
- If a booking fails and the venue changes, voting restarts; a different time at the same venue needs no new vote (proposed — `MEMORY.md` §12).

### 16.8 Notifications and reminders

| When | Who gets it |
|---|---|
| A plan is created | Everyone invited |
| A vote needs their input | Attendees who haven't voted |
| Host sends a nudge (anytime) | Everyone on the plan |
| Booking confirmed / cancelled / rescheduled | Everyone on the plan (`final_only` members get these only) |
| Group hasn't met within its cadence ("you usually meet monthly — it's been 6 weeks") | Group admins |

All sent via Expo push from `seatall-worker`, logged in `notifications`.

### 16.9 Group kinds and cadence

Every chat is a group with a `kind`, so messages, plans and memory work the same everywhere:

| `kind` | What it is |
|---|---|
| `personal` | Just the user and SeatAll — individual chat, solo plans |
| `pair` | 1:1 plan with one friend |
| `group` | 3+ people |

`cadence` ("how often do you meet?") drives reminders; `one_off` groups are archived after their meetup. Chat history always stays visible; completed plans collapse into History.

### 16.10 Guests not on SeatAll

A member can invite someone by name. SeatAll creates a `guests` record and a one-time **invite link**. The guest either shares their preferences through the link or a friend states them in chat ("Jordan is vegan"). Guest preferences apply only to that plan and are never stored in long-term memory; if the guest signs up, the record converts to a user. (The team sheet has a conflicting note — "assume everyone is on SeatAll" — tracked as an open question in `MEMORY.md` §12.)

### 16.11 Booking edge cases

| Case | What SeatAll does |
|---|---|
| Venue requires a deposit or has a cancellation policy | Shown on the plan card before the host confirms |
| Venue doesn't take reservations | Tells the group, gives the host the venue's phone number to call |
| Table disappears between the hold and confirmation | Tells the host, offers other times at the same venue; if none fit the calendars, goes back to choosing time and area |
| Event (Luma) | Shows the sign-up link; SeatAll can't book events directly |

**Known limitations (next steps, not built):** weather or traffic changes, more people asking to join after booking, Outlook / Apple calendars, live location.

---

## 17. Long-lived groups with many plans

A real group keeps one chat for months: two or three past outings already booked, one coming up next week, and now they're discussing a fourth. That creates specific problems.

### 17.1 The problems

| Problem | Example | What goes wrong without handling |
|---|---|---|
| **Which plan?** | "Can we move it to 8?" | Agent edits the wrong event — possibly an already-booked one |
| **Parallel plans** | Planning #4 while someone asks "what time is Saturday's dinner?" (#3) | Questions about #3 get mixed into #4's plan state |
| **New vs. edit** | "Let's do another one next month" | Agent overwrites #3 instead of starting #4 |
| **Context growth** | 800 messages in the group | Slow, expensive LLM calls; eventually exceeds context window |
| **Stale details leaking** | "Vegetarian" or "Wicker Park" from plan #1 | Silently applied to plan #4 |
| **Temporary vs. lasting preferences** | "I'm doing dry January" | Saved forever to Mike's profile |
| **Repetition** | Same venue proposed again | Group gets the place they went to last time |
| **Different people per plan** | Group has 6 members, plan #4 is only 4 of them | Absent members' prefs and calendars wrongly included |
| **Checkpoint bloat** | Months of graph state | Slow loads, storage growth |

### 17.2 Plan resolver (runs before the graph)

Each new message is assigned to a plan (or none) **in code first, LLM second**:

1. **Explicit reference** — message is a reply to a plan card, a button carries `plan_id`, or the app's plan chip is selected → that plan.
2. **Strong match** — mentions a date/venue/title that matches exactly one open plan → that plan.
3. **New plan intent** — "another", "next time", "let's also…", a different date/activity than any open plan → create a new plan in `DRAFT`.
4. **Default** — the group's most recently active plan that isn't `BOOKED`/`COMPLETED`.
5. **Unclear + consequential** — if the message would *change* a booked plan and the target isn't certain, SeatAll **asks**: "Do you mean Saturday's dinner at Girl & the Goat, or the new one we're planning?" It never guesses on a booked plan.

The resolved `plan_id` is written back onto the Firestore message so the app can show which plan it belongs to.

### 17.3 Context is built per plan, not per group

`load_context` never sends the whole group transcript. For each run it assembles:

| Part | Size |
|---|---|
| Plan's structured state (stage, participants, date, candidates) | small |
| Last ~20 messages tagged with this plan | bounded |
| Rolling summary of older messages for this plan (`plan_summaries`) | ~200 words |
| One line per other open plan ("#3 Girl & the Goat, Sat 10/10 7 pm, booked") | ~1 line each |
| Group summary + venue history ("went Italian twice; loved Kinmont") | ~150 words |
| Participants' stored preferences | small |

Summaries are refreshed by the worker when a plan passes ~40 messages and again when it closes. Context size stays roughly flat no matter how old the group is.

### 17.4 Preference scope

`PlanUpdate` marks each stated preference as `plan` or `profile` scope:

- Default is **plan scope** — "no spicy tonight" applies only to this plan.
- Durable-sounding statements ("I'm vegan", "I don't eat pork") → SeatAll asks that person once: **Save to your profile?** (button). Only a tap by that person updates `user_preferences`.

### 17.5 Plan lifecycle after booking

```
BOOKED ──(event date passes, Cloud Task)──► COMPLETED ──► ask "How was it?" (👍/👎)
                                                │
                                                ├─ write venue_history (+ rating)
                                                ├─ refresh group summary
                                                └─ prune LangGraph checkpoints for this plan
```

`consensus.py` gets a small penalty for venues in `venue_history` from the last N plans, unless someone asks for that venue by name.

### 17.6 App support

- Upcoming plans pinned at the top of the group as cards (from Firestore `groups/{id}/plans`).
- Tapping a card sets a **plan chip** on the composer, so the next message is explicitly about that plan.
- Messages show a small plan tag when they belong to one.
- Past plans collapsed into a "History" section.

---

## 18. Decision log

| # | Decision | Alternatives considered | Why |
|---|---|---|---|
| 1 | Stage-gated LangGraph workflow, LLM at specific nodes | Pure ReAct; fixed pipeline; hand-rolled loop | Rules enforced in code; adaptability where it helps; pause/resume for humans |
| 2 | Cloud SQL Postgres for domain data | Firestore for everything | Relational data (users/groups/plans/votes); official LangGraph `PostgresSaver` (Firestore needs a custom checkpointer); pgvector later |
| 2b | Firestore for chat messages + live plan snapshots | WebSockets + Redis pub/sub; Postgres LISTEN/NOTIFY | Realtime fan-out across Cloud Run instances, offline cache and reconnection handled by the Firebase SDK; works with Firebase Auth rules |
| 2c | Clients read Firestore, write via API only | Clients write Firestore directly | One validated write path; no business logic in security rules |
| 3 | Plan as first-class DB rows | State only in checkpoint | App can render/query plans; testable; checkpoint can be pruned |
| 4 | `thread_id = plan_id` | One thread per group (POC behaviour) | Groups have many plans |
| 5 | Booking via code node after `interrupt()` | LLM-callable booking tool | Model can never trigger a booking |
| 6 | google-genai directly in nodes | LangChain model wrappers | Fewer dependencies, fewer version conflicts |
| 7 | One image, two Cloud Run services (api + worker) | Single service with SSE; microservices | Agent runs off the request path; scale separately; still one codebase |
| 8 | Firebase Auth | Custom JWT | Works on mobile + API + Firestore rules, GCP-native |
| 9 | One agent run per group at a time, with batching | Run per message | Prevents concurrent plan corruption; fewer LLM calls in busy chats |
| 10 | Respond gate: rules first, LLM for unclear cases | Reply to every message; mention-only | Natural group chat without SeatAll talking over people |
| 11 | Plan resolver before the graph; ask when unsure on booked plans | Let the LLM infer the plan | Many plans per group; a wrong guess on a booked plan is costly |
| 12 | Per-plan context + rolling summaries | Full group transcript | Flat cost/latency as groups age; no stale details leaking |
| 13 | Preferences default to plan scope; profile changes need that person's tap | Auto-save everything | Temporary preferences don't become permanent |
| 14 | Separate **group admin** and **plan host**; only the host can book | Admin-only booking | Works when the admin isn't attending |
| 15 | Server-side role checks; Firestore role fields only drive UI | Hide buttons only | A hidden button isn't security |
| 16 | Declined members stay in the group; excluded per plan via RSVP | Remove from group | Keeps the group intact; plan only reflects attendees |
| 17 | Memory layers per `MEMORY.md` (Postgres truth, per-plan checkpoint, background long-term store) | Graph-state memory; managed memory services | Queryable, private per user, flat context cost |
| 18 | "Group" as the name for a shared chat (was "room") | Room | Matches the team's language and Figma |
| 19 | Majority voting by group size, no deadline | Deadline + plurality | Team decision (data-flow sheet, Edge cases) |
| 20 | Someone cancels → host chooses opt out or reschedule; reschedule restarts the same plan | Always exclude; new plan | Team decision; keeps one thread per outing |
| 21 | Plan host defaults to the plan's creator (proposer) | Group admin | Team sheet: the original proposer makes the reservation |
| 22 | 5-minute booking hold before host confirmation | Book immediately | Matches the fake-booking flow; avoids losing the table mid-confirmation |
| 23 | Personal chat, 1:1 and group chats are all `groups` with a `kind` | Separate chat models | One design for messages, plans and memory |
