# Events: the design (multi-source ingest, stored in Postgres, searched by a tool)

**Status:** design agreed in chat 2026-10-19, updated the same day: **no A2A events agent** (see section 7). Ingest, storage and retrieval are built; the `search_events` tool and the chat cards are not. Supersedes the "live Grok call only" build in [`PLAN.md`](./PLAN.md) section 5. Steps: [`STEPS.md`](./STEPS.md). Evidence behind it: [`SPIKE.md`](./SPIKE.md). One-page view: [`ARCHITECTURE.md`](./ARCHITECTURE.md).

## 1. Goal and the shape of the answer

Friends ask SeatAll "what's on this Saturday, something free near the Loop?". The ReAct agent (Gemini) calls its **`search_events` tool**, which reads a **stored events table** that several sources fill through a separate ingest job. The events come back as votable options with a **Get tickets** link (no in-app booking). There is no second agent and no A2A: the ingest is a data pipeline, and the search is an ordinary tool call against our own database.

Why store instead of searching live (changed from the first plan, and again on 2026-10-19): we have several sources of different quality and legal footing; live Grok calls are slow (20 to 40 s) and cost money per ask; structured retrieval is exact for date, place and "free"; and one table lets us merge, dedupe and rank across sources. **There is no live search at question time.** Each provider is called once or twice (this month and next month), the results are stored, and every question reads only the database. A new call happens only when someone runs the ingest again.

## 1b. Which events we keep (decided 2026-10-19: fun for friends)

SeatAll plans outings, so the table holds **fun things a group of friends would do together**, not every event in the city.

- **Kept:** live music and concerts; comedy and theatre; food and drink events (pop-ups, tastings, chef collabs); festivals and celebrations (holiday markets, parades, light shows, street fests, seasonal events); arts and culture (exhibits, film festivals); sports game days and watch parties. Free and paid.
- **Dropped:** professional events (conferences, summits, symposia, networking, trade shows, career fairs); classes, workshops and tutoring; civic and religious events (town halls, rallies, services); kids-only programs; anything we cannot classify (`other`). In the November test, all 6 conferences were medical, school-board, rail-policy or food-manufacturing events, which is why.
- **Chicago only, within 30 miles:** an event whose coordinates are more than `EVENTS_RADIUS_MILES` (default 30) from the Loop is dropped, whatever the scope mode; an event with no coordinates cannot be checked and is kept (Grok events often have none, so the first live ingest will show how many). The Grok prompt asks for Chicago and suburbs within about 30 miles and no other city.
- **Tomorrow onwards only** (decided 2026-10-19): an event that is over before tomorrow (Chicago date) is not kept, so nothing past and nothing happening today. A multi-day event still running (a market until Dec 24) stays. Each ingest drops these (`too_soon` in its report) and **deletes** anything stored earlier that has since passed (sources go with it); the default ingest windows start tomorrow; `EVENTS_MIN_DAYS_AHEAD=0` would keep today. Retrieval takes the caller's earliest day (`not_before`) so a stale row is never returned between ingests.
- **Family** events are not kept by default. `EVENTS_SCOPE=friends_family` keeps them; `EVENTS_SCOPE=all` keeps everything (default is `friends`).
- **Enforced twice:** the Grok prompt names what to include and skip, and `app/scope.py` drops out-of-scope events at ingest for every provider (an exclude list on the title and venue, plus the category list), so a model that ignores the prompt cannot put a symposium in the table. Each ingest run reports how many were `out_of_scope`.
- **Known limit:** keyword rules can drop a fun event with an unlucky word in its title (an adults-only "Zoo Brews" is mapped to `family`), so the first live ingest's `out_of_scope` list should be read once and the rules tuned.

## 2. Sources

| Source | Gives | Access | Status |
|---|---|---|---|
| Choose Chicago (tourism body) | Festivals, museums, tours, library and cultural-centre events, some marked Free | Public JSON feed (`/wp-json/tribe/events/v1/events`) and iCal (`/events/?ical=1`), no key | Works. **Terms of use forbid copying or publishing site content and allow personal use only; they do not name feeds.** Ask for permission before relying on it |
| SeatGeek | Ticketed concerts, sports, theatre with time, price, link | Free API key (`client_id`) | **Not tried.** Read the API terms first; check Chicago coverage with a test call. Ticketmaster's Discovery API is the alternative (also unchecked) |
| Grok API (xAI) | Announcements on X, pop-ups, local shows | `x_search` on `api.x.ai` (X posts only by default; `GROK_TOOLS=x,web` adds `web_search`), prepaid credit | Needs a funded key (Step 0.4). Manual tests below |
| Do312 | Free-event listings | none | **Excluded from code**: returns 403 to automated requests and its terms are unknown. Used by hand as a benchmark only |

