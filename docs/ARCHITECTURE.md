# SeatAll — Architecture

**Status:** Current as of 2026-10-11. It describes what is built and runs locally today, and marks what is still planned.
**Companion docs:** [`DATA_MODEL.md`](./DATA_MODEL.md) · [`ERD.md`](./ERD.md) · [`MEMORY.md`](./MEMORY.md) · [`AGENT_DESIGN.md`](./AGENT_DESIGN.md) · [`BOOKING_SERVICE_DATA_MODEL.md`](./BOOKING_SERVICE_DATA_MODEL.md) · [`ROLLOUT_PLAN.md`](./ROLLOUT_PLAN.md) · [`QA_TEST_PLAN.md`](./QA_TEST_PLAN.md).

The diagrams are [Mermaid](https://mermaid.js.org/); GitHub and most editors render them.

---

## 1. What SeatAll does

SeatAll is an AI planner inside a web app that helps friends plan and book an outing together.

1. Friends chat in a group. Someone mentions **@SeatAll** ("plan dinner for the three of us Saturday at 7, Italian").
2. SeatAll works out who is coming, merges their preferences, checks when everyone is free, and finds real restaurants (Google Places), ranked by how well they fit the whole group.
3. People answer **I'm in**, **Can't make it** or **Suggest a change**, and **vote**. The most-voted option is highlighted (advisory; the organizer decides).
4. The **organizer** clicks **Book**, sees exactly what will be booked and any cancellation fee, and confirms. The booking goes to the booking service (a demo provider today): hold, confirm, confirmation code. The organizer can also cancel.
5. If the restaurant cancels, SeatAll notices, tells the group, and offers another table.
6. SeatAll remembers preferences and group habits across plans, privately per person.

---

## 2. What is built and what is not

| Area | Today (local) | Not yet |
|---|---|---|
| Group chat, live (SSE + Postgres LISTEN/NOTIFY), friends, groups | Built | |
| ReAct agent with guarded tools, per-plan memory | Built | |
| Voting, RSVP, suggest a change, reschedule, hand off, cancel plan | Built; RSVP on the web: an "Are you in?" card pinned in the plan's chat, "Your answer · Change" on the plan screen, "Your answer needed" on Home (`RsvpPanel.tsx`); voting from the newest vote card in chat and the plan screen's Places (`VotePanel.tsx`); Suggest a change and the organizer's Change the time on the web (`SuggestScreens.tsx`, `SuggestionsPanel.tsx`) | Web screens for plan notes (they work through chat and the API) |
| Finding a time (calendar, entered times, preferred times) | Built | |
| Booking and cancelling: the **Book** and **Cancel booking** buttons plus the chat | Built | |
| Booking service on its own Postgres schema; venue cancels → SeatAll replans | Built | |
| Bell: real notifications, polled every 8 s | Built | Live push of alerts |
| Home screen shows the person's real plans | Built | |
| Plans tab, "My Plans": invitations (Accept / Decline), upcoming, drafts, can't make it (`MyPlansScreen.tsx`) | Built | Photos |
| Google Calendar free/busy (tokens encrypted, reconnect banner) | Built (Google "testing" mode) | Contacts import |
| Add a booked plan to your calendar: a pre-filled Google Calendar link and an `.ics` file (`calendar_links.py`) | Built | Writing the event straight into connected calendars (needs a write scope and an event-id table) |
| Login | Email + password for five people, a cookie session, a login screen (S12a, S12c). The API reads the user from the cookie on every route (S12b); the `user_id` URL fallback is off by default and never on in production | Production accounts (S12d) |
| Cloud deployment (Cloud SQL, Cloud Run) | **Not built**: needs explicit approval (S11, S13, BK7) | |
| Checking table availability **before** showing options | **Not built**: tables are checked after a venue is picked | Planned next, with lunch/brunch slots |
| Agent reads the chat it is not mentioned in (answers only when mentioned) | Built | |
| Guests by invite link, Luma events, background jobs, CI/CD | **Not built** (S14, S17, S19, S20) | |

---

## 3. Decisions

| # | Decision |
|---|---|
| 1 | **LangGraph ReAct agent** is the only agent (the fixed node pipeline was removed 2026-10-11) |
| 2 | **Group chat in scope**: 1:1 chat with SeatAll, a group thread per plan, Friends-tab group chats |
| 3 | **Postgres only**: one Cloud SQL instance; no Firebase / Firestore |
| 4 | **One environment (GCP prod)**; built and accepted locally, then promoted |
| 5 | **Web app, serverless where possible**; in-app alerts only |
| 6 | Group **admin** (one per group) + plan **organizer** (only they book) |
| 7 | Login: email + password and Google sign-in, cookie sessions (planned) |
| 8 | **Friends:** one-sided adds, no request/accept flow; the group admin creates groups from their friends |
| 9 | **Three services**: web app, backend (API + agent), booking service. One Cloud SQL instance and database, with separate schemas (`public` + `langgraph` for SeatAll, `booking` for the provider), separate database roles and separate migrations. Services talk only over HTTP. In production the web app's files are served by the API (one deploy, one address) |
| 10 | The agent decides what to say; **code enforces what is allowed** (who books, explicit "yes", fees shown, ids from the server) |

---

## 4. System overview

### 4.1 The three services today (everything on one laptop)

```mermaid
flowchart LR
    subgraph users["People"]
        A["Anu (browser)"]
        M["Minhae (browser)"]
    end

    WEB["Web app<br/>Expo web build<br/>:19006"]

    subgraph backend["SeatAll backend  (FastAPI :8080)"]
        API["REST + SSE endpoints"]
        AGENT["ReAct agent<br/>(LangGraph + tools)"]
    end

    BOOK["Booking service<br/>(FastAPI :8090)<br/>demo provider"]

    subgraph pg["One Postgres 16 + pgvector (Docker)"]
        PUB[("schema public<br/>users, groups, plans,<br/>bookings, messages, memory")]
        LG[("schema langgraph<br/>agent memory")]
        BK[("schema booking<br/>venues, slots, holds,<br/>reservations")]
    end

    GEM["Vertex AI<br/>Gemini + embeddings"]
    PLACES["Google Places"]
    CAL["Google Calendar<br/>(free/busy only)"]

    A --> WEB
    M --> WEB
    WEB -- "HTTP + live stream (SSE)" --> API
    API --> AGENT
    API --> PUB
    AGENT --> PUB
    AGENT --> LG
    AGENT --> GEM
    AGENT --> PLACES
    API --> CAL
    backend -- "HTTP, service key" --> BOOK
    BOOK --> BK
    PUB -. "no cross reads: separate roles" .- BK
```

The booking service stands in for an outside system such as OpenTable. It sits on the same Postgres server to save cost, but the boundary is real: its own database role, its own migrations, and HTTP-only contact. The tests check that neither side can read the other's tables.

### 4.2 Target on Google Cloud (not built; needs approval)

```mermaid
flowchart LR
    U["Browsers"] -->|HTTPS| RUN1
    subgraph gcp["Google Cloud"]
        RUN1["Cloud Run: seatall-api<br/>API + web build<br/>CPU always allocated"]
        RUN2["Cloud Run: seatall-booking<br/>private (IAM only)"]
        SQL[("Cloud SQL Postgres 16<br/>schemas: public, langgraph, booking")]
        SM["Secret Manager"]
        KMS["Cloud KMS<br/>(calendar tokens)"]
        VX["Vertex AI"]
    end
    RUN1 --> SQL
    RUN2 --> SQL
    RUN1 -->|ID token| RUN2
    RUN1 --> VX
    RUN1 --> SM
    RUN1 --> KMS
    RUN1 --> PL["Google Places"]
    RUN1 --> GC["Google Calendar"]
```

Cloud Run needs "CPU always allocated" for the backend, because agent runs finish after the HTTP response and the live-chat listener runs in the background.

### 4.3 Inside the backend

```mermaid
flowchart TB
    subgraph routers["HTTP layer (routers + main.py)"]
        R1["chat: messages, history"]
        R2["plans: vote, RSVP, suggest,<br/>reschedule, book, cancel"]
        R3["social: me, plans, notifications,<br/>friends, groups"]
        R4["memory + calendar"]
        R5["stream: SSE per user"]
    end

    subgraph agentpkg["Agent  (app/agents)"]
        RUN["runner.py<br/>picks the plan, runs the loop"]
        ORCH["orchestrator.py<br/>create_react_agent + Gemini"]
        TOOLS["tools.py<br/>guarded tools"]
        CTX["plan_context.py<br/>plan facts read from the DB<br/>on every step"]
        PROMPT["prompt.py"]
    end

    subgraph svc["Services  (app/services)"]
        BF["booking_flow.py<br/>check, book, cancel"]
        BS["booking_sync.py<br/>reconcile with provider"]
        BP["booking_provider.py<br/>HTTP client"]
        PA["plan_availability.py<br/>people's free times"]
        CONS["consensus.py<br/>venue scoring"]
        PL["places_service.py"]
        RES["resolution.py<br/>who is joining"]
    end

    subgraph store["Persistence  (app/persistence, app/memory, app/chat)"]
        P1["plans, votes, rsvp,<br/>suggestions, edits"]
        P2["messages, notifications"]
        P3["confirmations<br/>(pending_actions)"]
        P4["checkpoint (per-plan memory)"]
        P5["memory: preferences, notes,<br/>signals, consolidation"]
        P6["chat broker<br/>LISTEN/NOTIFY"]
    end

    routers --> agentpkg
    routers --> store
    RUN --> ORCH --> TOOLS
    TOOLS --> svc
    TOOLS --> store
    CTX --> store
    BF --> BP
    BS --> BP
    R5 --> P6
    store --> DB[("Postgres")]
```

---

## 5. The agent

### 5.1 The agent's contract today

| Question | Answer |
|---|---|
| **When does it run?** | In a **group or plan chat**, only when a message contains `@SeatAll`. In a person's **own SeatAll chat**, on every message. It never starts on its own: no reminders, and it does not react to votes. One exception: when the agent has just **asked a person a question** (its latest message ends with `?` and replied to that person), that person's **first plain message within 10 minutes** is treated as the answer, so "402-999-9999" or "yes" needs no mention. Anyone else's plain message is still ignored. |
| **What does it see?** | The speaker's name and id; the plan (read fresh from the database on every step: people and RSVPs, options with votes, booking status, open suggestions); the last 24 messages of its own thread for that plan; the speakers' preferences; saved notes. In a group chat it also reads what people said **since its last reply without mentioning it** (up to 15 messages), as context only: it answers just the message that mentions it. |
| **What can it do?** | Resolve who is joining, check people's free times, search and rank venues, check a table, record preferences, RSVPs, suggestions and the area. For the **organizer only**: book, cancel a booking, cancel the plan, reschedule, hand off, edit plan details. |
| **What it can never do on its own** | Book or cancel without the person's own clear "yes" in a later message; act for someone who is not the organizer; use a venue that is not an option of the plan; say something is booked unless the booking service confirmed it. These are checked in code. |
| **One at a time** | One run per conversation (a Postgres advisory lock); a second message waits. |
| **When something fails** | The person sees "Sorry, I couldn't finish that." Nothing risky happens, because the risky steps are enforced in tool code. |
| **Memory** | One memory thread **per plan** (`thread_id` = plan id; the chat's id until a plan exists). The plan is chosen by the server, never by the model. Long-term: preferences, learned signals and notes ([`MEMORY.md`](./MEMORY.md)). |

### 5.2 One agent run

```mermaid
sequenceDiagram
    autonumber
    participant B as Browser
    participant API as Backend API
    participant DB as Postgres
    participant AG as Agent runner
    participant G as Gemini
    participant T as Tools

    B->>API: POST message "@SeatAll find Italian for 3"
    API->>DB: save message, NOTIFY conversation_events
    API-->>B: 200 (message saved)
    API->>AG: run in the background (takes the conversation lock)
    AG->>DB: choose the plan - read the plan facts and the chat since its last reply (not addressed to it)
    AG->>AG: check whether the venue cancelled (booking_sync)
    loop up to 15 tool calls
        AG->>G: system prompt + plan block + last messages
        G-->>AG: call a tool (or a final reply)
        AG->>T: run the tool (user and plan ids injected by the server)
        T->>DB: read or write plan tables
        T-->>AG: result
    end
    AG->>DB: save the reply (+ options card) and any system lines
    DB-->>API: NOTIFY
    API-->>B: live stream (SSE) pushes the reply to every member
```

### 5.3 The confirmation gate (book, cancel, reschedule, hand off)

```mermaid
sequenceDiagram
    autonumber
    actor O as Organizer
    participant R as Runner (code)
    participant AG as Agent
    participant T as Tool (book_reservation)
    participant DB as Postgres
    participant PR as Booking service

    O->>AG: "book Basil Leaf for 2 at 6:30"
    AG->>T: book(option, date, time, party)
    T->>T: organizer? option belongs to this plan? details complete?
    T->>PR: is the table open?
    PR-->>T: yes (and the cancellation policy)
    T->>DB: store a proposal in pending_actions (exact details)
    T-->>AG: needs_confirmation + summary with the fee
    AG-->>O: "Book Basil Leaf, Sun 6:30 PM, party of 2. $20 fee if cancelled late. OK?"
    Note over O,AG: the proposal only counts in a LATER agent run
    O->>R: "yes"
    R->>DB: a proposal of this person's waiting? is the message a clear yes to its summary?
    R->>T: book() before the model runs (the tool reads the proposal)
    T->>DB: same details, fresh, same person, message is a clear yes?
    T->>PR: hold the slot, confirm the reservation
    PR-->>T: reservation + confirmation code
    T->>DB: save the booking, plan becomes booked, tell the group
    T-->>R: booked
    R->>AG: the message + what was already done
    AG-->>O: "Booked. Code SA-XXXXXX"
```

The yes is carried out in code, before the model runs (`runner._carry_out_yes`, logged as `yes_carried_out`): the model used to have to call the tool again, and when it called another one ("yep do it" started a new plan) nothing was booked. In a group chat a plain yes to your own waiting summary always reaches SeatAll (`agent_runner.yes_to_waiting`), and it goes to that summary before any "Plan it again" line or plan offer waiting in the chat (`chat/dispatch.py`). A changed detail, a new warning, an unclear reply, an old proposal or the same run approving its own proposal starts over with a new summary; a warning that only went away (people answered in between) does not (`confirmations._only_better`, 2026-11-16). A "yes" counts when the message is nothing but a yes ("yes", "ok, go ahead", "let's do it"), or when Jev reads a fuller reply ("perfect, the 7pm one", "yes please, book Alpha") as clear agreement to the exact summary (`app/chat/yes_gate.py`, behind hard rules: a question, "but", "instead", "thanks", "lol", "I guess" never count). "lol ok thanks" or "yes and tell Beste" does not. The **Book** and **Cancel** buttons skip this gate on purpose: the organizer's own click, after seeing the summary, is the confirmation (5.4).

### 5.4 The Book button (web)

```mermaid
sequenceDiagram
    autonumber
    actor O as Organizer
    participant UI as Web app (BookPanel)
    participant API as POST /api/plans/{id}/book
    participant PR as Booking service

    O->>UI: click Book on an option
    UI->>API: confirm = false
    API->>PR: is the table open at the plan's day and time?
    API-->>UI: summary + fee, or what is missing (phone), or open times
    O->>UI: Confirm booking
    UI->>API: confirm = true
    API->>PR: hold + confirm
    API-->>UI: booked, code
    Note over UI: the card shows Booked for everyone - Cancel booking previews the fee, then confirms
```

---

## 6. Availability: two different things

```mermaid
flowchart TB
    subgraph people["People's availability  (in the backend)"]
        direction LR
        P1["Connected Google Calendar<br/>(free/busy)"] --> P2["Times they entered<br/>for this plan"] --> P3["Preferred times<br/>on their profile"] --> P4["Proposed evenings<br/>(2-3 to choose from)"]
    end
    subgraph tables["Table availability  (in the booking service)"]
        direction LR
        T1["Venue registered<br/>(Google place id)"] --> T2["Slots generated:<br/>17:00 18:30 20:00 21:30<br/>14 days, topped up"] --> T3["Holds (5 min)<br/>and reservations<br/>change capacity"]
    end
    people --> ASK1["Agent proposes a time"]
    tables --> ASK2["Agent checks a table"]
```

| Part | Where | How it works today |
|---|---|---|
| **People** | Backend: `plan_availability.py`, `availability_service.py`, `persistence/availability.py` | For each person the best source wins: calendar, then entered times, then preferred times. If a common window exists the agent proposes it; if not, it offers 2–3 times. For the web's time picker, `GET /api/plans/{id}/free-times` counts how many are free at each usual start time (10:00, 12:00, 13:00, 18:00–20:00, two hours each; usual times counted apart). Only group-level results are shown, never anyone's calendar. |
| **Tables** | Booking service: slots, holds, reservations | The backend only asks over HTTP. A table is checked **after** a venue and time are picked, one venue at a time. The demo restaurants only have dinner slots. |
| **Ranking** | Backend: `consensus.py` | Scores places on rating (30%), dietary fit (30%), cuisine (20%) and budget (20%). It does not look at table availability. |

Planned: check the top candidates against the booking service **before** showing them, and add lunch and brunch slots.

---

## 7. Plan lifecycle

```mermaid
stateDiagram-v2
    [*] --> planning: @SeatAll creates the plan
    planning --> planning: RSVP, vote, suggest a change,<br/>reschedule (revision + 1)
    planning --> ready_to_book: organizer accepts a venue suggestion
    ready_to_book --> booked: organizer books
    planning --> booked: organizer books
    booked --> planning: the venue cancels<br/>(options and votes kept)
    booked --> cancelled: organizer cancels<br/>(fee shown first)
    planning --> cancelled: organizer cancels the plan
    booked --> completed: organizer marks it done<br/>(memory consolidation)
    cancelled --> [*]
    completed --> [*]
```

(`draft` exists in the schema and is reserved for the step-by-step wizard, which is not built.) Voting is advisory: one vote per participant, changeable; the leading option carries the organizer's **Book** button, and with no votes yet no option has one. Rescheduling resets everyone's RSVP to pending. `plans.version` protects against two people editing at once (409 on a stale write).

### 7.1 When the venue cancels

```mermaid
sequenceDiagram
    autonumber
    participant PR as Booking service
    participant BS as booking_sync (backend)
    participant DB as Postgres
    participant G as Group chat and bell
    participant AG as Agent

    PR->>PR: the venue cancels (demo button or a real provider)
    Note over BS: SeatAll looks when a plan is opened, when the agent runs (at most every 5 min),<br/>and always before booking or cancelling
    BS->>PR: read the reservation (and its events)
    PR-->>BS: cancelled by the venue, reason
    BS->>DB: booking cancelled (by_venue, fee 0), plan back to planning
    BS->>G: system line with the reason + a bell alert for everyone
    G->>AG: next @SeatAll message
    AG-->>G: "Il Porcellino cancelled. Want another table?"
```

---

## 8. Chat and live updates

| Aspect | Design |
|---|---|
| Conversations | `assistant` (person ↔ SeatAll), `plan` (thread per plan), `group` (Friends-tab group chat): one `conversations` table, one `messages` table |
| Send | `POST /api/conversations/{id}/messages` → membership check → insert (dedupe by `client_msg_id`) → `NOTIFY conversation_events` (ids only) |
| Receive | Each browser tab keeps one SSE stream `/api/me/stream`; every API instance LISTENs and forwards to its connected members |
| Reconnect | Events carry `messages.id`; the browser resends `Last-Event-ID` and the server replays newer rows |
| Cards | The agent's reply can carry an **options card** (vote buttons). If a reply names two or more of the plan's options without one, the server attaches it |
| Alerts (bell) | Written when something happens to a plan; the web app polls `GET /api/me/notifications` every 8 s |
| Unread | `conversation_reads` holds each person's "read up to message N" per chat. An open chat marks itself read (`POST /api/conversations/{id}/read`) only while it is the screen showing and the tab is visible; the Messages icon sums `unread` from `GET /api/me/conversations` every 8 s |
| Access | `assistant` → owner; `plan` → participants; `group` → active members; otherwise 403 |

---

## 9. Roles and permissions

| Action | Group admin | Organizer | Participant | Declined | Guest |
|---|---|---|---|---|---|
| Chat in the thread | ✅ | ✅ | ✅ | ✅ | planned |
| RSVP, suggest a change | ✅ | ✅ | ✅ | ✅ | planned |
| Vote | if participating | ✅ | ✅ | ❌ | planned |
| Book / cancel booking | only if organizer | ✅ | ❌ | ❌ | ❌ |
| Reschedule, hand off, edit, cancel the plan | only if organizer | ✅ | ❌ | ❌ | ❌ |
| Create a group from their friends | ✅ | ❌ | ❌ | ❌ | ❌ |

The UI hides what a person cannot do; the API enforces the same rules.

---

## 10. Data

```mermaid
flowchart LR
    subgraph public["schema public (SeatAll)"]
        U["users, user_preferences, friends"]
        G["groups, group_members"]
        C["conversations, messages, notifications"]
        PL["plans, plan_participants, plan_options,<br/>plan_votes, plan_suggestions"]
        B["bookings<br/>(reference + snapshot)"]
        PA["pending_actions<br/>(confirmation gate)"]
        MEM["memory_suggestions, user_signals,<br/>calendar_connections (encrypted)"]
    end
    subgraph lg["schema langgraph"]
        CK["checkpoints: short-term memory per plan"]
        ST["store + vectors: long-term notes"]
    end
    subgraph bk["schema booking (provider)"]
        V["venues, slot_templates, slots"]
        H["holds, reservations, charges,<br/>idempotency_records, reservation_events"]
    end
    B -. "external_ref (HTTP only)" .-> H
```

- **SeatAll's `bookings`** keeps a reference to the provider's reservation plus a snapshot of what the person was shown (time, party, policy, fee, status, when it was last read). It never copies the provider's tables.
- Table-by-table detail: [`DATA_MODEL.md`](./DATA_MODEL.md) and [`ERD.md`](./ERD.md); the booking service's own tables: [`BOOKING_SERVICE_DATA_MODEL.md`](./BOOKING_SERVICE_DATA_MODEL.md).
- Local data: `make seed` loads the 12 people and 4 groups (Wine Thursday, SeatAll Team, Veg Friends, Booking UI Test); `make reset-demo` empties plans and chats and reloads them.

### 10.1 Memory layers

```mermaid
flowchart TB
    S["Short-term: LangGraph checkpoints<br/>one thread per plan, last 24 messages shown"] 
    F["Plan facts: read from the tables on every step<br/>(never trusted from old chat)"]
    L["Long-term: preferences, learned signals,<br/>notes (pgvector, recall threshold)"]
    S --> AGENT["Agent run"]
    F --> AGENT
    L --> AGENT
    AGENT -->|"person says 'I hate sushi'"| P["their profile (only the speaker's)"]
    AGENT -->|"plan completed"| L
```

---

## 11. Login and security

| Area | Today | Planned |
|---|---|---|
| Login | A login screen (email + the shared password in `SEATALL_PASSWORD`) for five people; a cookie session. Every route reads the cookie (S12b); `user_id` in the URL is ignored unless `SEATALL_ALLOW_USER_ID_PARAM=true` (tests only) | Production accounts (S12d); no Google sign-in |
| Service-to-service | The backend sends `X-Service-Key`; the booking service refuses callers without it outside local development | Cloud Run identity tokens |
| Booking service guards | Debug reset/state off when `BOOKING_ENV=prod`; CORS closed; venue-cancel demo tool only with `BOOKING_DEMO_TOOLS` | |
| Calendar | Free/busy scope only, tokens encrypted (local key; Cloud KMS in prod), signed OAuth state, reconnect banner | |
| Privacy | The group sees aggregates, never one person's profile; what someone says about a friend never changes the friend's profile | |
| Secrets | `.env` and the accounts file are git-ignored | Secret Manager |

---

## 12. Deployment (target)

| Piece | Service |
|---|---|
| API + web app | Cloud Run `seatall-api` (CPU always allocated). One image: the API also serves the built web app (`app/web_static.py`), so both share one address and the sign-in cookie works |
| Booking service | Cloud Run `seatall-booking`, private |
| Database | Cloud SQL for PostgreSQL 16 + pgvector, backups + point-in-time recovery |
| LLM + embeddings | Vertex AI |
| Local development | Docker `pgvector/pgvector:pg16`; the same migrations and seed as prod |

Promotion path and approvals: [`ROLLOUT_PLAN.md`](./ROLLOUT_PLAN.md) §3 and [`BOOKING_SERVICE_ROLLOUT_PLAN.md`](./BOOKING_SERVICE_ROLLOUT_PLAN.md). Nothing is deployed or changed in GCP without explicit approval.

---

## 13. Code layout

```text
apps/api/
├── main.py                       app, health, plan view, demo venue-cancel, /chat endpoints
├── app/
│   ├── agents/                   orchestrator, runner, tools (guarded), plan_context, prompt
│   ├── chat/                     conversation service, agent_runner, SSE broker (LISTEN/NOTIFY)
│   ├── routers/                  chat, plans (incl. book), social (me, plans, notifications), memory, calendar, stream
│   ├── services/                 booking_flow, booking_sync, booking_provider, plan_availability,
│   │                             consensus, places_service, resolution, time_text, clock
│   ├── persistence/              plans, votes, rsvp, plan_edits, plan_suggestions, messages, notifications,
│   │                             confirmations, availability, calendar, checkpoint
│   ├── memory/                   preferences, notes, signals, consolidation, suggestions
│   ├── db/models/                SQLAlchemy models
│   ├── data/directory.py         users and groups read from Postgres
│   └── security/                 token encryption, signed OAuth state
├── migrations/                   Alembic (0001-0005)
├── scripts/                      seed, reset_demo, setup_langgraph, run_memory_jobs
└── tests/                        unit tests + tests/db against a real Postgres
apps/mobile/                      Expo web app (Home, Plans, Friends, group chat, Book panel, bell)
apps/fake_booking/                the booking service (own migrations, tests, README)
apps/mcp/                         archived, do not touch
```

---

## 14. Observability and quality

- Optional LangSmith traces of agent runs (`LANGSMITH_*` settings).
- The booking service logs one line per request (method, path, status, time, request id), never query strings or bodies.
- Tests run against a real Postgres (`seatall_test`): `make test` runs the booking service's tests and the API's. Acceptance scenarios A/B/C and TEST_001 are in [`QA_TEST_PLAN.md`](./QA_TEST_PLAN.md).

---

## 15. Decision log

| # | Decision | Alternatives | Why |
|---|---|---|---|
| 1 | ReAct agent is the only agent; the fixed pipeline and its flag were removed (2026-10-11) | Keep it as a fallback | It still needed Gemini to parse every message, so it was no fallback, and it could not do RSVPs, suggestions, rescheduling or guarded booking. Two paths meant double testing |
| 2 | Postgres only; LISTEN/NOTIFY + SSE for live chat | Firestore; WebSockets + Redis | One database to run and secure |
| 3 | One `conversations` table for 1:1, plan threads and group chats | Thread id on plans only | Covers all chat types without schema changes |
| 4 | Advisory voting; the most-voted option gets the organizer's Book button | Automatic majority threshold | Team decision 2026-10-08. (Open question: should the organizer be able to book any option?) |
| 5 | Group admin + plan organizer | Owner only | Works when the admin is not attending |
| 6 | Single prod environment, local acceptance first | Staging + prod | University project; replayable migrations keep it safe |
| 7 | Web-only, in-app alerts (bell polled every 8 s) | Push + SMS | Simpler, no extra providers |
| 8 | Own login (cookie sessions, Google sign-in) | Firebase Auth | No Firebase dependency. Not built yet |
| 9 | `friends` table, one-sided adds; admin creates groups | Mutual friend requests | Simplest flow, matches the design |
| 10 | **One agent memory per plan**, plan chosen by the server, plan facts re-read from the tables, transcript trimmed to 24 messages (2026-10-10) | One memory per chat | A chat can hold several plans; mixing them made "cancel it" hit the wrong plan |
| 11 | **Booking, cancelling, rescheduling and hand-off need the person's own "yes", enforced in code** (`pending_actions`), not by a flag the model sets (2026-10-10) | Model sets `confirmed=true` | A long chat or a vague "ok" must never book something nobody approved |
| 12 | The booking service is a **separate service on the shared Cloud SQL**, in its own schema with its own role and migrations; HTTP only (2026-10-10) | One database per service; stay in memory | It stands in for an outside system, so the boundary stays in code and permissions; one thing to run and pay for; restarts no longer lose bookings |
| 13 | The **Book and Cancel buttons** call the API directly: preview, then confirm. The organizer's click is the confirmation (2026-10-11) | Button posts a chat message and relies on the agent | Fewer steps and no dependence on the model for a click |
| 14 | **SeatAll reconciles with the provider** (when a plan is opened, when the agent runs, always before booking/cancelling); a venue-side cancellation puts the plan back to planning and tells the group (2026-10-10) | Provider pushes events | Polling is enough for the demo; the provider's event history is kept for later |
| 15 | Seed gives every teammate the same 12 people and 4 demo groups with empty chats; `make reset-demo` goes back to that (2026-10-11) | 17 scripted scenario groups | Less noise for demos and testing; the scenario groups remain for the tests |
| 16 | Named times ("lunch", "afternoon") are resolved by the server; the date defaults to the plan's day (2026-10-11) | Ask the person for an exact time | The agent should record a suggestion, not interrogate |
| 17 | **The agent reads all of a group's chat but answers only when mentioned** (2026-10-11): it is shown what was said since its last reply as context; it never replies to un-mentioned messages, and a "yes" in that context never counts as a confirmation | Agent reacts to every message; keep ignoring un-mentioned chat | Proactive replies are noisy, cost a model call per message and are hard to trust; ignoring the chat lost things like a phone number typed just before `@SeatAll` |
| 18 | **A person the agent just asked a question can answer without mentioning it** (2026-10-11): its latest message ends with `?` and replied to that person's message, the answer is that person's first plain message within 10 minutes (`answers_agent_question`) | Always require `@SeatAll` | Requiring a mention to answer the agent's own question made people repeat themselves; it still never replies to anyone it did not just ask; and a yes must be only a yes, because a casual "lol ok thanks" after the agent's confirmation question booked a table in testing |
