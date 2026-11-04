# Events: the design (five sources, one table, read by the app)

**Status (2026-10-29):** the ingest service is built and tested locally on branch `events` (`apps/events`): five sources, per-source landing tables, one compiled and deduplicated `seatall_events`, embeddings for mood search. **No A2A events agent** (2026-10-19) and **no search endpoint**: the main app reads the table through the read-only role `events_reader` (2026-10-28). The `search_events` tool and chat cards are the next branch; nothing is deployed. Build plan and step status: [`EVENTS_IMPLEMENTATION_PLAN.md`](./EVENTS_IMPLEMENTATION_PLAN.md) section 7. Evidence behind the early choices: [`SPIKE.md`](./SPIKE.md). One-page view: [`ARCHITECTURE.md`](./ARCHITECTURE.md). Sections 1 to 12 below describe the target; where an older sentence differs, this status and section 7 win.

## 1. Goal and the shape of the answer

Friends ask SeatAll "what's on this Saturday, something free near the Loop?". The ReAct agent (Gemini) calls its **`search_events` tool**, which reads a **stored events table** that several sources fill through a separate ingest job. The events come back as votable options with a **Get tickets** link (no in-app booking). There is no second agent and no A2A: the ingest is a data pipeline, and the search is an ordinary tool call against our own database.

Why store instead of searching live (changed from the first plan, and again on 2026-10-19): we have several sources of different quality and legal footing; live Grok calls are slow (20 to 40 s) and cost money per ask; structured retrieval is exact for date, place and "free"; and one table lets us merge, dedupe and rank across sources. **There is no live search at question time.** Each provider is called once or twice (this month and next month), the results are stored, and every question reads only the database. A new call happens only when someone runs the ingest again.

## 1b. Which events we keep (decided 2026-10-19: fun for friends)

SeatAll plans outings, so the table holds **fun things a group of friends would do together**, not every event in the city.

- **Kept:** live music and concerts; comedy and theatre; food and drink events (pop-ups, tastings, chef collabs); festivals and celebrations (holiday markets, parades, light shows, street fests, seasonal events); arts and culture (exhibits, film festivals); sports game days and watch parties. Free and paid.
- **Dropped:** professional events (conferences, summits, symposia, networking, trade shows, career fairs); classes, workshops and tutoring; civic and religious events (town halls, rallies, services); kids-only programs; anything we cannot classify (`other`). In the November test, all 6 conferences were medical, school-board, rail-policy or food-manufacturing events, which is why. Since 2026-11-02 the work-event words also cover founder, investor, VC, operator, executive, alumni, panel, roundtable, startup, pitch, hackathon, user group, coworking, industry dinners (oncology, radiology, wealth, tax), volunteering and "AI" (case-sensitive, so Ai Weiwei stays): most Luma results are meetups for a profession (`docs/events/LUMA_CATEGORY_PLAN.md`).
- **Chicago only, within 30 miles:** an event whose coordinates are more than `EVENTS_RADIUS_MILES` (default 30) from the Loop is dropped, whatever the scope mode; an event with no coordinates cannot be checked and is kept (Grok events often have none, so the first live ingest will show how many). The Grok prompt asks for Chicago and suburbs within about 30 miles and no other city.
- **Tomorrow onwards only** (decided 2026-10-19): an event that is over before tomorrow (Chicago date) is not kept, so nothing past and nothing happening today. A multi-day event still running (a market until Dec 24) stays. Each ingest drops these (`too_soon` in its report) and **deletes** anything stored earlier that has since passed (sources go with it); the default ingest windows start tomorrow; `EVENTS_MIN_DAYS_AHEAD=0` would keep today. Retrieval takes the caller's earliest day (`not_before`) so a stale row is never returned between ingests.
- **Family** events are not kept by default. `EVENTS_SCOPE=friends_family` keeps them; `EVENTS_SCOPE=all` keeps everything (default is `friends`).
- **Enforced twice:** the Grok prompt names what to include and skip, and `app/scope.py` drops out-of-scope events at ingest for every provider (an exclude list on the title and venue, plus the category list), so a model that ignores the prompt cannot put a symposium in the table. Each ingest run reports how many were `out_of_scope`.
- **Known limit:** keyword rules can drop a fun event with an unlucky word in its title (an adults-only "Zoo Brews" is mapped to `family`), so the first live ingest's `out_of_scope` list should be read once and the rules tuned.