Grok Bot (the consumer product) has no inbound API; nothing in SeatAll depends on it. Grok API usage is paid from prepaid credit; the free grok.com subscription does not cover it.

## 3. Architecture

```mermaid
flowchart LR
    subgraph Sources
      CC[Choose Chicago API]
      SG[SeatGeek API]
      GK[Grok: x_search]
    end
    subgraph Events["events service (own schema 'events')"]
      ING[ingest job] --> NORM[scope filter + merge]
      NORM --> EV[(events + sources + embeddings)]
      RET[retrieval module] --> EV
      SRCH["GET /v1/events/search"] --> RET
    end
    CC & SG & GK --> ING
    API["SeatAll ReAct agent"] -- "restaurants" --> PL[search_restaurants]
    API -- "things to do: search_events tool (HTTP)" --> SRCH
```

- **Own service, own schema, own role** (like the booking service). SeatAll talks to it only over HTTP (`search_events` calls `GET /v1/events/search`). Code in `apps/events/`: `sources/`, `ingest.py`, `retrieval.py`, `main.py` (the search endpoint), its own Alembic migrations. *Decision to confirm:* the alternative is for the API to read the events schema directly with a read-only role; the HTTP endpoint keeps the schema and role private to the events service and matches how the booking service is used.
- **Retrieval is a plain Python module** with a clean interface, so it works the same behind the endpoint or called in-process.
- **Generation stays in the ReAct agent.** The tool returns data, not prose. The agent may only mention events it was given; the cards are built from tool data, not model text.

### Why Postgres + pgvector, not Pinecone
Events are mostly structured (date, place, free, category), so SQL answers the hard part exactly; embeddings only rank the fuzzy part ("chill", "family-friendly"). A few thousand rows is trivial for pgvector, which we already run for memory (Vertex `text-embedding-005`, 768 dimensions, `app/memory/store.py`). Pinecone would add a second copy of the data to keep in sync, another vendor, key and cloud approval, and weaker filtering. Revisit only at millions of documents.

### Why a separate module, not inside the ReAct agent
The ReAct agent already carries many tools and is capped at 8 tool calls per turn; embedding, filtering and ranking code inside it makes every turn heavier. Ingest, schema, embeddings and ranking change on their own schedule and should not force a chat-agent redeploy. A separate module is testable with golden queries and no LLM, and the ingest and the search can be deployed and scaled on their own. Cost: one extra HTTP hop (tens of milliseconds for a database lookup).

## 4. Data model (schema `events`, three tables)

| Table | Holds |
|---|---|
| `events` | One row per real-world event: `title`, `category`, `start_at`, `end_at`, `all_day`, `venue_name`, `address`, `neighborhood`, `lat`, `lng`, `price_text`, `is_free` (null = unknown), `url`, `image_url`, `summary` (max 280 chars), `confidence`, `status` (`active` / `cancelled` / `past`), `series_key`, `dedupe_key` (unique), `first_seen`, `last_seen`, `embedding vector(768)`, `search_text tsvector` |
| `event_sources` | Which source saw it: `source`, `source_id`, `source_url`, `raw` (JSON), `fetched_at`. Unique on (`source`, `source_id`) |
| `ingest_runs` | One row per ingest: source, counts, error, times |

- **Categories:** `food_drink`, `music`, `comedy_theatre`, `festival_celebration`, `arts_culture`, `family`, `sports`, `other`. First focus: food and drink, music/comedy/theatre, celebrations and festivals. Conferences are out of the first version (professional, weekday, listed elsewhere).
- **Confidence:** `official` (organizer, venue or ticketing source, or an event link), `corroborated` (two or more sources agree), `unconfirmed` (one X post, no link). Default queries show only the first two.
- **Indexes:** `start_at`, `category`, a bounding box on `lat`/`lng`, GIN on `search_text`, HNSW on `embedding`.

