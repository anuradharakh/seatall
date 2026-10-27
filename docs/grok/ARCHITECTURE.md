# Events: the design in one page

Status: **design agreed, ingest + storage + retrieval built, `search_events` tool and chat cards not built yet.** Detail: [`DESIGN.md`](./DESIGN.md) · checklist: [`STEPS.md`](./STEPS.md) · evidence: [`SPIKE.md`](./SPIKE.md). The full system picture (with icons) is the architecture overview shown in chat; this page is the events part.

## The idea

SeatAll finds **restaurants**. We add **things to do** (music, festivals, free events, food events). A separate **ingest job** fills an **events table** from several sources; the ReAct agent has a **`search_events` tool** that searches that table (filters first, then ranking) and returns votable events with a **Get tickets** link. **No second agent and no A2A** (decided 2026-10-19): the ingest is a pipeline, the search is a database query behind an ordinary tool.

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
    subgraph New["Events service (schema 'events')"]
        SRCH["GET /v1/events/search"] --> RET["retrieval module"]
        RET --> EV[("events + embeddings")]
        ING["ingest job"] --> EV
    end
    API -->|"search_events tool (HTTP)"| SRCH
    CC["Choose Chicago API"] --> ING
    SG["SeatGeek API"] --> ING
    GK["Grok: x_search"] --> ING
```

## One conversation

```mermaid
sequenceDiagram
    participant F as Friends
    participant S as ReAct agent
    participant E as Events service
    participant D as events table
    F->>S: "@SeatAll anything free on Saturday?"
    S->>F: "Near where?" (only if the area or day is missing)
    F->>S: "Near the Loop"
    S->>E: search_events(window, area, free, keywords)
    E->>D: Filter (date, place, free) then rank
    D->>E: Top matches with sources
    E->>S: Up to 6 events
    S->>F: Reply and event cards with Vote and Get tickets
```

## Retrieval

```
hard filters (SQL: date, distance, free, category, confidence)
  -> ~200 candidates -> full-text rank now, semantic re-rank (pgvector) when embeddings exist
  -> score: relevance + soon + distance + confidence + free
  -> diversity pick, top 6 with sources
```

## Key choices

| Choice | Why |
|---|---|
| Postgres + pgvector, not Pinecone | Events are mostly structured; a few thousand rows; pgvector already runs for memory; one store, no sync, no new vendor |
| Retrieval as a separate module behind a search endpoint, not inside the ReAct agent | Keeps the agent light (8 tool calls per turn), testable without an LLM, own lifecycle; schema and role stay private to the events service |
| No A2A events agent | The work is a pipeline plus a database search; an agent adds a service, a protocol and a card for nothing a tool call does not give (the A2A spike stays as a record) |
| Store first, no live calls at question time | One or two ingest calls per provider (this month and next) fill the table; questions read only the database: fast, free, exact for date, place and free |
| Generation stays in the ReAct agent | The tool returns data; cards are built from tool data, so the agent cannot invent events |
| Do312 not used in code | Blocks automated access; terms unknown. Manual benchmark only |
| Choose Chicago needs permission | Public feed, but terms forbid copying site content; ask first |

## Safety rules

- The brief carries **aggregates only**. No names or individual preferences leave SeatAll.
- Source text is untrusted: https links only, fields capped, never fed back to a model as instructions. An event from X alone is shown as unconfirmed.
- Events service down or slow: the tool says unavailable and the agent carries on with restaurants.
- Rate limits and caches per source; a spend cap for Grok. Keys come from Secret Manager (or `apps/events/.env`, git-ignored). Nothing is deployed; GCP is untouched.

## Not in this plan

In-app ticket booking, A2A, conferences in the first version, proactive nudges, a scheduler, deployment, merging to `master` before review.
