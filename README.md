# SeatAll

**You bring the vibes. SeatAll plans the night.**

> An agentic group-outing planner: friends chat, a guarded ReAct agent finds places and things to do that fit the whole group, checks for open tables, runs the vote, and books only after an explicit yes.

[![Project](https://img.shields.io/badge/project-UChicago%20capstone-800000)](#1-overview)
[![Python](https://img.shields.io/badge/python-3.12-3776AB)](https://www.python.org/)
[![LangGraph](https://img.shields.io/badge/agent-LangGraph%20ReAct-1C3C3C)](https://langchain-ai.github.io/langgraph/)
[![Gemini](https://img.shields.io/badge/LLM-Gemini%202.5%20Flash-4285F4)](https://cloud.google.com/vertex-ai)
[![Jev](https://img.shields.io/badge/classifier-Jev%201.13.0-6E56CF)](#9-jev-the-small-fast-decisions)
[![Postgres](https://img.shields.io/badge/db-Postgres%2016%20%2B%20pgvector-336791)](https://github.com/pgvector/pgvector)
[![Expo](https://img.shields.io/badge/web-Expo%20SDK%2058-000020)](https://expo.dev/)
[![License](https://img.shields.io/badge/license-%5BLICENSE%5D-lightgrey)](#license)

Say what you're after in the group chat, as loose as *"somewhere cozy"* or as exact as *"Italian next Saturday at 7, and one of us is vegetarian"*, and mention `@SeatAll`, or don't: a fast classifier, [Jev](#9-jev-the-small-fast-decisions), can tell when a message is meant for SeatAll, and later whether *"perfect, the 7pm one"* really means *book it*. Can't put it into words? Pick a few pictures on a [mood board](#11-mood-boards) and SeatAll writes the request for you. It already knows who's coming, what each person eats and who's actually free, so it comes back with places that have a table open, ranked for the whole group, or with [things to do](#10-events) that night, from concerts and comedy to free festivals, gathered from five event sources. Everyone votes. One person taps Book.

<p align="center"><img src="docs/images/restaurant-cards.png" width="360" alt="A restaurant request in SeatAll: it checks tables and shows the best fits as cards with a match score"></p>

*A request in the private SeatAll chat. It found Italian places, checked that they have a table at the time asked, and ranked them for the people going, with the reason under each card. In a group chat each card also has a Vote button. Venue photos are loaded live from Google Places and belong to their contributors; this image is a design mockup.*

---

## Contents

- [1. Overview](#1-overview)
- [2. Why we built it](#2-why-we-built-it)
- [3. Research questions](#3-research-questions)
- [4. Key contributions](#4-key-contributions)
- [5. Features](#5-features)
- [6. System architecture](#6-system-architecture)
- [7. The agent and its tools](#7-the-agent-and-its-tools)
- [8. Where models are used (and where they are not)](#8-where-models-are-used-and-where-they-are-not)
- [9. Jev: the small, fast decisions](#9-jev-the-small-fast-decisions)
- [10. Events](#10-events)
- [11. Mood boards](#11-mood-boards)
- [12. Booking service](#12-booking-service)
- [13. The application](#13-the-application)
- [14. Data](#14-data)
- [15. Memory and your data](#15-memory-and-your-data)
- [16. What was hard](#16-what-was-hard)
- [17. Evaluation methodology](#17-evaluation-methodology)
- [18. Results](#18-results)
- [19. What the results support](#19-what-the-results-support)
- [20. Repository structure](#20-repository-structure)
- [21. Run it yourself](#21-run-it-yourself)
- [22. Commands](#22-commands)
- [23. Configuration](#23-configuration)
- [24. Example conversation](#24-example-conversation)
- [25. Testing](#25-testing)
- [26. Limitations](#26-limitations)
- [27. How we work](#27-how-we-work)
- [28. Docs](#28-docs)
- [29. Troubleshooting](#29-troubleshooting)
- [30. Conclusion](#30-conclusion)
- [31. Data, licensing, and responsible use](#31-data-licensing-and-responsible-use)
- [32. Team, acknowledgements, and citation](#32-team-acknowledgements-and-citation)
- [License](#license)

---

## 1. Overview

1. **Chat in a group.** Friends talk as they normally would. Mention **@SeatAll** when you want help ("find us an Italian place next Saturday at 7").
2. **SeatAll plans.** It works out who is coming, remembers what each person likes and can't eat, checks when everyone is free, and finds real restaurants (Google Places), checked for an open table, ranked by how well they fit the whole group, with the reasons.
3. **Everyone answers.** People say they're in or can't make it. "Can't make it, can we do Sunday?" counts as a suggestion for the organizer to decide on, not a no.
4. **The group votes.** One vote each, and you can change it. Most votes is highlighted.
5. **The organizer books.** Only the plan's organizer sees **Book**. It shows exactly what will be booked (venue, day, time, party size) and any cancellation fee, and one more click confirms. If the restaurant cancels later, SeatAll tells the group and offers another table.
6. **SeatAll remembers.** "I hate sushi" goes on your profile. Once a plan is done it learns habits, like "this group usually goes out on Fridays".

A request can be as loose as "somewhere cozy for a date night", or as specific as "vegetarian-friendly, under $$$, near the Loop". Each place gets a match score for the whole group, and SeatAll says what the score is based on. It can also find things to do (concerts, comedy, festivals, free events, meetups); see [Events](#10-events). And if you can't put the evening into words, pick a few pictures on a [mood board](#11-mood-boards).

The repository contains two things:

- **The application:** a web app (Expo), a FastAPI backend with the LangGraph agent, a demo booking provider, and an events service, all on one Postgres database with separate schemas.
- **The research and evaluation work:** labelled evaluation sets and scripts for the agent's classifiers, scripted agent scenarios, and the *Mood Board* moonshot that ranks venues by ambiance from photos.

### Who can do what

| Role | What they can do |
|---|---|
| Member | Chat, answer a plan, vote, suggest a change, say when they're free, add friends, join groups, connect a calendar |
| Group admin | Everything a member can, plus creating the group from their friends. One admin per group |
| Plan organizer | Everything a member can, plus booking, cancelling, moving the plan, editing its details and handing it to someone else. One per plan, usually whoever started it. Only the organizer sees **Book** |

Votes are advice, not a rule. The organizer makes the call.

### How SeatAll behaves

- **When it answers.** In your own chat with it, on every message. In a group or plan chat, when a message contains `@SeatAll`, when you answer a question it just asked you ("What's your phone number?", within 10 minutes), or when a message is plainly asking for something only SeatAll would give ("so what are our options?") even without the tag. That last check is made by [Jev](#9-jev-the-small-fast-decisions); "ok", "lol" or an emoji never makes it speak. It reads what people said in between (up to 15 messages) as background.
- **When it speaks first.** Rarely, and never more than the rules allow: if friends agree on an outing in the group chat without tagging it ("let's go bowling Saturday!") and nothing is planned yet, it offers once to start a plan (at most once a week per chat). It also sends event-driven nudges, like a reminder before a plan starts or a weather warning.
- **What it knows.** Who is speaking, the plan as it is stored right now (people, answers, options, votes, booking), and its recent conversation about that plan. Each plan has its own memory, so two plans in one chat don't get mixed up.
- **What it won't do without you.** Book, cancel, reschedule or hand over a plan unless the organizer says a clear yes in their next message, or clicks the button after reading the summary. It never says something is booked until the booking system confirms it.
- **When it fails.** You get "Sorry, I couldn't finish that." and nothing risky has happened.

---

## 2. Why we built it

Planning dinner for six people usually takes a long group chat. Who's free on Saturday? Who doesn't eat meat? Somebody suggests a place, somebody else says it's too far, and in the end one person has to call and book. The thinking is shared, the chore of organizing lands on one person.

We wanted an assistant that sits in that chat and does the legwork, but stays honest about it. It should never book something nobody agreed to, never expose one friend's private details to the others, and never claim a table exists when the restaurant hasn't said so.

- **Group constraints multiply.** Every extra person adds a schedule, a diet, a budget and a neighbourhood.
- **Recommendations are built for individuals.** A group needs a ranking that fits everyone, explained in aggregate.
- **A "booked!" that isn't booked is worse than no help.** Chat models readily claim actions they never took.
- **Availability is the real filter.** A great option with no table at 7 PM wastes a whole round of voting.

### Strategic hypotheses

1. A single LLM agent with deterministic, guarded tools can plan group outings end to end while never taking a risky action without explicit human confirmation.
2. Small, fast classifiers for narrow decisions (should the agent speak, what kind of outing is this, is this reply a yes) make the agent cheaper and more reliable than asking the main LLM to decide everything.

---

## 3. Research questions

| ID | Research question | Evidence status |
|---|---|---|
| RQ1 | Can a ReAct agent plan and book group outings while code-level guardrails prevent unconfirmed or unauthorized actions? | Measured: scripted scenarios (63 of 63 with routing on) and the yes-check eval (no false yeses) |
| RQ2 | Can a lightweight classifier route a message to the right kind of outing accurately and fast enough to shape the agent's prompt and tools? | Measured: 126 labelled messages × 3 runs, ~99% accuracy, median 89 ms |
| RQ3 | Can a model reliably tell whether an ambiguous reply is a "yes" to a specific booking summary? | Measured: 63 labelled replies × 3 runs, no false yes and no missed yes |
| RQ4 | Can photo embeddings rank venues by ambiance in a way that agrees with people? | Measured (moonshot): centered cosine reaches mean Spearman 0.74 vs a human agreement of 0.68 |

---

## 4. Key contributions

- **One agent, guarded tools.** A LangGraph ReAct agent on Gemini 2.5 Flash chooses which of 28 deterministic tools to call. Every safety rule is enforced inside the tools, so a prompt mistake cannot break it.
- **A two-step confirmation gate.** Booking, cancelling, rescheduling and handing over a plan first create a stored proposal; the action runs only on a later message, from the same person, with identical details, while the proposal is still fresh.
- **Jev for the small decisions.** A hosted classifier answers narrow questions with a probability: is this message for SeatAll, what kind of outing is this, is this reply a yes, are friends agreeing to go out.
- **Outing routing.** One classifier call labels *what*, *where* and *occasion*; the answers pick prompt sections and drop tools that cannot apply.
- **Availability-first suggestions.** `scout_venues` checks the top five candidates for a table before showing the best three.
- **Claims check.** Every reply is checked against the tools that actually ran; a reply that claims an action no tool performed gets one more turn to fix it.
- **Privacy filter on every tool result.** Private profile data never reaches the model; ids are injected by the server.
- **Per-plan memory.** One LangGraph checkpoint thread per plan, with plan facts re-read from Postgres on every step.
- **A five-source events service** with confidence levels, deduplication and meaning-based search.
- **Mood boards** that turn pictures into a request, plus a moonshot that scores venues by ambiance from photos.
- **Measurable decisions.** Every agent decision is logged to Postgres and LangSmith, with an evaluation script for each classifier.

---

## 5. Features

- **Group chat** with live messages, friends, and groups with an admin: add members, hand on the role, leave. A group can say how often it usually meets, and SeatAll notices when it goes quiet.
- **Planning with `@SeatAll`:** who's coming, everyone's preferences, restaurant search and ranking, and tables checked before a place is shown.
- **Answers and votes:** "I'm in", "can't make it", suggesting a change, voting, a reminder to vote, rescheduling, handing a plan over, cancelling.
- **Finding a time** from connected calendars (free or busy only), times people type in, or their usual times.
- **Booking** with a summary and an explicit confirmation, cancellation fees shown first. The repo includes a demo booking provider; if a venue cancels, SeatAll tells the group and offers another table.
- **Events** from five sources, shown as cards with a match score from the group's availability. Pick one and it becomes a plan option the group can vote on. Events link out to the event's own page. Home also shows events picked for each of your groups.
- **Mood boards:** pick pictures from the Inspiration Gallery and SeatAll turns them into a request for places, for you or a group.
- **Outing routing:** SeatAll first works out what kind of outing a message is about (dinner, a bar, a show, bowling, a potluck at home) and whether there is an occasion (a birthday, a date night), and plans accordingly.
- **Weather:** a forecast from the National Weather Service, brought up only when there's a risk and the place is exposed (a patio, a rooftop, a park).
- **Nudges:** the agent speaks up when the group should hear something (everyone voted, a tie, the start is close, rain).
- **Memory** of preferences, group habits and learned tastes.
- **Add to calendar:** a booked plan gives you a link and an `.ics` file.

---

## 6. System architecture

![SeatAll architecture: five event sources feed an ingest job into Postgres; the API and agent read the database and call the booking service, Google Places, weather and calendars; the web app sits on top](docs/diagrams/seatall-architecture.png)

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

Sequence diagrams (an agent run, the booking confirmation, a venue cancelling, the data model) are in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md). The editable source of the picture above is [`docs/diagrams/seatall-architecture.html`](docs/diagrams/seatall-architecture.html).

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

## 7. The agent and its tools

There is one agent: a LangGraph ReAct agent (`create_react_agent`, [`app/agents/orchestrator.py`](apps/api/app/agents/orchestrator.py)) on Gemini 2.5 Flash (temperature 0.3, 60 s timeout, 2 retries). The model decides which tool to call and when; the tools are ordinary, deterministic Python that read and write Postgres. That split is the whole design: **the model is the agentic part, the tools are the reliable part, and the risky tools are guarded in code.**

### One run, step by step

1. **A message arrives** (`app/chat/dispatch.py`). In a group chat it only reaches the agent if it is tagged, answers SeatAll's question, or passes the Jev speak gate. One run per conversation at a time (Postgres advisory lock).
2. **Routing** (Jev) labels the outing: what, where, occasion. This decides which strategy sections go into the prompt and which tools are bound for this run.
3. **The system prompt is built fresh for every model call** ([`app/agents/prompt.py`](apps/api/app/agents/prompt.py)): today's date, the user's and the venue's time zones, and a **plan block** read from the tables right now (people, answers, options, votes, booking, any summary waiting for this person's yes). The prompt files are in [`app/agents/prompts/`](apps/api/app/agents/prompts/): `identity.md`, `rules.md`, `tools.md` are frozen; `strategy/` (restaurants, tables, things to do, celebrations, hangouts, food and drinks, general) is the only part a prompt optimizer such as GEPA may tune.
4. **The loop.** Gemini calls a tool, reads the result, calls another, and so on, until it can reply. Each run has a cap on tool calls (`SEATALL_MAX_TOOL_CALLS`, default 8; recursion limit 2 × 8 + 1). The conversation memory is the plan's own LangGraph thread in Postgres, trimmed to the recent messages (`SEATALL_CONTEXT_MESSAGES`, default 24); facts always come from the plan block, never from old turns.
5. **Every tool result passes a privacy filter** (`app/agents/privacy.py`) before the model sees it, so one person's private profile data never reaches the model, whichever tool returned it.
6. **Claims check** (`app/agents/claims.py`). If the reply says something was done ("I've updated your RSVP") or promises a search ("I'll look for…") with no tool behind it in this turn, the agent gets one more turn to do it or to reword.
7. **The reply** streams to the chat. If anything fails: "Sorry, I couldn't finish that." Every decision along the way (routing, gates, guarded actions, token usage) goes to the decision log and LangSmith.

```mermaid
sequenceDiagram
    participant U as Person
    participant API as Chat API
    participant D as dispatch.py
    participant J as Jev
    participant R as runner.py
    participant A as ReAct agent (Gemini)
    participant T as Tools
    participant DB as Postgres

    U->>API: posts a message
    API->>DB: save message, NOTIFY
    API->>D: next_step()
    alt tagged, private chat, or answering SeatAll's question
        D->>R: run the agent
    else untagged group message
        D->>J: is this meant for SeatAll? (speak gate)
        J-->>D: probability
        D->>R: run only if >= 0.6
    end
    R->>J: routing: what / where / occasion
    R->>A: message + background chat
    loop at most 8 tool calls
        A->>DB: plan block re-read for the prompt
        A->>T: tool call
        T->>DB: read / write
        T-->>A: result (through privacy.for_model)
    end
    A-->>R: reply
    R->>R: claims check (one more turn if unbacked)
    R->>DB: save reply + cards, NOTIFY
    DB-->>U: live update over SSE
```

### The tools

28 tools in [`app/agents/tools.py`](apps/api/app/agents/tools.py):

| Group | Tools | What they do |
|---|---|---|
| Who and when | `resolve_participants`, `check_availability`, `offer_availability` | Work out who the plan is with (names, groups, "just me and Sam"), find times everyone is free from calendars, typed times and usual times, and record a time someone offers |
| Finding places | `search_places`, `rank_venues`, `scout_venues`, `check_table_availability`, `check_weather` | Google Places search, ranking for the whole group (rating, diet, cuisine, budget, avoids), checking the top five for an open table before they are shown, and the National Weather Service forecast (brought up only when there's a risk and the place is exposed: a patio, a rooftop, a park) |
| Finding events | `search_events`, `choose_event` | Search the events table (read-only role) and save a picked event as a plan option |
| Voting and answers | `set_my_rsvp`, `cast_my_vote`, `remind_to_vote`, `recommend_place`, `note_why_not` | The speaker's own answer and vote only, the organizer's vote reminder, SeatAll's pick, and why someone turned a place down |
| Changing the plan | `suggest_change`, `decide_suggestion`, `set_plan_time`, `set_plan_budget`, `update_plan_details`, `switch_plan` | Suggest a new time or place, accept or decline a suggestion, move the time, set the price range, rename or resize the plan, and pick which plan in the chat is being talked about |
| Guarded actions | `book_reservation`, `cancel_booking`, `cancel_plan`, `hand_off_plan` (plus `set_plan_time` and `decide_suggestion` on a time) | Only the organizer, and only after a clear yes (below) |
| Memory | `remember_preference`, `recall_memory`, `get_plan_status` | Save a lasting preference ("I'm vegetarian"), recall what SeatAll knows about the people and the group's habits, and say what is still blocking the plan |

### How a guarded action works

The first call never acts. It stores a *pending action* (`pending_actions` table, `app/persistence/confirmations.py`) and returns a summary: venue, day, time, party size, any cancellation fee, a heads-up about people who haven't answered, and for a time move, which places still have a table at the new time. The action only runs on a later turn, with the same details, while the proposal is fresh, and only if **that person's own next message** is a clear yes (the plain-yes rules `is_affirmative`, then the [Jev yes check](#9-jev-the-small-fast-decisions)). The model never sets a "confirmed" flag, and ids always come from the server. So the agent can describe a booking, but it can't skip the yes. If the warnings change before the yes, a fresh summary is issued instead of booking.

```mermaid
stateDiagram-v2
    [*] --> proposed: first tool call saves a pending_actions row (summary incl. fees)
    proposed --> confirmed: later message, same person, same details, still fresh, clear yes
    proposed --> superseded: a different proposal of the same kind
    proposed --> expired: TTL passes
    proposed --> proposed: reply is not a clear yes (asked again)
    confirmed --> executed: the action runs once (idempotency key)
    executed --> [*]
```

### Other guarantees in code

| Rule | Where it is enforced |
|---|---|
| Venue facts come from Google, not the model | `rank_venues` re-fills each venue from the run's search results or the plan's saved options by `place_id` |
| Never invent a venue | `book_reservation` and `check_table_availability` take a plan option id, not a venue |
| Only the organizer books | `book_reservation` checks `plans.organizer_id` |
| Book the popular choice | Booking needs at least one vote and the top option (a tie for the top is fine) |
| No double booking | `bookings.idempotency_key` plus provider idempotency |
| A "yes" in background chat never confirms | Only the speaker's own message counts |
| Adding people is asked, never assumed | `resolve_participants` asks before adding someone the person didn't name |
| A price said in chat survives | `set_plan_budget` saves it on the plan; it wins over profile defaults |
| Bounded cost | Max 8 tool calls per turn |

### Fewer tools when they don't fit

When routing is confident the outing isn't food (bowling, a show), the table check and booking tools are left out (`search` level); when the plan is at someone's home, all five restaurant tools are (`none` level). A smaller toolset means fewer wrong turns and fewer tokens.

### Ranking and Venue Scout

`app/services/consensus.py` is a pure scoring function: rating 0.30, dietary 0.30, cuisine 0.20, budget 0.20, weight-normalized over the factors that apply; an "avoid" hit multiplies the score by 0.35. `app/services/venue_scout.py` runs a fixed sequence with no LLM inside: search Google Places, rank for the group, check the top 5 (`SEATALL_SCOUT_CANDIDATES`) at the booking service for the plan's date and party size, and return the best 3, a table near the requested time first. It fails soft: booking service down means "unknown", nothing free means `none_available` with reasons.

### Nudges

`app/agents/triggers.py` (`make triggers`) detects plan moments with pure rules: everyone answered, a vote tie, a clear winner, answers pending too long, the start approaching, weather risk for an exposed plan. A second, restricted agent writes the message: its only tool is `get_plan_status` and it has no checkpointer, so a nudge never enters the plan's memory. One nudge per plan state, a cooldown, a per-plan cap, and a fixed fallback sentence if the model fails.

### Plan lifecycle

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> planning: people resolved, options found
    planning --> ready_to_book: answers and votes are in
    planning --> planning: suggestion accepted / time moved
    ready_to_book --> booked: organizer's clear yes + provider confirms
    booked --> planning: venue cancels (SeatAll tells the group, offers another table)
    booked --> completed: outing happens
    planning --> cancelled: organizer cancels
    booked --> cancelled: organizer cancels (fee shown first)
    completed --> [*]
    cancelled --> [*]
```

More detail, including every rule and the design audit: [`docs/AGENT_DESIGN.md`](docs/AGENT_DESIGN.md) and the sequence diagrams in [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).

---

## 8. Where models are used (and where they are not)

**No tool generates text with an LLM.** The planning model is the one ReAct agent; everything it calls is deterministic code or an external API. Three tools use embeddings, and the guarded action tools reach Jev through the confirmation gate.

| Path | Model | Type | Purpose |
|---|---|---|---|
| ReAct agent (`orchestrator.py`) | Gemini 2.5 Flash | Generation | Chooses tools and writes replies |
| Claims correction, empty-reply rescue (`runner.py`) | Gemini 2.5 Flash | Generation | One extra turn when a reply is unbacked or empty |
| Speak gate, routing, yes check, plan offer | Jev | Classifier | See [section 9](#9-jev-the-small-fast-decisions) |
| `recall_memory` | text-embedding-005 | Embedding | pgvector search over saved notes |
| `note_why_not` | Vertex embeddings | Embedding | Merge turn-down reasons that mean the same |
| `search_events` | Gemini embedding | Embedding | Match a mood to event vectors |
| Nudges (`triggers.py`) | Gemini 2.5 Flash | Generation (restricted agent) | Write a group nudge from `get_plan_status` only |
| Plan offer idea (`offer.py`) | Gemini 2.5 Flash | Generation | Shorten the friends' idea to 6 words |
| Memory consolidation | Gemini 2.5 Flash | Structured output (temp 0) | Propose long-term memories after a plan ends |
| Events ingest (`apps/events`) | Grok (xAI) + Gemini embedding | Generation + embedding | Find events on X and the web; embed every event |
| All other tools | None | Plain Python + APIs | Google Places, NWS weather, booking service, Postgres |

---

## 9. Jev: the small, fast decisions

Gemini plans the outing. But a chat app also needs many small, quick judgements: *is this message for SeatAll? is that reply really a yes? is this a dinner or a bowling night?* Asking the big model each time would be slow and expensive, and its answers are hard to threshold. For these we use **Jev**, a hosted classifier from TypeSafe AI (`typesafe-sdk`, model `jev-1.13.0`, pinned so evals stay comparable). Jev answers a multiple-choice or yes/no question with a **probability**, so each use has a threshold we can tune on logged data.

Jev only ever decides; it never writes what SeatAll says. Fixed rules always run first, and no key or a Jev failure falls back to the old behaviour, so the app works without it.

| Where | The question Jev answers | Threshold | What happens |
|---|---|---|---|
| **Outing routing** (`app/agents/routing.py`) | What do they want to do (32 activities in 5 categories, from `app/registry/outings.yaml`)? Out or at someone's home? Any occasion (16 occasions in 7 rule groups: birthday, date night, bachelorette…)? One call, three questions | 0.6 for the category, 0.85 to name the exact activity | Picks which strategy section and tools the agent gets. A confident non-food outing leaves out the restaurant tools; "at my place" switches to coordination with no venue search; an occasion brings its own rules (guest of honor first, a couple, a somber tone). If the plan changes type, the agent confirms first |
| **Speak gate** (`app/chat/gate.py`) | Is this untagged message in a group chat asking for something only SeatAll would give? | 0.6 | SeatAll answers without the `@SeatAll` tag. On a live check, friends talking scored at most 0.37 and requests to SeatAll at least 0.70 |
| **Yes check** (`app/chat/yes_gate.py`) | Is this reply the go-ahead for exactly the action SeatAll proposed (the summary they were shown)? | 0.85 | Lets "perfect, the 7pm one" confirm a booking. Only reached when the plain-yes rules refuse a reply, and never for a reply with a question, a "but", "wait" or "instead", a "thanks" or "lol", or a doubt like "I guess" |
| **Plan offer** (`app/chat/offer.py`) | Are the friends proposing or agreeing to go out together? | 0.7 | One offer to start a plan, once a week per chat, only when nothing is planned. Anyone's yes in the next 30 minutes starts it, and whoever says yes organizes |
| **Reply classifier** (`app/chat/reply_classifier.py`) | Is this plain message an answer to SeatAll's last question? | n/a | Shadow mode only, off by default: it logs its verdict next to the regex's, and the regex still decides |

Routing modes: `on` (default), `shadow` (label and log only, in the background), `off`. With no confident label, every strategy section is in the prompt, so switching back is one setting.

Every Jev call is logged in the decision log (`activity_events`, `type = agent_decision`) with its probability, the route taken, latency and model, so thresholds are tuned on real data. Each one can be turned off with its own setting (see [Configuration](#23-configuration)).

**How we measured it.** Routing on 126 labeled requests × 3 runs: the right restaurant level every time, median 89 ms a call; with routing on, the agent scenarios passed 63/63 (62/63 off) and used fewer Gemini tokens (`make eval-routing`). The yes check on 63 labeled replies × 3: no false yes and no missed yes (`make eval-yes`).

---

## 10. Events

Restaurants are only half a night out. SeatAll also finds **things to do**: concerts, comedy, theatre, festivals, museums, pop-ups, free food and community meetups in Chicago.

Events have their own service so that a flaky source can never slow down a chat. Nothing is fetched while someone is asking a question. The agent reads a table that a separate ingest fills, and there is no second agent: it is one more tool (`search_events`) for the same ReAct agent.

```text
SeatGeek ─┐
Choose Chicago ─┤
Grok (X posts) ─┼─► one table per source (raw data kept) ─► compile: scope, dedupe, merge ─► events.seatall_events
Luma ─┤                                                                                     └─► embed: one vector per event
Muse ──(webhook)┘
                                         search_events (read-only role events_reader) ◄── the agent
```

### Where events come from

| Source | What it gives us | How we get it |
|---|---|---|
| SeatGeek | Ticketed concerts, sports, comedy and theatre with exact times and prices | Its public API |
| Choose Chicago | Festivals, museums, exhibits and cultural events, some marked free | Its public events API |
| Grok (X posts) | Pop-ups, free food and other things announced on X | Grok's X search (a paid API), run by hand |
| Luma | Community events and meetups | Luma's MCP server, signed in once as the SeatAll account |
| Muse | Events people share from Instagram and Facebook | A webhook that Muse posts to |

Each source keeps its own table with the raw data, and a compile step merges them into one table of unique events (same day, same place, similar title). Two listings from one source are never merged, so a matinee and an evening show stay what they are. Because the compile only reads what is already stored, a rule change costs nothing, even for the paid source. Only one compile runs at a time (a Postgres advisory lock), since both the ingest job and the Muse webhook compile.

### How much to trust an event

Every event carries a confidence level, and it only ever goes up:

| Level | When | How it's shown |
|---|---|---|
| `official` | From a listing source (SeatGeek, Choose Chicago, Luma), or a Grok find from an X account on our trusted list or backed by the organizer's or venue's own page | Plainly |
| `corroborated` | Anything that two or more sources agree on | Plainly |
| `unconfirmed` | Only seen in one post: an X post with nothing official behind it (Grok), or a post someone saved through Muse | With a caution: "seen only in a post, check the link". It also ranks lower |

Source text is treated as untrusted: only `https` links are kept, fields are capped in length, and event text is never handed to a model as instructions.

### How the agent searches

```text
hard filters in SQL (date window, area and distance, free, category, confidence)
  -> up to 200 candidates (closest in meaning first when there is a mood)
  -> score: meaning or keywords + how soon + distance + confidence + free
  -> a diversity pick (at most 2 per venue, long runs like exhibits pushed down), top 6 with their sources
```

Filters are exact; keywords and a mood only change the order. A mood ("something cozy and low-key") is matched by meaning: every event gets a 768-dimension Gemini embedding of its descriptive text (`make embed`), from the same model as the mood-board experiment, so text and pictures share one space. Nothing personal goes into a query, only dates, filters and the mood words.

### In the app

- **Event cards** in the chat, each with a **% match**: how many people in the plan are free for the event, from connected calendars, typed-in times and usual times (usual times count half). It is always a count, never a name.
- **Pick one** (`choose_event`) and it becomes a plan option like a restaurant: the group votes and answers, and the time comes from the event. Events are never booked inside SeatAll: the plan screen shows **Get tickets**, a link to the event's own page.
- **Picked for your groups** on Home: for your three most recently active groups, events of the next two weeks chosen by the group's interests and ranked by how many members are free (`GET /api/me/curated`). "Let's go" opens the group chat with the event typed in, ready to send. When a group has gone quiet past its usual rhythm, "SeatAll noticed" suggests that group's events first.
- **If the events table is down**, the tool says so and the agent carries on with restaurants.

### The Muse webhook

Muse lets people share events they saved from Instagram and Facebook. A Muse agent POSTs them to a small FastAPI app in the events service (`apps/events/webhook/main.py`, `make webhook` on port 8097, exposed with ngrok for now). Each person has their own webhook URL with a token in it (`/v1/inbox/<token>`, or the token as a Bearer header). Tokens are stored only as hashes, and `python -m scripts.muse_show_urls <public url>` issues them, shown once. Each delivery is logged (`events.muse_deliveries`), its events are stored (`events.muse_events`), and the Muse source is compiled into the events table right away.

### Costs and limits

- **Grok** is a paid API, so it runs by hand. Each call's cost is estimated from its token and search usage, with a daily spend cap (`GROK_SPEND_CAP_USD`, $2.00 by default) and a cooldown between calls (`GROK_COOLDOWN_SECONDS`, 30 by default). A saved response can be re-ingested at no cost.
- **Choose Chicago** waits 20 seconds between requests, on purpose.
- **Luma** goes through Luma's MCP server, signed in once as the SeatAll account (`apps/events/scripts/luma_authorize.py`).
- **Do312** is not used: it blocks automated access and its terms are unclear. Choose Chicago data needs permission and SeatGeek's storage terms are unread, so event data stays on local machines for now.

The full design (data model, dedupe rules, retrieval, deployment) is in [`docs/events/`](docs/events/README.md), and the teammate testing checklist in [`docs/events/TESTING.md`](docs/events/TESTING.md).

---

## 11. Mood boards

Sometimes you know the feeling you want, not the cuisine. A mood board lets you show it.

1. **Pick pictures.** The Moods tab is an Inspiration Gallery of 51 pictures bundled with the app (candlelit dinners, cocktail bars, rooftop terraces, retro diners, live jazz, family tables and more). Pick 5 to 12. Each picture is tagged with one of SeatAll's vibe words: `romantic`, `intimate`, `cozy`, `quiet`, `casual`, `lively`, `nightlife`, `trendy`, `upscale`, `artsy`, `outdoor`, `family_friendly`.
2. **Add context (optional).** A few words that pictures can't say ("hidden gem, not too loud").
3. **SeatAll reads the vibes.** The most-picked vibes come first (up to 5) and name the mood ("Romantic & cozy").
4. **Find places with this mood.** SeatAll asks **who's coming**: just you (your private SeatAll chat), one of your groups (the group chat, with `@SeatAll` in front), or a new group with friends. That chat opens with the request typed in, like *"Find somewhere romantic and cozy, with live music: hidden gem"*. Nothing is sent until you send it, and the mood itself stays private: only the request text goes into the chat.
5. **Keep it.** Save the mood (up to 50) to use again, rename it, change its pictures, or delete it.

A mood never searches by itself. It becomes a normal request, so the agent, Jev routing and the usual ranking do the finding, and every rule (privacy, confirmation, availability) still applies. Moods are private to you: someone else's mood is "not found", never "forbidden". The pictures are inspiration under the Unsplash License (`apps/mobile/assets/moods/CREDITS.md`), never photos of real venues.

| Where | What |
|---|---|
| `apps/mobile/src/moods.ts` | The pictures, their vibe words, and the request a mood becomes |
| `apps/mobile/src/components/MoodScreens.tsx` | The Moods tab (Inspiration Gallery), `mood/create`, `mood/result` |
| `apps/mobile/src/components/MoodWho.tsx` | `mood/who`: "Who's coming?" before the request is typed in |
| `apps/api/app/memory/moods.py` | `GET / POST / PUT / DELETE /api/me/moods` (PUT renames a mood or changes its pictures), table `moods` (migration `0009_moods`) |

### The moonshot: ranking venues by ambiance

[`apps/moonshot_mood_board`](apps/moonshot_mood_board/README.md) is a separate experiment that goes further: it scores venues by **ambiance** from their Google Places photos. A board becomes a "vibe profile" over 35 dimensions (12 atmosphere, 17 decor, 6 occasion) using Gemini image and text embeddings (768 dims, one shared space), and venues would be ranked against it as one more factor next to rating, diet, cuisine and budget. Venue photos are fetched live, embedded in memory and discarded; only Place IDs are stored. The evaluation and integration status are in [Results](#18-results); the venue side is not wired into SeatAll yet. The events table already uses the same embedding model so the two can meet later.

---

## 12. Booking service

`apps/fake_booking` is a standalone FastAPI application on **port 8090** that behaves like a small external reservation platform (it stands in for something like OpenTable). **All availability, holds and confirmations are demos. No reservation is made with a restaurant**, and every venue, hold and reservation response carries `"booking_mode": "demo"`.

What it supports:

- Registration of normalized Google Places results, keyed by `place_id`, with a stable Place ID to provider venue ID mapping. It starts with no venues.
- Fourteen days of simulated slots per registered restaurant, topped up on every registration; repeated registration keeps existing inventory and bookings.
- Availability filtered by venue, date and party size, in venue-local dates and time zones; past slots are excluded.
- Five-minute capacity holds, with lazy expiry that gives capacity back exactly once.
- Capacity updates inside row-locked Postgres transactions, safe across several processes.
- Idempotency keys for hold and confirmation requests, and reservation confirmation codes.
- Reservation lookup, filtering and cancellation, with a simulated $20 late-cancellation fee at expensive venues.
- Development state summary and reset endpoints, and interactive OpenAPI docs.

All state lives in its own schema (`booking`) with its own database role and migrations; SeatAll only talks to it over HTTP with a service key. If a venue cancels (the demo button, `SEATALL_DEMO_TOOLS=true`), SeatAll notices on its side (`booking_sync.py`), puts the plan back to planning, tells the group and offers another table. Data model: [`docs/BOOKING_SERVICE_DATA_MODEL.md`](docs/BOOKING_SERVICE_DATA_MODEL.md).

---

## 13. The application

<img src="docs/images/screenshot-group-chat.png" width="300" align="left" alt="Group chat with @SeatAll">

**Group chat.** Friends chat live; mentioning `@SeatAll` (or a plain request the speak gate catches) starts or continues a plan, and venue cards with a Vote button appear inline.

<br clear="all">

<img src="docs/images/screenshot-plan-detail.png" width="300" align="left" alt="Plan detail screen">

**Plan detail.** Who is coming, answers ("Are you in?" card, "Your answer · Change"), options with votes, the time, Suggest a change, and for the organizer **Book**, **Cancel booking** and Change the time.

<br clear="all">

<img src="docs/images/screenshot-booking-confirm.png" width="300" align="left" alt="Booking confirmation summary">

**Booking confirmation.** The organizer sees exactly what will be booked and any fee before the booking runs.

<br clear="all">

<img src="docs/images/screenshot-home.png" width="300" align="left" alt="Home screen">

**Home.** Upcoming plans, invitations that need an answer, events picked for your groups, and "SeatAll noticed" when a group has gone quiet.

<br clear="all">

<img src="docs/images/screenshot-my-plans.png" width="300" align="left" alt="My Plans tab">

**My Plans.** Invitations (Accept / Decline), upcoming plans, drafts and plans you can't make.

<br clear="all">

<img src="docs/images/screenshot-events.png" width="300" align="left" alt="Event cards">

**Events.** Cards with date, venue, price, source and a % match from the group's availability; **Get tickets** links out.

<br clear="all">

<img src="docs/images/screenshot-mood-board.png" width="300" align="left" alt="Mood board">

**Mood boards.** Pick 5 to 12 pictures, add a few words, choose who's coming, and the request is typed in for you.

<br clear="all">

<img src="docs/images/screenshot-onboarding.png" width="300" align="left" alt="Onboarding and profile">

**Onboarding and profile.** Dietary needs, cuisines, activities you love, budget, usual times, "prefer not to say" for any field, calendar connection, and a view of what SeatAll remembers (with delete).

<br clear="all">

<img src="docs/images/screenshot-friends-groups.png" width="300" align="left" alt="Friends and groups">

**Friends and groups.** Add friends by handle, create groups, set the group's usual rhythm, hand on the admin role.

<br clear="all">

---

## 14. Data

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

### Evaluation sets

| File | Size | Labels |
|---|---|---|
| `apps/api/evals/routing_cases.jsonl` | 126 messages | What / Where / Occasion (a list means any answer is right) |
| `apps/api/evals/yes_cases.jsonl` | 63 replies | The summary shown, the reply, yes or not (some tagged `held_out`) |
| `apps/api/evals/scenarios/*.yaml` | 47 scenarios | Setup, chat turns and checkable expectations (never exact wording) |
| `apps/moonshot_mood_board/eval/` | Round 1: 20 venues × 3 boards; round 2: 40 venues × 5 boards | 1–5 human fit scores from 3–4 raters, plus hard-negative pairs |

---

## 15. Memory and your data

- **The group sees summaries, never one person's details.** SeatAll says "one vegetarian, budget $$", not who. One person's profile is never quoted to the group, and every tool result passes the privacy filter before the model sees it.
- **What someone says about a friend never changes the friend's profile.** "Jen hates mushrooms" applies to that plan only.
- **Your profile changes only when you say so.** Something clear and lasting ("I'm vegetarian") is saved. Something vague ("I'm trying to eat less meat") becomes a "Save to profile?" suggestion you accept or dismiss.
- **"Prefer not to say" is respected.** A declined field is never asked about again, and consolidation drops any note that touches it.
- **Short-term memory:** one checkpoint thread per plan; the last 24 messages are shown; plan facts come from tables on every step.
- **Long-term memory:** preferences with where each value came from, group norms and rhythm, and semantic notes in pgvector. After a plan completes, Gemini proposes memories and code filters them.
- **Calendars.** SeatAll asks Google only for free/busy, never titles or details, and busy times are not stored. Your calendar token is stored encrypted (Cloud KMS in production, a local Fernet key in development). You choose which calendars count and can disconnect at any time.
- **You can see what SeatAll remembers about you and delete its notes.**
- **Booking is guarded.** Only the organizer can book, you confirm explicitly, and cancellation fees are shown before you agree.

Details: [`docs/MEMORY.md`](docs/MEMORY.md).

---

## 16. What was hard

**Keeping the agent honest about money and other people.** A chat model will happily say "booked!" because that is what the conversation wants. So the dangerous actions are guarded in code, not in the prompt: booking, cancelling, moving or handing over a plan all go through a stored pending action that only a clear yes from the right person completes. The agent can describe the summary, but it can't skip it.

**Group privacy.** The group has to see what it needs to plan ("one vegetarian, budget $$") without learning who it is. Calendars give us free or busy and nothing else. The availability match on an event is a count, never a name. What someone says about a friend applies to that plan only and never changes the friend's profile.

**One memory per plan.** A chat can hold several plans, and a single memory for the whole chat would mix them up. So every plan gets its own thread, and the plan's facts are re-read from the database on every step instead of being remembered from the conversation.

**Two clocks.** "Tomorrow" means the user's calendar. "7pm" means the restaurant's clock. A person planning a Chicago dinner from another time zone breaks any code that mixes them up, so the server owns both and the model can't override either.

**When the restaurant cancels.** The booking service is a separate system, so SeatAll has to notice a cancellation on its own side, put the plan back to planning, tell the group, and offer another table.

**The same event from three places.** A show can appear on SeatGeek, on Choose Chicago and in an X post, with slightly different titles and times. Matching on day, place and title merges those, but two listings from one source are never merged, so a matinee and an evening show stay what they are.

---

## 17. Evaluation methodology

- **Classifier evals** run the labelled sets through real Jev three times each to measure accuracy and stability.
- **Agent scenarios** are short scripted chats played through real Gemini against the test database; Jev answers, venues, weather and the booking service are recorded in the scenario so runs are repeatable. Group messages go through `app/chat/dispatch.py`, the same function the chat API calls.
- **`make eval-validate`** checks every scenario file without any model or database (it also runs in the test suite).

| Eval | Metric | Why |
|---|---|---|
| Routing | Accuracy per question, stability across repeats, calibration, median latency, restaurant-level accuracy | Routing changes the prompt and the bound tools |
| Yes check | False yeses and missed yeses per threshold, per path (rules, hard no, Jev) | A false yes could book without consent |
| Scenarios | Pass count with routing off / shadow / on | End-to-end behaviour, including guards |
| Token usage | Model calls, input / cached / output / thinking tokens per run (`point = usage`) | Cost of routing on vs off (`scripts/usage_report.py`) |
| Mood board | Spearman vs mean human score, precision@5, NDCG, hard-negative accuracy, rater agreement | Agreement with people, and how noisy the human truth is |

**Production decision logging.** `app/agents/decisions.py` writes an `activity_events` row (`type = agent_decision`) and a LangSmith run for every decision point: `gate`, `offer`, `routing`, `yes_gate`, `scout`, `weather`, `booking_guard`, `reply_classifier`, `usage`. Logging is best effort and never breaks a turn.

---

## 18. Results

### Outing routing (real Jev, 126 cases × 3 repeats)

| Question | Accuracy |
|---|---|
| What | 99.2% |
| Where | 100% |
| Occasion | 99.2% |
| Restaurant level | 100% |
| Median latency | 89 ms |

With routing on, the scenario suite passed **63 of 63**; with routing off, **62 of 63**. Gemini input tokens were about 3% lower with routing on. A live A/B per model call measured −23% tokens for plans at home, −11 to −13% out of the house, +3–4% for food and +7–8% when unsure.

![Routing token usage chart](docs/images/chart-routing-tokens.png)
<!-- PLACEHOLDER: tokens per model call by outing type, routing on vs off. -->

### Speak gate (live check, 14 messages)

Friends talking to each other scored at most 0.37; requests meant for SeatAll scored at least 0.70, either side of the 0.6 threshold.

### Yes check (real Jev, 63 replies × 3 repeats)

No false yes and no missed yes at the 0.85 threshold.

### Mood board moonshot (round 2: 40 venues × 5 boards, 4 raters, 5 photos per venue)

| Board | Rater agreement | `profile_match` | `direct_cosine` | `centered_cosine` |
|---|---|---|---|---|
| romantic | 0.65 | 0.57 | 0.64 | **0.75** |
| nightlife | 0.65 | 0.68 | 0.57 | 0.68 |
| casual | 0.47 | 0.70 | 0.29 | 0.66 |
| upscale | 0.86 | 0.81 | 0.84 | 0.83 |
| outdoor | 0.75 | 0.48 | 0.71 | **0.77** |
| **mean** | 0.68 | 0.65 | 0.61 | **0.74** |

On the held-out venues, centered cosine with 5 photos raised mean Spearman from 0.51–0.54 to 0.76. A fixed reference beat pool centering at every pool size (0.65 / 0.68 / 0.70 for pools of 5 / 8 / 12).

![Mood board results chart](docs/images/chart-mood-board.png)
<!-- PLACEHOLDER: Spearman per board for the three scoring methods, with rater agreement as a reference line. -->

| Board text | Mean Spearman, all 40 venues |
|---|---|
| Full sentence, 60% images / 40% text (chosen) | **0.74** |
| Short keywords, 60/40 | 0.72 |
| Images only | 0.67 |
| Text only | 0.65 |
| The wrong board's sentence (control) | 0.26 |

### What is not yet measured

- Real users outside the team, and real group chats.
- Bookings with a real reservation provider.
- Jev's cost per call against the Gemini tokens routing saves.
- Mood-board ambiance ranking inside the live app.

---

## 19. What the results support

### Supported claims

- The confirmation gate and organizer checks prevent unconfirmed bookings in every tested scenario.
- A small classifier can route outings accurately and fast enough to shape the prompt without adding noticeable latency.
- The rules-then-classifier yes check made no false yes on the labelled set.
- Photo embeddings with a fixed reference can rank venues by ambiance about as well as people agree with each other.

### Claims not supported yet

- That SeatAll reduces planning time for real groups.
- That routing lowers cost overall (it is roughly token-neutral when most plans are food).
- That ambiance scores improve real recommendations inside the app.

### Practical interpretation

> Let the model talk and choose the next step, and let code decide what is allowed. The guarded-tool design made the agent safe to test end to end; the classifiers made narrow decisions cheap and measurable.

---

## 20. Repository structure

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

---

## 21. Run it yourself

**1. Install:** Docker Desktop, Python 3.12 (`brew install python@3.12`), Node 22.13 or newer for the web app (`brew install node@22`), and the Google Cloud CLI (`brew install --cask google-cloud-sdk`).

**2. Log in to Google for Gemini.** Each person does this themselves:

```bash
gcloud auth application-default login
gcloud auth application-default set-quota-project <GCP_PROJECT_ID>
```

**3. Build and fill the local database** from the repo root:

```bash
git clone [REPO_URL]
cd seatall_poc
make setup      # Python venv and requirements; also creates apps/api/.env and the accounts file if they're missing
make db-up      # local Postgres 16 + pgvector in Docker, waits until healthy
make migrate    # SeatAll tables, agent memory, the booking schema, the events schema
make seed       # 12 test people and 4 groups, empty chats (safe to re-run)
make test       # booking service tests, then the API tests: everything should pass
```

To get some events to look at:

```bash
make ingest SOURCE=seatgeek
make ingest SOURCE=choose_chicago     # takes a few minutes: it waits 20 seconds between requests, on purpose
make embed                            # lets mood requests match events by meaning
# or, with no API calls at all:
make seed-events
```

**4. Add your private values.** They are not in git, on purpose:

| File | What it holds | How you get it |
|---|---|---|
| `apps/api/.env` | Keys and settings (see Configuration). `make setup` creates it from `.env.example` | Ask the team lead for the real values over a private channel, never by email, chat or git |
| `apps/api/seed/accounts.local.json` | Which Google account belongs to each test person. `make accounts` creates it from the example | Leave it as it is to use the shared test accounts, or edit it to use your own |
| `apps/api/.local_encryption_key` | Local key for encrypting calendar tokens | Created on first use; belongs to your machine only |

Everyone's database gets the same people and groups with the same ids (derived from the handle), so teammates see consistent data. Plans, votes and notes you create stay on your machine. After pulling new code, run `make migrate` again.

**5. Run it** in three terminals:

```bash
make api        # API on http://localhost:8080 (restarts itself when you edit code)
make booking    # booking service on http://localhost:8090
make web        # web app on http://localhost:19006
```

Optional: `make triggers` for nudges, `make webhook` for Muse. `make status` shows what is running. For a demo machine, `make demo` does the setup in one go. Then open the web app, sign in with a teammate's email and the shared `SEATALL_PASSWORD` (set it in `apps/api/.env` first, then `make seed`), and try:

```text
@SeatAll plan dinner for the three of us next Saturday at 7pm, Italian
```

Open a second browser as someone else to see the group side. The seeded groups are Wine Thursday, SeatAll Team, Veg Friends and Booking UI Test.

---

## 22. Commands

| Command | What it does |
|---|---|
| `make help` | List every command |
| `make test` | The booking service tests, then the API tests |
| `make test-db`, `make test-booking`, `make test-events` | Only the API's database tests, the booking service's, or the events service's (they use the `seatall_test` database, which is wiped) |
| `make migrate` | Apply migrations for every service and create the memory tables |
| `make seed`, `make fresh` | Load the 12 people and 4 demo groups (`ARGS=--all-groups` loads the 17 scenario groups the tests use) / rebuild the local schema from scratch and seed it |
| `make reset-demo` | Delete all local plans, chats and groups and reload the 4 groups. Keeps people, preferences and calendars (asks first) |
| `make demo` | Get a machine ready for a demo: database up, migrated, demo groups reset (asks first), demo events loaded. Then start the API, booking service and web app |
| `make seed-events` | About 24 made-up demo events dated from today, local only, no API calls |
| `make e2e` | Browser end-to-end tests (Playwright) against the running API and web app. They create and remove their own "E2E …" data |
| `make ingest SOURCE=…`, `make compile`, `make embed` | Fetch one events source, rebuild the events table from what is stored (free), give events their vectors |
| `make mood Q="cozy date night"` | Try a mood on the stored events (`ARGS=--all` runs the eight starter moods) |
| `make webhook` | Start the Muse webhook on port 8097 (expose it with ngrok; `cd apps/events && python -m scripts.muse_show_urls <ngrok url>` prints each person's URL) |
| `make triggers` | Event-driven nudges, a pass every 30 seconds (`ARGS=once`; `ARGS="once --advance-hours 25"` to fast-forward) |
| `make eval-validate` | Check every agent scenario file (no Gemini, no Jev, no database) |
| `make eval-scenarios` | Play the agent scenarios through real Gemini on the test database (`ONLY=…`, `REPEATS=n`, `ROUTING=off/shadow/on`) |
| `make eval-routing`, `make eval-yes` | Measure outing routing and the booking yes check against their labeled sets, with real Jev |
| `make psql`, `make psql-events` | Open a SQL shell on the database / on the events schema |
| `make db-reset` | Delete all local data and start fresh (asks first) |

---

## 23. Configuration

Names only. The values come from the team lead, and `.env.example` has defaults and comments. The settings are in `apps/api/.env`.

| Setting | Purpose |
|---|---|
| `DATABASE_URL`, `TEST_DATABASE_URL` | The local development and test databases |
| `GCP_PROJECT_ID`, `GCP_LOCATION`, `GEMINI_MODEL` | Gemini on Vertex AI (also used for embeddings); default model `gemini-2.5-flash` |
| `SEATALL_LLM_TIMEOUT_SECONDS`, `SEATALL_LLM_RETRIES` | Give up on a Gemini call after 60 s, retry twice |
| `GOOGLE_PLACES_API_KEY` | Restaurant search |
| `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` | Connecting Google Calendar |
| `BOOKING_PROVIDER_URL`, `BOOKING_PROVIDER_KEY` | Where the booking service runs (default `http://localhost:8090`) and the service key it requires (empty locally) |
| `EVENTS_READER_DATABASE_URL` | The read-only database role the agent uses for events (the local default works) |
| `SEATALL_DEMO_TOOLS` | `true` lets the demo button make a restaurant cancel a booking |
| `SEATALL_MAX_TOOL_CALLS`, `SEATALL_CONTEXT_MESSAGES` | Limits per agent run: tool calls (8), and recent messages shown to the model (24) |
| `SEATALL_SCOUT_CANDIDATES` | How many top places Venue Scout checks for a table (5) |
| `SEATALL_KMS_KEY`, `SEATALL_ENV` | Production only: encrypt calendar tokens with Cloud KMS; `prod` refuses the local key |
| `LANGSMITH_*` | Optional agent tracing |
| `JEV_API`, `SEATALL_JEV_MODEL` | The Jev key and model (`jev-1.13.0`). Without a key, every Jev feature falls back to the rules |
| `SEATALL_ROUTING`, `SEATALL_ROUTING_THRESHOLD`, `SEATALL_ROUTING_SPECIFIC` | Outing routing: `on` (default), `shadow` (label and log only) or `off`; thresholds 0.6 and 0.85 |
| `SEATALL_GATE`, `SEATALL_GATE_THRESHOLD` | The speak gate for untagged messages (`off` to disable; 0.6) |
| `SEATALL_YES_GATE`, `SEATALL_YES_THRESHOLD` | The Jev yes check for guarded actions (`off` = rules only; 0.85) |
| `SEATALL_OFFER`, `SEATALL_OFFER_THRESHOLD` | The once-a-week plan offer (`off` to disable; 0.7) |
| `SEATALL_REPLY_CLASSIFIER` | Shadow reply classifier: `off` (default), `regex` or `jev` |
| `SEATALL_TRIGGER_*`, `SEATALL_NWS_USER_AGENT`, `SEATALL_WEATHER_CACHE_MINUTES` | Nudge timing and limits, and the weather service |

The booking service has its own settings in `apps/fake_booking/.env.example`. The events service has its own in `apps/events/.env.example`: `SEATGEEK_CLIENT_ID`, `XAI_API_KEY` and `XAI_MODEL` (Grok), `GROK_SPEND_CAP_USD`, `GROK_COOLDOWN_SECONDS`, `GROK_HANDLES` (the trusted X accounts), `GROK_TOOLS`, `EVENTS_SCOPE`, `EVENTS_RADIUS_MILES`, `EVENTS_MIN_DAYS_AHEAD`, `EVENTS_SECRETS`, and `LUMA_MCP_URL`, `LUMA_CLIENT_METADATA_URL`, `LUMA_CALLBACK_PORT`. Locally the defaults are enough for everything except the paid and signed-in sources.

**Never commit** `.env`, `accounts.local.json` or the key file (they are git-ignored), and never put a real email address in a committed file, test, doc or commit message.

---

## 24. Example conversation

*An illustration of the flow, not a recorded transcript.*

### 1. Start a plan

```text
Anu:     @SeatAll dinner for the three of us next Saturday at 7, somewhere Italian in River North
SeatAll: [venue cards: three places with a table near 7 PM, each with a match score and a Vote button]
```

SeatAll resolves the group, merges preferences in aggregate, checks availability, and scouts venues that can actually seat three.

### 2. Vote and answer

```text
Beste:   [taps I'm in, votes for the first place]
Minhae:  Can't make it Saturday, can we do Sunday?
```

Minhae's message becomes a suggestion for the organizer, not a decline.

### 3. Book with confirmation

```text
Anu:     @SeatAll book the top pick
SeatAll: Here's what I'll book: <venue>, Sat 7:00 PM, 3 people. Heads up: 1 person hasn't answered. Reply yes to confirm.
Anu:     perfect, let's do it
SeatAll: Booked. Confirmation code <code>.
```

The first message only creates a proposal. The booking runs on Anu's next message, after the plain-yes rules (or Jev) accept it.

### 4. A non-organizer tries to book

```text
Beste:   @SeatAll book it
SeatAll: [refuses: only the organizer can book this plan]
```

The refusal comes from code in `book_reservation`, not from the prompt.

---

## 25. Testing

```bash
make test             # booking service, then API tests (needs make db-up)
make test-db          # API database tests only
make test-booking     # booking service only
make test-events      # events service only
make e2e              # Playwright; start make api, make booking and make web first
make eval-validate    # every scenario file, no model or database
make eval-scenarios   # scenarios through real Gemini
make eval-routing     # routing accuracy with real Jev
make eval-yes         # yes-check accuracy with real Jev
```

- **Automated tests.** 971 test functions (55 of them parametrized into several cases each) across the API, the booking service and the events service. Many run against a real Postgres database instead of mocks. Tests never call Jev (`SEATALL_GATE=off` in `tests/conftest.py`).
- **Agent scenarios.** 47 scripted conversations played through real Gemini, to catch the agent doing something it shouldn't.
- **People.** A written acceptance plan ([`docs/QA_TEST_PLAN.md`](docs/QA_TEST_PLAN.md)) with a "3 Girls" happy path and three more scenarios, run by two people in two browsers. For the events, [`docs/events/TESTING.md`](docs/events/TESTING.md) is a checklist for teammates.

---

## 26. Limitations

1. **Cost per turn.** A turn makes 4–7 LLM calls; latency and cost are real.
2. **Less predictable step order.** ReAct lets the model choose the order; guards keep it safe, not deterministic.
3. **Demo booking only.** No real reservation is ever made.
4. **Simple login only.** Five people sign in with an email and one shared password (no Google sign-in, no sign-up); the API still accepts `user_id` in the URL outside production until every route reads the session cookie (S12b).
5. **Local only.** Cloud SQL and Cloud Run deployment are designed but not built.
6. **Chicago only** for the pilot.
7. **Tables checked late for named venues.** `scout_venues` checks new suggestions first, but a venue the user names is checked only after it is picked.
8. **Jev dependency.** Without `JEV_API`, SeatAll falls back to tag-only answering and rule-only yeses.
9. **Jev cost not weighed** against the tokens it saves.
10. **Calendar testing mode.** Google connections expire after 7 days.
11. **Small, team-labelled evaluation sets.** 126 routing cases, 63 yes cases, 47 scenarios; mood-board differences under about 0.2 Spearman are noise.
12. **Event data stays local.** Source terms are not cleared for storing it in the cloud; Grok runs by hand.
13. **Ambiance ranking not integrated.** The moonshot scoring is not wired into the app.
14. **Alerts are polled** every 8 seconds; live push is not built.
15. **No guest invites yet.** Invite links for people without an account are planned.

---

## 27. How we work

The full working agreement is in [`docs/ROLLOUT_PLAN.md`](docs/ROLLOUT_PLAN.md). In short:

- Plan before code. Small steps, one rollout step at a time.
- Tests pass first, then review. Show the diff and the results, and wait for an explicit "approved, commit".
- Never push or touch GCP (Cloud SQL, Cloud Run, secrets, IAM) without separate, explicit approval.
- Conventional Commits with a scope (`feat(api): …`), a body that explains why, ending in `Plan step: S<n>`. No merge commits: rebase unpushed work onto `origin/master`.
- Update the docs in the same commit when a decision or the schema changes.

---

## 28. Docs

Start at [`docs/README.md`](docs/README.md). The ones you'll use most:

| Doc | Read it for |
|---|---|
| [`ARCHITECTURE.md`](docs/ARCHITECTURE.md) | How the system fits together, and the decision log |
| [`DATA_MODEL.md`](docs/DATA_MODEL.md) | Every table and column (source of truth for the schema) |
| [`MEMORY.md`](docs/MEMORY.md) | What SeatAll remembers, for how long, and the privacy rules |
| [`AGENT_DESIGN.md`](docs/AGENT_DESIGN.md) | How the agent and its guarded tools work |
| [`AGENT_DESIGN_AUDIT.md`](docs/AGENT_DESIGN_AUDIT.md), [`AGENT_FIX_PLAN.md`](docs/AGENT_FIX_PLAN.md) | The agent design audit (routing, Jev, prompts) and the fixes that followed |
| [`BOOKING_SERVICE_DATA_MODEL.md`](docs/BOOKING_SERVICE_DATA_MODEL.md) | The booking service's schema |
| [`ROLLOUT_PLAN.md`](docs/ROLLOUT_PLAN.md) | The build plan and what is done |
| [`QA_TEST_PLAN.md`](docs/QA_TEST_PLAN.md) | Acceptance scenarios and the results log |
| [`events/`](docs/events/README.md) | The events service: design, build plan, testing checklist |
| [`apps/moonshot_mood_board/`](apps/moonshot_mood_board/README.md) | The ambiance-scoring experiment behind mood boards |
| [`apps/api/evals/`](apps/api/evals/README.md) | The evaluation sets and scenario format |

---

## 29. Troubleshooting

<details>
<summary>Common problems and fixes</summary>

| Symptom | Fix |
|---|---|
| `docker: command not found` | Open Docker Desktop, or fix your PATH |
| `make db-up` says the container name is already in use | The database is probably already running. Don't remove the container. A renamed project folder changes the Docker Compose project name; set `COMPOSE_PROJECT_NAME=<the old name>` in a git-ignored `.env` at the repo root |
| Gemini says `DefaultCredentialsError` | Run the two `gcloud auth application-default` commands above |
| `gcloud: command not found` after installing | Open a new terminal tab |
| `make web` prints a warning about Node | The web app needs Node 22.13 or newer (Expo SDK 58). Install it with `brew install node@22` |
| `make web` fails on install after a `git pull` | Delete `apps/mobile/node_modules` and run `make web` again |
| The web app shows old screens after you change code | Stop `make web`, start it again, and hard-refresh the browser |
| Calendar connect says "Access blocked" | Your Google account must be listed under Test users in the Google Cloud console, and the app's scopes under Data Access |
| Calendar was connected last week and now asks to reconnect | Expected: in Google's testing mode, connections expire after 7 days |
| New tables or screens missing after `git pull` | Run `make migrate`, and restart `make api` |
| The API stops answering after you edit code | Stop the old process and start it again: `kill -9 $(lsof -ti :8080 -sTCP:LISTEN)`, then `make api` |
| "The booking system didn't respond" | `make booking` isn't running, or `make migrate` hasn't been run |
| Event cards say "availability unknown" | Nobody in the plan has a calendar, entered times or usual times yet. Add usual times on the Profile |
| SeatAll ignores untagged messages | `JEV_API` is missing or `SEATALL_GATE=off`: it answers only when tagged |
| Tests fail with "database not reachable" | Run `make db-up` |

</details>

---

## 30. Conclusion

- **RQ1, guarded agent.** Putting every risky rule in tool code, plus a two-step confirmation gate, kept the agent from booking, cancelling or rescheduling without the right person's clear yes in every tested scenario.
- **RQ2, routing.** One classifier call labels the outing with about 99% accuracy at a median of 89 ms, enough to choose prompt sections and drop tools that cannot apply.
- **RQ3, yes check.** Hard rules first, then a classifier only for unclear replies, gave no false yes and no missed yes on the labelled set.
- **RQ4, ambiance.** Centering photo embeddings on a fixed reference ranks venues by ambiance about as well as people agree with each other (0.74 vs 0.68 mean Spearman).

What the evaluation itself taught us: checkable expectations beat exact-wording tests for an LLM agent, recorded classifier answers make scenarios repeatable, and logging every decision made it possible to compare routing modes on real token counts.

Overall: a single LLM agent can run a messy, multi-person workflow if the model decides what to say and code decides what is allowed.

---

## 31. Data, licensing, and responsible use

- **Google Places** data and photos are fetched live, shown with attribution, and not stored beyond what a plan option needs; the mood-board experiment stores Place IDs only and discards photos after scoring.
- **Events** belong to their sources; SeatAll links to the event's own page and never buys tickets. Event data stays on local machines until each source's terms allow more.
- **Mood pictures** are from Unsplash under the Unsplash License, listed in `apps/mobile/assets/moods/CREDITS.md`; they are inspiration, never photos of real venues.
- **Weather** comes from the National Weather Service.
- **Calendar** access is free/busy only; tokens are encrypted.
- **Preferences** are shared with the group only in aggregate; people can view and delete what SeatAll remembers.

---

## 32. Team, acknowledgements, and citation

| Name | Role |
|---|---|
| [TEAM MEMBER] | [ROLE] |
| [TEAM MEMBER] | [ROLE] |
| [TEAM MEMBER] | [ROLE] |
| [TEAM MEMBER] | [ROLE] |

Built as a capstone project at the University of Chicago. Advisor: [ADVISOR NAME].

Built with [LangGraph](https://langchain-ai.github.io/langgraph/), [Gemini on Vertex AI](https://cloud.google.com/vertex-ai), [Jev by TypeSafe AI](#9-jev-the-small-fast-decisions), [FastAPI](https://fastapi.tiangolo.com/), [Expo](https://expo.dev/), [PostgreSQL](https://www.postgresql.org/) and [pgvector](https://github.com/pgvector/pgvector).

```bibtex
@misc{seatall2026,
  title  = {SeatAll: A Guarded Agentic Planner for Group Outings},
  author = {[AUTHORS]},
  year   = {2026},
  note   = {University of Chicago capstone project},
  url    = {[REPO_URL]}
}
```

---

## License

[LICENSE: no license file is in the repository yet. Add one (for example MIT) and link it here.]