## 5. Ingest

- Each adapter has `fetch(window)` returning raw items and `normalize(item)` returning our event; anything that does not fit is dropped, so a source cannot add fields.
- `make ingest SOURCE=grok|seatgeek|choose_chicago`, run by hand (no scheduler). **One or two calls per provider**: by default this month (from today) and next month, one call each (`--months 2`). A call asks for up to 25 events. Re-running updates what is stored (merge, no duplicates); the daily spend cap and cooldown still apply.
- **Choose Chicago:** the public JSON API only (never the iCal URLs, which its robots.txt disallows); the window is cut into weeks and one page of up to 50 events is read per week, with the 20 second pause its robots.txt asks for between requests and a User-Agent that says who we are; Free from the cost field; 3 or more daily repeats of one title at one venue collapse into one running event with a stable series key; HTML entities decoded; the organizer's own page is the event link and the Choose Chicago listing is kept as `source_url` for attribution. No coordinates, so the area check cannot apply. Local development only until permission is given.
- **SeatGeek:** Chicago, our window, time and price from the API, link out.
- **Grok:** `x_search` only by default (decided 2026-10-19: web search adds cost, mostly page text read into the context; `GROK_TOOLS=x,web` turns it on), limited to a curated list of up to 20 Chicago accounts (`allowed_x_handles`) when `GROK_HANDLES` is set; whole-day `from_date`/`to_date`; strict JSON out with the cited X post (`post_url`) and the ticket link the post contains (`link`). An event needs a post Grok actually cited. **Trust comes from the account list, not the model:** a post from a listed account is `official`, any other (or any run with no list) is `unconfirmed`, which retrieval hides by default until another source agrees. Time, price and neighbourhood are often missing in X-only results (SeatGeek and Choose Chicago fill them when they know the event).
- **Merge:** `dedupe_key` is normalized title + venue + local date. A match updates the existing row. Field priority: SeatGeek/official for time and price, Choose Chicago for free, Grok for description. Past events drop out; rows not seen for 48 hours are flagged.

## 6. Retrieval (hybrid)

1. **Hard filters (SQL):** active, date window, distance (bounding box then exact), free-only, category, minimum confidence.
2. **Candidates:** top ~50.
3. **Semantic re-rank:** cosine similarity between the interest text and each event's embedding (built at ingest from title, summary, venue and category, rebuilt when the content changes). Full-text search (`tsvector`) is the fallback for names and when no embedding exists.
4. **Score:** relevance + how soon + distance + confidence + free.
5. **Diversity pick:** top 6 that are not near-identical (one exhibit on six days counts once). Return structured events with ids, links and sources.

## 7. Events search (an HTTP endpoint behind a tool; no A2A)

Decided 2026-10-19: **no A2A events agent.** The first plan had the events service speak A2A so two agents could talk visibly in the chat. We dropped it: the work is a data pipeline plus a database search, an agent adds nothing a tool call does not, and it saves the A2A service, the clarifying-question protocol and the exchange card. (The A2A spike in SPIKE.md stays as a record of what is possible.) What we lose is the visible agent-to-agent moment in a demo.

- **Access (decided 2026-10-28, replaces the HTTP endpoint):** the main app reads `events.seatall_events` directly through a read-only database role, `events_reader` (SELECT only; no events service to call or deploy for search). The retrieval module's query logic moves to the main-app branch as its `search_events` tool. The events service stays an ingest job plus the Muse webhook.
- **Query in (aggregates only):** date window, area or lat/lng + radius, categories, free-only, budget tier, a few interest keywords. No names or personal preferences leave SeatAll. The window never starts before tomorrow (`not_before`).
- **Answer out:** up to 6 events, each with id, title, category, start and end, venue, address, coordinates, price text, free flag, link, image, confidence and sources.
- **Missing date or area:** the ReAct agent asks the group itself in the chat before calling the tool (a prompt rule), instead of a protocol-level question.
- **No live calls:** a search reads only the events table. If nothing matches, the tool says so and the agent suggests widening the date or area; it never calls a provider.
- **No LLM on the table path:** the lookup is deterministic and cheap; Grok is used only at ingest.

## 8. Inside SeatAll

