# Events agent: step list

Legend: [ ] not started · [~] in progress · [x] done. Each step ends with tests passing and an approved commit. Design: [`DESIGN.md`](./DESIGN.md). Everything up to Step 6 can be built and tested with no keys and no network.

## Step 0. Spike (can we do it?)
Results in [`SPIKE.md`](./SPIKE.md).
- [x] 0.1 `a2a-sdk` installs next to our FastAPI / Starlette / LangGraph versions on Python 3.12
- [x] 0.2 A hello-world A2A server and client talk to each other: Agent Card, one task, an `input-required` question and an answer
- [x] 0.3 A LangGraph tool can call that server and read the task result and history
- [x] 0.4b Manual source checks (X music and free events, Choose Chicago, SeatGeek, Do312, Grok Bot, prices): written up in SPIKE.md
- [ ] 0.4 (needs a funded `XAI_API_KEY`) Through the API: `x_search` with a curated handle list + `web_search` for November events; record latency, cost per ask, citation rate, how many events have a time and price; compare with the manual results

## Step 0.5. Decisions and permissions (Anu)
- [ ] Lookahead window (60 days proposed); Chicago city only or suburbs; clarifying-question rule (always ask vs assume "this weekend, Loop")
- [ ] Permission: email Choose Chicago about reading its event feed for a capstone, with attribution and links back
- [ ] SeatGeek: read the API terms and get a free key (compare Ticketmaster Discovery)
- [ ] The first up-to-20 X handles (venues, promoters, restaurants, city and park accounts)
- [ ] Fund the xAI key (small prepaid credit) when we reach Step 0.4 / 3.3
- [ ] Do312 stays out of the code (manual benchmark only)

## Step 1. Events schema and normalizing
Gate: migrations up and down on `seatall_test`; merge and dedupe unit tests pass; no network.
- [ ] 1.1 `apps/events` skeleton: own venv, Alembic, schema `events`, role, `make events` / `make ingest`, `.env.example`, service key
- [ ] 1.2 Tables `events`, `event_sources`, `ingest_runs` (+ indexes: time, category, lat/lng, GIN `search_text`, HNSW `embedding`, unique `dedupe_key`)
- [x] 1.3a Scope filter `app/scope.py` (fun for friends; `EVENTS_SCOPE`), applied at ingest to every provider
- [ ] 1.3 `Event` model, `normalize` helpers (entity decoding, markup stripping, length caps, https-only URLs, category mapping)
- [ ] 1.4 Merge and dedupe (`dedupe_key`, field priority, recurring series, past and stale rows)
- [ ] 1.5 Tests

## Step 2. Retrieval module
Gate: golden queries pass on a seeded `seatall_test`; no LLM, no network.
- [ ] 2.1 Hard filters (active, window, distance, free, category, minimum confidence)
- [ ] 2.2 Embedding at ingest (reuse Vertex `text-embedding-005`, 768 dims, as `app/memory/store.py`; tests inject a fake `embed`) and the full-text fallback when no embedding exists
- [ ] 2.3 Hybrid ranking (relevance + soon + distance + confidence + free) and the diversity pick
- [ ] 2.4 Golden query set (about 20 questions with expected events) and a recall-at-6 report

## Step 3. Source adapters (one at a time, each tested on recorded responses)
Gate: `make ingest SOURCE=...` fills the table; tests use fixtures, not the network.
- [ ] 3.1 Choose Chicago (JSON feed; polite delay; Free from the cost field) — after permission, or for a local demo only
- [ ] 3.2 SeatGeek (or Ticketmaster) — after terms and a key
- [ ] 3.3 Grok (curated handles + `web_search`, strict JSON, cited https only, spend cap) — needs the funded key
- [ ] 3.4 Ingest runs recorded; re-ingest is idempotent

## Step 4. The events agent as an A2A agent
Gate: Agent Card served; a brief returns a completed task with events or an `input-required` question; reads only the stored events (no provider calls).
- [ ] 4.1 A2A executor over the retrieval module; Agent Card ("SeatAll Events"); service key
- [ ] 4.2 `input-required` when date or area is missing (one follow-up at most)
- [ ] 4.3 No live calls: an empty result says so and suggests widening the date or area
- [ ] 4.4 Tests with the SDK's in-process client

## Step 5. SeatAll uses it
Gate: the ReAct agent calls the events agent through `search_events`; missing service or key degrades to restaurants.
- [ ] 5.1 `app/services/events_client.py` (fetch card, send message, answer `input-required` from the plan's facts, one follow-up, timeouts, cooldown)
- [ ] 5.2 `search_events` tool in `app/agents/tools.py` and `ALL_TOOLS`; routing rules in the prompt; step label
- [ ] 5.3 The brief carries aggregates only (no names or individual preferences); a test proves it
- [ ] 5.4 Tests with the scripted-model harness and a fake events agent

## Step 6. Events as plan options and the chat
Gate: events are votable options with Get tickets; booking an event is refused; the exchange is visible in the chat.
- [ ] 6.1 Migration `0006` (`plan_options.source` allows `events`; `messages.card_type` allows `agent_exchange`), reversible; generalise `save_options`; `booking_flow` refuses events
- [ ] 6.2 `agent_runner` posts "SeatAll is asking its events agent…" and saves the exchange card before the reply
- [ ] 6.3 `AgentExchangeCard` and event cards in `GroupChatScreen.tsx` (date, venue, price, sources, Get tickets, no Book); same in the private chat
- [ ] 6.4 Tests and `tsc --noEmit`

## Step 7. Docs, live check, review
- [ ] 7.1 ARCHITECTURE (fourth service, SeatAll ↔ Events agent sequence, decision log), README (config, `make events`, `make ingest`), DATA_MODEL / ERD, ROLLOUT_PLAN, CLAUDE.md
- [ ] 7.2 Live run in a new throwaway group; results in `docs/QA_TEST_PLAN.md` section 7
- [ ] 7.3 PR to `master` for review

## Later (not in this plan)
Restaurants near an event (location option on the restaurant search), a scheduled ingest job and a Home "this weekend" row, proactive nudges, Do312 or other sources with permission, in-app ticket booking, deployment (keys in Secret Manager at S13, needs approval).
