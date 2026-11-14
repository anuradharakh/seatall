# System architecture

[← Back to the README](../../README.md)

The services, how they talk to each other, what lives in the database, and where the code is.

## System architecture

![SeatAll architecture: five event sources feed an ingest job into Postgres; the API and agent read the database and call the booking service, Google Places, weather and calendars; the web app sits on top](../diagrams/seatall-architecture.png)

<details>
<summary>The same thing as text, with live chat and memory</summary>

```text
Web app ──► FastAPI ──► ReAct agent (Gemini) ──► tools ──► Google Places
              │                 │                          ├─► booking service (HTTP) ──► schema booking
              │                 │                          └─► events table (read-only) ──► schema events
              │                 └─ memory: LangGraph checkpoints (one per plan) · notes store (pgvector)
              └─ Postgres: users, groups, plans, votes, bookings, messages, memory tables
   ▲ live messages: Postgres NOTIFY → every API instance → open browser streams (SSE)
```

</details>

Sequence diagrams (an agent run, the booking confirmation, a venue cancelling, the data model) are in [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md). The editable source of the picture above is [`docs/diagrams/seatall-architecture.html`](../diagrams/seatall-architecture.html).

The database is the source of truth. The agent re-reads the plan from it on every step and never trusts old chat for facts, and the tools enforce the rules. Only the organizer can book, and ids come from the server, never from the model.

### End-to-end application architecture

```mermaid
flowchart LR
    subgraph users["People"]
        A["Browser: person A"]
        B["Browser: person B"]
    end

    WEB["Web app<br/>Expo web build<br/>:19006"]

    subgraph backend["SeatAll backend (FastAPI :8080)"]
        API["REST + SSE endpoints"]
        AGENT["ReAct agent<br/>(LangGraph + 28 tools)"]
    end

    BOOK["Booking service<br/>(FastAPI :8090)<br/>demo provider"]
    EVENTS["Events service<br/>ingest + compile + embed<br/>Muse webhook :8097"]

    subgraph pg["One Postgres 16 + pgvector"]
        PUB[("schema public<br/>users, groups, plans,<br/>votes, bookings, messages")]
        LG[("schema langgraph<br/>checkpoints + notes store")]
        BK[("schema booking<br/>venues, slots, holds,<br/>reservations")]
        EV[("schema events<br/>seatall_events")]
    end

    GEM["Vertex AI<br/>Gemini + embeddings"]
    JEV["Jev classifier<br/>(TypeSafe AI)"]
    PLACES["Google Places"]
    CAL["Google Calendar<br/>(free/busy only)"]
    NWS["National Weather Service"]

    A --> WEB
    B --> WEB
    WEB -- "HTTP + live stream (SSE)" --> API
    API --> AGENT
    API --> PUB
    API --> CAL
    AGENT --> PUB
    AGENT --> LG
    AGENT --> GEM
    AGENT --> JEV
    AGENT --> PLACES
    AGENT --> NWS
    AGENT -- "read-only role events_reader" --> EV
    backend -- "HTTP, service key" --> BOOK
    BOOK --> BK
    EVENTS --> EV
```

### The pieces

| Piece | What it is | Where |
|---|---|---|
| Web app | Expo (React Native), shipped as a web app | `apps/mobile` |
| API and agent | FastAPI, a LangGraph ReAct agent on Gemini (Vertex AI) | `apps/api` |
| Booking service | A demo provider with its own port, its own Postgres schema, role and migrations. SeatAll only talks to it over HTTP | `apps/fake_booking` |
| Events service | Pulls events from five sources into one deduplicated table that the app reads, plus the Muse webhook | `apps/events` |
| Jev | A hosted classifier (TypeSafe AI, `typesafe-sdk`) that answers short multiple-choice or yes/no questions with a probability. Used for routing and the chat gates, never for writing replies | `apps/api/app/agents/routing.py`, `apps/api/app/chat/` |
| Mood boards | 51 bundled inspiration pictures, your saved moods, and the request a mood becomes | `apps/mobile/src/moods.ts`, `apps/api/app/memory/moods.py` |
| Database | PostgreSQL with pgvector: local Docker now, Cloud SQL later. No Firestore | schemas `public`, `langgraph`, `booking`, `events` |
| Live chat | Server-Sent Events plus Postgres LISTEN/NOTIFY | in the API |

### Inside the backend