- **Tool:** `search_events` in `app/agents/tools.py`, backed by `app/services/events_client.py` (a small HTTP client: 10 s timeout, `unavailable` if the service is down, so the agent carries on with restaurants).
- **Routing (prompt rules):** restaurant questions → `search_restaurants`; "things to do" → `search_events`; both → events first, then restaurants near the event (needs a location option on the restaurant search; later step).
- **Options:** events are saved as plan options (migration `0006`: `plan_options.source` allows `events`) so people can vote. Snapshot `{kind: "event", start_at, venue, url, price_text, sources}`. `booking_flow` refuses to book an event.
- **Chat:** the agent's reply plus **event cards** with Vote and **Get tickets** and a "via SeatGeek / Choose Chicago / X" source chip. No exchange card.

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
        SC["Cloud Run: seatall-events (private)"]
        JOB["Cloud Run Job: events-ingest"]
        SQL[("Cloud SQL Postgres 16 + pgvector<br/>schemas: public, langgraph, booking, events")]
        SM["Secret Manager"]
        VX["Vertex AI (embeddings)"]
    end
    API -->|ID token| BK
    API -->|"ID token (search)"| SC
    SC --> SQL
    JOB --> SQL
    SC --> VX
    JOB --> VX
    JOB --> SM
    SC --> SM
    JOB --> CC["Choose Chicago feed"]
    JOB --> SG["SeatGeek API"]
    JOB --> GK["Grok API (xAI)"]
```

| Piece | Service |
|---|---|
| Events service | Cloud Run `seatall-events`, private (IAM only), like `seatall-booking`. The API calls it with a Google ID token, which replaces the local service key. A normal request and response, so CPU always allocated is not needed |
| Ingest | Cloud Run Job `events-ingest` (the same code as `make ingest`), run by hand (once or twice a month is enough: this month and next); a Cloud Scheduler trigger can be added later |
| Database | The same Cloud SQL instance and database, a new schema `events` with its own role (like `booking_app`) and its own Alembic migrations; pgvector enabled (the design needs it) |
| Embeddings | Vertex AI `text-embedding-005` through the service account, no key |
| Keys | SeatGeek and xAI keys in Secret Manager (one secret per variable, same name). The service reads them itself (`app/secrets.py`): the environment first, then Secret Manager with the service account on Cloud Run or your own Google login locally; never in code or git. If Gemini's Google Search grounding replaces Grok, there is no external key |
| SeatAll side | `events_client` takes the events service's URL and uses an ID token instead of a key. Local development stays on Docker with `make events` and `make ingest`, same migrations |

Approvals needed (all fall under the existing S3 / S11 / S13 steps, none done): Cloud SQL with pgvector, two Cloud Run resources, Secret Manager entries, a service account and IAM bindings so only the API can call the events service, and the one-off `events` migration. Cost: the events service and the job scale to zero; the shared Cloud SQL instance is the main cost and is needed by the app anyway; Grok adds per-ask cost, the Choose Chicago and SeatGeek feeds are free to call.

Open: when the ingest is run before the demo; whether the keys go live before the demo; whether the events service needs a minimum instance to avoid a cold start on the first question. Nothing is deployed or changed in GCP without explicit approval.

## 11. How we know it works

- **Golden queries:** about 20 questions with the events we expect ("free on Saturday near the Loop", "live jazz this weekend"); measure how often the right events land in the top 6.
- **Tests:** adapters against recorded responses (no network); dedupe and merge unit tests; retrieval on `seatall_test` with no LLM; the search endpoint through FastAPI's test client; the `search_events` tool with the scripted-model harness and a fake events service.
- **Freshness:** past events are never returned; stale rows are flagged.

## 12. Decisions and open questions

Decided: store and retrieve (Postgres + pgvector) with no live provider calls at question time (one or two ingest calls per provider, this month and next); retrieval as a separate module behind the events service's search endpoint; **no A2A events agent** (2026-10-19): ingest job, database, and a `search_events` tool; Do312 stays out of the code; focus categories and a curated X handle list (up to 20).

Open (Anu): lookahead window (60 days proposed); Chicago city only or suburbs; ask a clarifying question every time the date or area is missing, or assume "this weekend, Loop"; permission to contact Choose Chicago; the first 20 X handles; funding the xAI key; SeatGeek vs Ticketmaster after reading both terms.