## 2. Sources

| Source | Gives | Access | Table / status |
|---|---|---|---|
| SeatGeek | Ticketed concerts, sports, comedy, theatre with exact time, price, link | API `client_id`, one call per kind | `seatgeek_events`. Works. Storage terms not yet read: data stays local |
| Choose Chicago (tourism body) | Festivals, museums, exhibits, library and cultural-centre events, some marked Free; its own description | Tribe Events REST API (never the iCal feed), weekly chunks, 20 s pause | `chicago_events`. Works. Permission email still to send |
| Grok (xAI) | Announcements on X: pop-ups, free things, get-togethers, local shows | `x_search` (X posts only by default), prepaid credit, about $1.1 a call | `grok_events`. Works; the prompt favors free things and get-togethers (E8b); live run of the new prompt pending |
| Luma | Community events, meetups, socials | Alberto's MCP sweep with a one-time browser sign-in as the SeatAll Luma account | `luma_events`. Code and tests done; live run needs the sign-in |
| Muse (Meta's AI agent) | Events SeatAll's Muse account collects | Push: Muse posts to our webhook (`webhook/main.py`, one secret `MUSE_WEBHOOK_TOKEN`) | `muse_events` + `muse_deliveries`. Format v1 (`MUSE_V2_PLAN.md`). `corroborated` |

Do312 stays out of the code (403 to automated requests, terms unknown). Grok Bot (the consumer product) has no API and nothing depends on it.

## 3. Architecture

```mermaid
flowchart LR
    subgraph Sources
      SG[SeatGeek API]
      CC[Choose Chicago API]
      GK[Grok: x_search]
      LU[Luma MCP]
      MU[Muse webhook]
    end
    subgraph Events["events service (schema 'events', role events_app)"]
      LAND[(per-source tables<br/>typed fields + raw JSON)]
      COMP[compile: scope, fold, dedupe, merge]
      EV[("seatall_events<br/>+ embeddings")]
      LAND --> COMP --> EV
    end
    SG & CC & GK & LU --> LAND
    MU --> LAND
    API["SeatAll ReAct agent<br/>search_events tool"] -- "read-only role events_reader" --> EV
```

- **Layers.** Each source's rows are kept as it said them (typed fields plus the raw JSON, with the compiled event they became). The compile is rebuildable from those rows without calling any source, so rule changes cost nothing even for the paid Grok source. `seatall_events` is the only table the app reads.
- **Code** in `apps/events`: `app/sources/` (one module per source), `app/ingest.py` (fetch, land, compile), `app/compile.py`, `app/store.py` (merge and field priority), `app/match.py` (cross-source dedupe), `app/scope.py`, `app/embed.py`, `app/retrieval.py`, `webhook/` (Muse), its own Alembic chain.
- **Reading:** the app connects as `events_reader` (SELECT on `seatall_events` only). The query logic in `app/retrieval.py` is the reference for the main app's `search_events` tool (filters first, then meaning).
- **Generation stays in the ReAct agent.** The tool returns data, not prose; cards are built from tool data.

### Why Postgres + pgvector, not Pinecone
Events are mostly structured (date, place, free, category), so SQL answers the hard part exactly; embeddings rank the fuzzy part (moods). A few thousand rows is trivial for pgvector, which we already run. Pinecone would add a service and a sync for no gain.

### Why a separate module, not inside the ReAct agent
Ingest, schema, embeddings and ranking change on their own schedule and should not force a chat-agent redeploy; a separate module is testable with golden queries and no LLM.

## 4. Data model (schema `events`)

| Table | Holds |
|---|---|
| `seatall_events` | One row per real event, merged from all sources (full column list in section 4a) |
| `seatgeek_events`, `chicago_events`, `grok_events`, `luma_events`, `muse_events` | What each source said: its own typed fields, `raw` JSON, `first_seen_at`, `last_seen_at`, `run_id`, and `seatall_event_id` (the compiled event it became; cleared, not deleted, if that event goes) |
| `ingest_runs` | One row per ingest: source, counts, calls, cost, status, error |
| `muse_deliveries` | Every POST the Muse webhook received (raw body kept for accepted ones only) |

### 4a. `seatall_events`
- **Identity:** `id` (uuid), `dedupe_key` (unique: normalized title + venue + Chicago day, or `series:<key>`), `series_key`, `sources` and `source_count`.
- **What:** `title` (1 to 200), `category`, `summary` (max 280), `url` (https, required), `image_url`.
- **When and where:** `start_at`, `end_at`, `all_day`, `timezone`, `venue_name`, `address`, `neighborhood`, `lat`/`lng` (both or neither).
- **Price:** `is_free` (null = unknown), `price_text`, `price_min_cents`.
- **Trust and state:** `confidence` (`official` / `corroborated` / `unconfirmed`, only goes up; two sources agreeing = at least corroborated), `status` (`active` / `cancelled` / `past`).
- **Search:** `search_text` (generated full-text), `embedding vector(768)` with `embedding_model`, `embedding_hash`, `embedded_at` (all set together or all null).
- **Bookkeeping:** `first_seen`, `last_seen`, `created_at`, `updated_at`.
- **Categories:** `music`, `comedy_theatre`, `food_drink`, `festival_celebration`, `arts_culture`, `sports`, `social` (get-togethers), `family`, `other`. Kept by default: all but `family` and `other` (`EVENTS_SCOPE`).
- **Indexes:** `start_at`, `category`, `status`, `lat`/`lng`, GIN on `search_text`, HNSW on `embedding`.
- **Which source wins a field** (`store.FIELD_PRIORITY`): exact time and price from SeatGeek first, "free" from Choose Chicago first, summary from Grok first; a worse source only fills blanks.

## 5. Ingest

1. **Fetch** (`make ingest SOURCE=seatgeek|choose_chicago|grok|luma`, by hand; this month and next, one call each for Grok). Muse pushes through the webhook instead.
2. **Land:** each source's adapter turns items into typed rows in its own table (`normalize` and `landing_row`); anything that does not fit is dropped from the compile but kept in the table.
3. **Compile** (`make compile` re-runs it from the stored rows, free): normalize, collapse repeating days into a series (Choose Chicago, 3 or more), drop what is too soon (before tomorrow), out of scope or beyond 30 miles of the Loop, fold same-day showings into one event, merge into `seatall_events` (below), link the landing rows, delete events no row points at and events that are over.
4. **Merge and dedupe** (`app/store.py`, `app/match.py`): first the exact key; then another source's listing on the same Chicago day, at the same place (same venue words or within 150 m) with a similar title joins the event. A room inside a bigger venue needs a stronger title match; no venue means no match; two listings of one source are never merged by similarity. Compile order: Luma, Muse, SeatGeek, Choose Chicago, Grok.
5. **Embed** (`make embed`): new or changed events get a vector (section 6).

Source notes: **Choose Chicago** uses the JSON API only, weekly chunks, a 20 s pause and an identifying User-Agent. **Grok** is X-only by default (`GROK_TOOLS`), optionally limited to up to 20 accounts (`GROK_HANDLES`; then trust follows our list), asks for up to 40 events a call, and is guarded by a daily spend cap and a cooldown read from `ingest_runs`. **Luma** sweeps queries by weekly windows. **Muse** events are `corroborated` (decided 2026-11-03: shown on their own, one notch below an official listing) and all come from one sender, `muse`.

## 6. Retrieval (filters first, then meaning)

1. **Hard filters (SQL):** active, date window (never before tomorrow), distance (bounding box then exact), free-only, category, minimum confidence (default official and corroborated).
2. **Candidates:** up to 200; with a mood, the ones closest in meaning go in first.
3. **Mood (E9):** `app/embed.py` embeds each event's feel-words (title, category, summary, venue, price; no dates, links or photos) with the moonshot mood board's model (`gemini-embedding-2-preview`, 768 dims, Vertex AI). A mood text or a user's mood-board vector is compared by cosine similarity (pgvector). Events without a vector are neither rewarded nor hidden. Keywords only raise rank, never exclude.
4. **Score:** relevance (meaning, or keywords) + how soon + distance + confidence + free; with a mood, relevance carries 70%.
5. **Diversity pick:** top 6, at most 2 per venue, one entry per recurring series.

Quality: the starter moods (`make mood ARGS=--all`) look sensible but are not yet measured. Like the moonshot, we need a small human-labeled set before tuning or relying on it.

## 7. How the app reads events (read-only role; no A2A, no search endpoint)

Decided 2026-10-19: **no A2A events agent.** The first plan had the events service speak A2A so two agents could talk visibly in the chat. We dropped it: the work is a data pipeline plus a database search, an agent adds nothing a tool call does not, and it saves the A2A service, the clarifying-question protocol and the exchange card. (The A2A spike in SPIKE.md stays as a record of what is possible.) What we lose is the visible agent-to-agent moment in a demo.

- **Access (decided 2026-10-28, replaces the HTTP endpoint):** the main app reads `events.seatall_events` directly through a read-only database role, `events_reader` (SELECT only; no events service to call or deploy for search). The retrieval module's query logic moves to the main-app branch as its `search_events` tool. The events service stays an ingest job plus the Muse webhook.
- **Query in (aggregates only):** date window, area or lat/lng + radius, categories, free-only, budget tier, a few interest keywords. No names or personal preferences leave SeatAll. The window never starts before tomorrow (`not_before`).
- **Answer out:** up to 6 events, each with id, title, category, start and end, venue, address, coordinates, price text, free flag, link, image, confidence and sources.
- **Missing date or area:** the ReAct agent asks the group itself in the chat before calling the tool (a prompt rule), instead of a protocol-level question.
- **No live calls:** a search reads only the events table. If nothing matches, the tool says so and the agent suggests widening the date or area; it never calls a provider.
- **No LLM on the table path:** the lookup is deterministic and cheap; Grok is used only at ingest.

## 8. Inside SeatAll (text version built on branch `events`; cards and voting next)

- **Tool (built):** `search_events` in `app/agents/tools.py` over `app/services/events_search.py`, querying `events.seatall_events` with the `events_reader` connection (`EVENTS_READER_DATABASE_URL`). If the connection fails the tool says unavailable and the agent carries on with restaurants.
- **Mood:** the user's mood text (or mood-board vector from the moonshot) is embedded with the same model and passed as `mood_vector`. The same vector can rank restaurants, since text and images share one space.
- **Routing (prompt rules):** restaurant questions → `search_restaurants`; "things to do" → `search_events`; both → events first, then restaurants near the event.
- **Options:** events become plan options so people can vote (`plan_options.source` allows `events`); snapshot `{kind: "event", start_at, venue, url, price_text, sources}`. `booking_flow` refuses to book an event.
- **Chat:** the agent's reply plus event cards with Vote and **Get tickets** and a source chip.

## 9. Safety, privacy, cost

- Only `https` links; every field capped and stripped of markup; source text is never fed back to a model as instructions; an event from X alone is shown as unconfirmed.
- Nothing personal leaves SeatAll: the brief has aggregates only.
- Per-source rate limits and caches; a spend cap for Grok in config. **Measured: about $1.1 for one open X-search call** (27 searches, 96 posts, 260k input tokens, 2026-10-19), not the $0.10 to $0.40 first estimated; X posts are billed per post and Grok searched repeatedly. Two months is about $2 unless a curated account list and a cap on search rounds bring it down. Paid only when someone runs the ingest; questions cost nothing. See SPIKE.md 0.4c.
- Nothing is deployed. The xAI and SeatGeek keys live in Secret Manager and are read from there (`app/secrets.py`); a `.env` or environment variable overrides them for offline work. A value is never logged or put in an error message.

## 10. Deployment on GCP (target; not built, needs approval)

```mermaid
flowchart LR
    U["Browsers"] -->|HTTPS| API
    subgraph gcp["Google Cloud"]
        API["Cloud Run: seatall-api (public)"]
        BK["Cloud Run: seatall-booking (private)"]
        HOOK["Cloud Run: muse-webhook (public, token in URL)"]
        JOB["Cloud Run Job: events-ingest"]
        SQL[("Cloud SQL Postgres 16 + pgvector<br/>schemas: public, langgraph, booking, events")]
        SM["Secret Manager"]
        VX["Vertex AI (embeddings)"]
    end
    API -->|ID token| BK
    API -->|"events_reader (SELECT only)"| SQL
    HOOK --> SQL
    JOB --> SQL
    JOB --> VX
    JOB --> SM
    HOOK --> SM
    JOB --> SG["SeatGeek API"]
    JOB --> CC["Choose Chicago API"]
    JOB --> GK["Grok API (xAI)"]
    JOB --> LU["Luma MCP"]
    MU["Muse"] -->|POST| HOOK
```

| Piece | On GCP |
|---|---|
| Database | The same Cloud SQL instance and database; schema `events`, role `events_app` (ingest and webhook), read-only role `events_reader` (the app), own Alembic chain run as a one-off job step; pgvector enabled |
| Ingest | Cloud Run Job `events-ingest`: fetch each source, compile, embed (the same code as `make ingest`, `make compile`, `make embed`); run by hand once or twice a month, Cloud Scheduler later. The Grok spend cap and cooldown live in `ingest_runs`, so they hold across runs. Set the job timeout above the default: Choose Chicago pauses 20 s between requests |
| Muse webhook | A small public Cloud Run service replacing ngrok (stable URL). Each user's URL carries a secret token |
| Reading | The API connects as `events_reader` (a Secret Manager entry for its URL); there is no events service to call |
| Embeddings | Vertex AI through the service account, no key |
| Keys | `XAI_API_KEY`, `SEATGEEK_CLIENT_ID` and the database URLs in Secret Manager; `app/secrets.py` reads them (environment first) |

**Hardening (done in code 2026-10-29, nothing created in GCP yet):** only one compile runs at a time (a Postgres advisory lock; the webhook and the job both compile); the Muse webhook has one secret, `MUSE_WEBHOOK_TOKEN` (Secret Manager in prod, at least 32 characters, or every delivery is refused; per-user tokens and `events.muse_tokens` were removed 2026-11-03, `MUSE_V2_PLAN.md`); the Luma sign-in can live in the Secret Manager secret `LUMA_OAUTH` (`LUMA_TOKEN_STORE=gcp`; renewed tokens are written back as new versions). **To settle:** Choose Chicago permission, SeatGeek storage terms.

**Approvals needed (S3 / S11 / S13, none done):** Cloud SQL with pgvector, the job and the webhook service, Secret Manager entries, a service account and IAM bindings, the `events` migrations and the `events_reader` grant, and the `LUMA_OAUTH` secret (create it, then Secret Accessor and Secret Version Adder for the job's service account). Nothing is deployed or changed in GCP without explicit approval.

## 11. How we know it works

- **Golden queries:** about 20 questions with the events we expect ("free on Saturday near the Loop", "live jazz this weekend"); measure how often the right events land in the top 6.
- **Tests:** adapters against recorded responses (no network); dedupe and merge unit tests; retrieval on `seatall_test` with no LLM; the Muse webhook through FastAPI's test client; mood search with a fake embedder; the `search_events` tool (next branch) with the scripted-model harness.
- **Freshness:** past events are never returned; stale rows are flagged.

## 12. Decisions and open questions

Decided: store and retrieve (Postgres + pgvector) with no live provider calls at question time; per-source landing tables plus one compiled table (2026-10-27); cross-source dedupe on day, place and title; Luma and Muse data in the `events` schema; **no A2A events agent** (2026-10-19); **the app reads `seatall_events` through the read-only role `events_reader`, no search endpoint** (2026-10-28); category `social` for get-togethers and free food noted in the price and summary text (2026-10-28); embeddings with the moonshot model for moods (2026-10-29); Do312 stays out.

Open (Anu): the live run of the new Grok prompt; the SeatAll Luma sign-in; a real Muse delivery; permission to contact Choose Chicago; SeatGeek storage terms; Alberto's agreement to the schema move; a labeled mood eval before the app relies on mood search; when the ingest runs before the demo.