```mermaid
flowchart TB
    subgraph routers["HTTP layer"]
        R1["chat: messages, history"]
        R2["plans: vote, RSVP, suggest,<br/>reschedule, book, cancel"]
        R3["social: me, friends, groups,<br/>notifications, curated events"]
        R4["memory + calendar + moods"]
        R5["stream: SSE per user"]
    end

    subgraph chat["Chat layer (app/chat)"]
        D["dispatch.py<br/>who runs on this message"]
        G["gate.py<br/>speak gate (Jev)"]
        O["offer.py<br/>plan offer (Jev + Gemini)"]
        AR["agent_runner.py<br/>lock, background, save reply"]
    end

    subgraph agentpkg["Agent (app/agents)"]
        RUN["runner.py<br/>stream, claims check, usage"]
        ORCH["orchestrator.py<br/>create_react_agent + Gemini"]
        ROUTE["routing.py<br/>what / where / occasion"]
        TOOLS["tools.py<br/>28 guarded tools"]
        CTX["plan_context.py<br/>plan block from Postgres"]
        PROMPT["prompt.py + prompts/"]
        TRIG["triggers.py<br/>nudges"]
    end

    subgraph svc["Services (app/services)"]
        BF["booking_flow.py"]
        VS["venue_scout.py"]
        CONS["consensus.py"]
        PA["plan_availability.py"]
        RES["resolution.py"]
        WX["weather.py"]
        ES["events_search.py"]
        CUR["curated.py"]
    end

    subgraph store["Persistence + memory"]
        P1["plans, votes, rsvp, suggestions"]
        P2["confirmations (pending_actions)"]
        P3["checkpoint (per-plan memory)"]
        P4["memory: preferences, notes,<br/>turn-downs, moods, consolidation"]
        P5["chat broker: LISTEN/NOTIFY"]
    end

    routers --> chat --> AR --> RUN --> ORCH
    RUN --> ROUTE
    ORCH --> PROMPT
    ORCH --> CTX
    ORCH --> TOOLS
    TOOLS --> svc
    TOOLS --> store
    TRIG --> CTX
    R5 --> P5
```

### Deployment boundaries

| Component | Boundary |
|---|---|
| Web app (`apps/mobile`) | Talks only to the API over HTTP and SSE |
| API and agent (`apps/api`) | Owns schemas `public` and `langgraph`; the only component that calls Gemini, Jev, Google Places and Calendar |
| Booking service (`apps/fake_booking`) | Separate process, port, schema, database role and migrations; reached only over HTTP with a service key |
| Events service (`apps/events`) | Separate ingest, compile, embed jobs and webhook writing schema `events`; the agent reads it through the read-only role `events_reader` |
| Database | One Postgres 16 + pgvector instance (local Docker today, Cloud SQL planned); tests check that services cannot read each other's tables |

---
---

## Data

### Composition

| Data | Source | Stored |
|---|---|---|
| People, groups, plans, votes, RSVPs, messages, moods | The app | Postgres, schema `public` |
| Agent conversation memory | LangGraph checkpointer | Postgres, schema `langgraph` |
| Long-term notes | LangGraph `PostgresStore` with pgvector (768 dims) | Postgres, schema `langgraph` |
| Venues | Google Places, fetched live per search | Only what a plan option needs (snapshot, `place_id`) |
| Tables and reservations | Demo booking service | Postgres, schema `booking` |
| Calendar availability | Google Calendar free/busy | Not stored; only the encrypted refresh token is kept |
| Weather | National Weather Service, cached one hour | Not stored |
| Events | SeatGeek, Choose Chicago, Grok, Luma, Muse | Postgres, schema `events` (raw per source + compiled + vectors) |

### Seed data

`make seed` loads 12 test people and 4 demo groups (Wine Thursday, SeatAll Team, Veg Friends, Booking UI Test) with ids derived from handles, so every teammate's database matches. `ARGS=--all-groups` loads the 17 scenario groups the tests use. `make seed-events` loads about 24 made-up demo events dated from today.

---

## Repository structure

```text
seatall_poc/
├── Makefile                     # every local command (make help)
├── docker-compose.yml           # Postgres 16 + pgvector
├── docs/                        # architecture, data model, memory, agent design, plans, QA
│   ├── diagrams/                # architecture picture and its editable HTML source
│   ├── events/                  # events service design, plan, testing
│   └── images/                  # README screenshots
├── infra/postgres/init/         # test database bootstrap
└── apps/
    ├── api/                     # FastAPI backend + agent
    │   ├── main.py
    │   ├── app/
    │   │   ├── agents/          # orchestrator, runner, tools, routing, claims, triggers, privacy
    │   │   │   └── prompts/     # identity.md, rules.md, tools.md (frozen) + strategy/ (editable)
    │   │   ├── chat/            # dispatch, gate, offer, yes_gate, reply_classifier, broker, hub
    │   │   ├── services/        # booking_flow, venue_scout, consensus, places, weather, availability, events_search, curated
    │   │   ├── persistence/     # plans, votes, rsvp, confirmations, checkpoint, messages, notifications
    │   │   ├── memory/          # preferences, notes store, turn-downs, moods, consolidation
    │   │   ├── routers/         # chat, plans, social, memory, calendar, places, stream
    │   │   ├── registry/        # outings.yaml (activity sheet) + loader
    │   │   ├── db/              # SQLAlchemy models and session
    │   │   └── security/        # token encryption, OAuth state
    │   ├── migrations/          # Alembic
    │   ├── evals/               # routing_cases.jsonl, yes_cases.jsonl, scenarios/
    │   ├── scripts/             # seed, eval_*, scenario_runner, usage_report, run_agent_triggers
    │   └── tests/
    ├── mobile/                  # Expo web app
    │   ├── app/                 # expo-router screens: (tabs)/home, plans, friends, moods, profile; chat/[id]; plan/[id]; mood/; group/
    │   ├── src/components/      # ChatScreen, BookPanel, VotePanel, RsvpPanel, EventCard, MoodScreens, MoodWho, ...
    │   ├── assets/moods/        # 51 inspiration pictures + CREDITS.md
    │   └── e2e/                 # Playwright tests
    ├── fake_booking/            # demo booking provider (schema booking)
    ├── events/                  # sources/, compile, embed, retrieval, webhook/ (Muse), scripts/
    └── moonshot_mood_board/     # ambiance experiment: notebook, src/, eval/
```

