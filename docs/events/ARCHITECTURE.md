# Events: the design in one page

Status (2026-10-29): **the ingest service is built and tested locally (branch `events`, `apps/events`); the `search_events` tool and chat cards are the next branch; nothing is deployed.** Detail: [`DESIGN.md`](./DESIGN.md) · build status: [`EVENTS_IMPLEMENTATION_PLAN.md`](./EVENTS_IMPLEMENTATION_PLAN.md) section 7 · evidence: [`SPIKE.md`](./SPIKE.md). The full system picture (with icons) is [`../diagrams/seatall-architecture.png`](../diagrams/seatall-architecture.png).

## The idea

SeatAll finds **restaurants**. We add **things to do** (music, free events, get-togethers, festivals, food events). A separate **ingest job** fills one **events table** from five sources; the ReAct agent's **`search_events` tool** reads that table (filters first, then meaning for moods). Nothing is fetched at question time, and there is no second agent and no A2A.

## Big picture

```mermaid
flowchart LR
    U["Friends in the group chat"] -->|"@SeatAll what's on Saturday?"| API
    subgraph SeatAll["SeatAll (what we have)"]
        API["API + ReAct agent (Gemini)"]
        BK["Booking service :8090"]
        API -->|HTTP| BK
    end
    subgraph Events["schema 'events' (same Postgres)"]
        LAND[("per-source tables")] --> COMP["compile: scope, fold, dedupe, merge"]
        COMP --> EV[("seatall_events + embeddings")]
    end
    SG["SeatGeek"] & CC["Choose Chicago"] & GK["Grok: X posts"] & LU["Luma"] --> LAND
    MU["Muse"] -->|webhook| LAND
    API -->|"search_events tool, read-only role events_reader"| EV
```

## One conversation

```mermaid
sequenceDiagram
    participant F as Friends
    participant S as ReAct agent
    participant D as seatall_events
    F->>S: "@SeatAll something cozy and free on Saturday?"
    S->>F: "Near where?" (only if the area or day is missing)
    F->>S: "Near the Loop"
    S->>D: search_events(window, area, free, mood) as events_reader
    D->>S: Top matches with sources (filters, then meaning)
    S->>F: Reply and event cards with Vote and Get tickets
```

## Retrieval

```
hard filters (SQL: date, distance, free, category, confidence)
  -> up to 200 candidates (the closest in meaning first when there is a mood)
  -> score: meaning or keywords + soon + distance + confidence + free
  -> diversity pick, top 6 with sources
```

## Key choices

| Choice | Why |
|---|---|
| Per-source tables plus one compiled table | Each source keeps its own fields and raw JSON, so the compile can be re-run for free (Grok costs about $1 a call); the app reads one table |
| Dedupe across sources on day, place and title | The same show listed by SeatGeek and Choose Chicago is one event; two listings of one source are never merged by similarity |
| Postgres + pgvector, not Pinecone | Events are mostly structured; a few thousand rows; pgvector already runs; one store, no sync |
| The app reads the table through a read-only role (`events_reader`) | No search service to run or secure; the role sees `seatall_events` and nothing else |
| No A2A events agent | A pipeline plus a database search; an agent adds nothing a tool call does not give |
| Store first, no live calls at question time | Questions are fast, free and exact for date, place and free |
| Embeddings with the mood board's model | Text and images share one space, so a user's mood board can find events (and restaurants) |
| Generation stays in the ReAct agent | The tool returns data; cards are built from tool data, so the agent cannot invent events |
| Do312 not used in code | Blocks automated access; terms unknown |
| Choose Chicago needs permission; SeatGeek storage terms unread | Data stays local until settled |

## Safety rules

- Nothing personal leaves SeatAll: the search carries aggregates only.
- Source text is untrusted: https links only, fields capped, never fed back to a model as instructions. X-only events are shown as unconfirmed; Muse events are corroborated (shown without the caution, official once a listing agrees).
- Events table unreachable: the tool says unavailable and the agent carries on with restaurants.
- Rate limits and a daily spend cap for Grok. Keys come from Secret Manager (or `apps/events/.env`, git-ignored). Nothing is deployed; GCP is untouched.

## Not in this plan

In-app ticket booking, A2A, conferences, proactive nudges, a scheduler, deployment (see DESIGN.md section 10), merging the mood-board scoring into events.
