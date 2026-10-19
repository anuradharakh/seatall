# Events agent: the design in one page

Status: **design agreed, nothing built yet.** Detail: [`DESIGN.md`](./DESIGN.md) · checklist: [`STEPS.md`](./STEPS.md) · evidence: [`SPIKE.md`](./SPIKE.md).

## The idea

SeatAll finds **restaurants**. We add a second agent, the **events agent**, that finds **things to do** (music, festivals, free events, food events). Several sources fill an **events table**; the events agent retrieves from it (filters first, then a semantic re-rank) and answers the ReAct agent over the open **A2A** protocol. The group sees the exchange in the chat, and events become votable options with a **Get tickets** link.

## Big picture

```mermaid
flowchart LR
    U["Friends in the group chat"] -->|"@SeatAll what's on Saturday?"| API
    subgraph SeatAll["SeatAll (what we have)"]
        API["API + ReAct agent (Gemini)"]
        DB[("Postgres")]
        BK["Booking service :8090"]
        API --- DB
        API -->|HTTP| BK
    end
    subgraph New["New: events service :8100 (schema 'events')"]
        AG["A2A agent"] --> RET["retrieval module"]
        RET --> EV[("events + embeddings")]
        ING["ingest job"] --> EV
    end
    API <-->|"A2A: search_events"| AG
    CC["Choose Chicago feed"] --> ING
    SG["SeatGeek API"] --> ING
    GK["Grok: x_search + web_search"] --> ING
```

## One conversation

```mermaid
sequenceDiagram
    participant F as Friends
    participant S as SeatAll agent
    participant C as Events agent (A2A)
    participant D as events table
    F->>S: "@SeatAll anything free on Saturday?"
    S->>F: "Asking the events agent..."
    S->>C: Brief: date window, area, interests, budget, party size
    C->>S: Question: "Near where?" (input-required)
    S->>C: "Near the Loop"
    C->>D: Filter (date, place, free) then semantic re-rank
    D->>C: Top matches with sources
    C->>S: Task completed, events as the result
    S->>F: Exchange card, then event cards with Vote and Get tickets
```

## Retrieval

```
hard filters (SQL: date, distance, free, category, confidence)
  -> ~50 candidates -> semantic re-rank (pgvector) or full-text when there is no embedding
  -> score: relevance + soon + distance + confidence + free
  -> diversity pick, top 6 with sources
```

## Key choices

| Choice | Why |
|---|---|
| Postgres + pgvector, not Pinecone | Events are mostly structured; a few thousand rows; pgvector already runs for memory; one store, no sync, no new vendor |
| Retrieval as a separate module behind the events agent, not inside the ReAct agent | Keeps the agent light (8 tool calls per turn), testable without an LLM, own lifecycle, visible agent-to-agent moment |
| Store first, no live calls at question time | One or two ingest calls per provider (this month and next) fill the table; questions read only the database: fast, free, exact for date, place and free |
| Generation stays in the ReAct agent | The events agent returns data; cards are built from tool data, so the agent cannot invent events |
| Do312 not used in code | Blocks automated access; terms unknown. Manual benchmark only |
| Choose Chicago needs permission | Public feed, but terms forbid copying site content; ask first |

## Safety rules

- The brief carries **aggregates only**. No names or individual preferences leave SeatAll.
- Source text is untrusted: https links only, fields capped, never fed back to a model as instructions. An event from X alone is shown as unconfirmed.
- No events service or no key: the agent says so and carries on with restaurants.
- Rate limits and caches per source; a spend cap for Grok. Keys live in `apps/events/.env` (git-ignored). Nothing is deployed; GCP is untouched.

## Not in this plan

In-app ticket booking, conferences in the first version, proactive nudges, a scheduler, deployment, merging to `master` before review.
