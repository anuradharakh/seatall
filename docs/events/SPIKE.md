# Spike results (2026-10-11)

Goal: find out cheaply whether two agents talking over A2A is feasible before building the Scout service. Code for the spike was throwaway (not committed); the facts are below.

## 0.1 Does the A2A library fit our stack? **Pass**
- `a2a-sdk` **1.2.2** installs into the API's Python 3.12 environment without upgrading or downgrading anything we already use (a dry run first, then a real install). FastAPI 0.143, Starlette 1.7, Pydantic 2.14, LangGraph 1.2 and httpx 0.28 stay as they were. The API still imports and starts.
- New small dependencies: `aiologic`, `culsans`, `json-rpc`, `wrapt`, `httpx-sse`.

## 0.2 Do a server and a client talk? **Pass**
A hello-world "Events Scout" server (about 40 lines) and a client:
- The server publishes its **Agent Card** at `/.well-known/agent-card.json` (name, description, skills, JSON-RPC interface, streaming capability).
- Turn 1: the client sends "find live music in Chicago" (no date). The server moves the task to **`input-required`** (state 6) and asks "Which date should I search?".
- Turn 2: the client answers "this Saturday" on the same task. The server finishes the task (**`completed`**, state 3) with an **artifact** ("3 events found for…").
- The task's **history** holds the whole conversation in order (user, agent status messages, the question, the answer), which is exactly what the chat's "agent exchange" card needs.
- API notes for building it (SDK 1.x, easy to get wrong from 2025 tutorials):
  - server: `AgentExecutor.execute(context, event_queue)` with a `TaskUpdater`; `DefaultRequestHandler(agent_executor, task_store, agent_card)`; routes `create_agent_card_routes(card) + create_jsonrpc_routes(handler, rpc_url="/")` in a Starlette app;
  - card: `AgentCard(supported_interfaces=[AgentInterface(url, protocol_binding="JSONRPC", protocol_version="1.0")], capabilities=..., skills=[...])`;
  - client: `await create_client(url, client_config=ClientConfig(streaming=False))`, then `client.send_message(SendMessageRequest(message=...))`; the message **must have the user role** (`Role.ROLE_USER`) or the server answers "Message must be from a user"; to continue a task set `task_id` and `context_id` on the next message.

## 0.3 Can a LangGraph tool call an A2A server? **Pass**
A synchronous LangChain `@tool` that runs the async client with `asyncio.run(...)` works both called directly and from a worker thread (how LangGraph runs sync tools). It returns the task state, the question and the history. No special adapter is needed.

## 0.4 Does Grok return cited events? **Not yet tested**
Needs an `XAI_API_KEY` (paid, per account). To run once the key is in `apps/api/.env`: call the xAI Responses API with `web_search` and `x_search` for "events in Chicago this Saturday" and record the working model name, latency (target under 40 s), cost per call, whether citations come back, and how reliably it returns JSON. If it fails, fall back to a direct Grok call without the A2A wrapper.

## 0.4b Manual source checks (2026-10-19, no API key)
Done by hand in the Grok app and with read-only requests, to learn what each source can give. Links and counts were not independently verified except where noted.

**X (via the Grok app), November 2026, music / conferences / other music, X posts only:** 22 events (14 live music, 6 conferences, 2 other music), 0 free. Grok said it could not reach 25 to 40 and did not pad. 11 rows came from an organizer, venue or ticket/registration link (e.g. venue accounts for Aragon Ballroom and House of Blues); 11 came from fan or resale posts (4 "confirmed" only because two fans posted). Almost no row had a time, neighbourhood or price. All 6 conferences were professional (medical, school boards, rail policy, food manufacturing): poor fit for a friends' outing. Smaller venues were mostly missing.

**X, free events in November, city / park / library / tourism accounts:** 3 events (a South Side health fair, a school's free toddler session, Christkindlmarket). The official city, park, library and tourism accounts had no dated free November event: they post close to the date, not a month ahead. Conclusion: X is good for ticketed music announcements, poor for free events a month out; free events need web sources (official calendars).

**Choose Chicago:** the festival guide page lists ~25 October and November 2026 events with official links. The site also exposes a public JSON events API (`/wp-json/tribe/events/v1/events`, 1,784 entries for 26 Oct to 30 Nov counting each recurring day separately, 10 of the first 50 marked Free) and an iCal feed. Fields include start/end, venue, cost text, categories, URL. robots.txt does not block those paths (it asks a 20 s delay of named crawlers). **Terms of use:** content copying and publication "strictly prohibited", site use "only for personal reasons"; feeds and scraping are not named. Not legally clear: ask permission before relying on it.

**SeatGeek:** a ticket marketplace with a free developer API (key via `client_id`) for events, performers and venues. Terms and Chicago coverage not yet read or tested. Ticketmaster's Discovery API is the alternative (unchecked).

**Do312 (`/free` and `/events/...`):** HTTP 403 to automated fetches (tried twice). Not used; to be treated as a manual benchmark, or ask the site for permission.

**Grok Bot and the Grok API:** Grok Bot (grok.com / @bot on X) has no documented inbound API or webhook, so SeatAll cannot call it; third-party "webhook via Composio/Slack" claims are unverified and make a person's own Bot act in their own apps. The Grok API (key type "Grok Inference" on the xAI dashboard, `api.x.ai`) needs a payment method and prepaid credit; the free grok.com subscription does not include it. Prices seen: grok-4.7 $2 in / $6 out per million tokens; web search $5 per 1,000 calls; X search $5 per 1,000 posts fetched and $10 per 1,000 profiles (from 2026-09-21). `x_search` accepts `allowed_x_handles` (max 20), `from_date`/`to_date` (whole days), optional image and video understanding.

## 0.4c First live Grok calls (2026-10-19, X search only, open to all of X)
- **Call 1 (event window used as the post-date filter, a bug):** 23 `x_search` calls, 0 posts fetched, 0 events. `from_date`/`to_date` on `x_search` filter when a **post was published**, not when the event happens; fixed (the search now looks at the last 60 days of posts, `GROK_POST_LOOKBACK_DAYS`). Cost about $0.08 (xAI's own counter, `cost_in_usd_ticks / 1e10`).
- **Call 2 (fixed, November, up to 25 events):** 27 `x_search` calls, **96 posts fetched**, about 260,000 input tokens (188,000 cached), 13,900 output tokens (11,300 reasoning), 11 events returned. **Cost about $1.13 by xAI's counter (my estimate had been $0.10 to $0.40).** The response reported `num_sources_used: 0`: no citations, so all 11 events were dropped by the rule "the post must be one Grok cited". The raw response was not kept, so where the post links live in the response is still unknown.
- **Lessons:** budget about $1 per open X-search call, not 10 to 40 cents; a curated handle list and a cap on search rounds should cut it (to be measured); keep the raw response of every run (`apps/events/.tmp/grok_last_response.json`, git-ignored) so a surprise can be inspected without paying again; the evidence rule must match where X search really reports its posts.

## 0.4d Citations found, small call works (2026-10-19)
- **Where the citations are:** in the answer's `output_text` annotations (`url_citation`), but as `https://x.com/i/status/<id>` with no account name, while the model writes `https://x.com/<handle>/status/<id>`. An exact-URL match never matched; posts are now matched by status id. (`num_sources_used: 0` in the usage block is not reliable.) Tool outputs in the response are encrypted, so the answer's annotations are the only evidence.
- **Call 3 (2 venue accounts, 3 events):** the connection dropped mid-answer once (`IncompleteRead`, handled as a clean error, no automatic retry because the call may have been billed); the retry worked: 10 `x_search` calls, 31 posts fetched, 48k input tokens, about **$0.24**, 3 events, all correct (Dubbie & Friends, Gnarls Barkley, a comedy show at House of Blues), with a ticket or organizer link from the post. Tracking parameters (`utm_*`) are stripped from links.
- **Replay:** `make ingest ... --replay <saved response>` re-ingests a saved response at no cost, which is how the fixed parser was applied.
- **Data quality (X only):** the three events have a date but **no time** (all-day) and only one has a price; trust comes from the account list (both accounts were in it, so `official`). Times and prices need another source (SeatGeek, Choose Chicago) or a page lookup (the Gemini check).
- **Cost:** closed to 2 accounts about $0.24 for 3 events; open to all of X about $1.13 for 11 events. A curated list is much cheaper but finds only what those accounts post.

## 0.5 SeatGeek live check (2026-10-19)
- **Key:** the first value stored as the client id was the 64-character secret (403 "Invalid client credentials"); with the real client id (36 characters) the API answers 200. Limit 100 requests a minute (`x-ratelimit-limit-minute`). Auth is the `client_id` query parameter; a Bearer header is refused ("Client is required").
- **Volume:** 885 Chicago-area events (within 30 miles of the Loop, via `lat`/`lon`/`range`) in November alone: 251 concerts, 81 comedy, 545 theatre, 89 sports (counts per `taxonomies.name`, overlapping).
- **First attempt (one call, most popular first):** 28 events saved, 18 of them sports (Bulls, Blackhawks, Bears games), so the adapter now makes one call per kind (concert, music_festival, comedy, theater, sports; `--limit` is per kind, default 15). Free to call.
- **Data quality:** exact local start times and venue coordinates on every event, ticket link, performer image; no prices (the `stats` block came back empty), so price stays blank; unannounced times arrive with a placeholder time (e.g. 03:30), which is dropped and the event is kept as all-day. A few labels are loose (a symphony and a kids' show land in `comedy_theatre` because SeatGeek files them under theatre).
- **Terms:** SeatGeek's API terms (storing data) have not been read; until they are, the table is local development only.

## 0.6 Choose Chicago live check (2026-10-19)
- **robots.txt (read in full after my first probes):** for all visitors `Crawl-delay: 20` and `Disallow` on `*ical=*`, `*paged=*`, `*eventDisplay=*` and other calendar query parameters; `/wp-json/` is not disallowed. My very first exploratory requests (the iCal URL and a few JSON calls a few seconds apart, about 8 in all) were made before I had read that carefully and broke the 20 second pause and touched an iCal URL; since then every request is paced 20 seconds apart, the iCal URLs are never used, and the User-Agent says who we are.
- **API:** `GET /wp-json/tribe/events/v1/events` with `start_date`, `end_date`, `categories` (comma separated slugs, OR), `per_page` (max 50); there is no popularity sort and no `featured` data (0). Fields: title (HTML-escaped), start/end (local), `all_day`, `cost` text, `cost_details`, `website` (the organizer's own page), `url` (the Choose Chicago listing), `venue` (name, address, city, zip; **no coordinates**), categories, image, `is_virtual`, `status`.
- **Categories (counts for the whole calendar):** Music & Comedy 687, Theatre & Performing Arts 353, Sports & Recreation 182, Festivals, Fairs & Special Events 159, Museums, Galleries & Exhibitions 81, Tours & Attractions 27.
- **Live run, November (5 weekly requests, about 90 s):** 248 events fetched (269, 252, 247, 199, 48 matching per week; only the first 50 of each week were read), 119 collapsed into running series (daily exhibits, long theatre runs), **129 saved** (60 comedy & theatre, 41 music, 11 arts & culture, 9 sports, 8 festivals; 9 marked Free, e.g. Fall Fest at Lincoln Park Zoo, Día de los Muertos at Navy Pier, the library's Pulitzer exhibit).
- **Limits:** the weekly cap means each week shows its earliest 50 events, not the most popular or the complete list (the calendar holds about 1,000 a month); no coordinates, so the 30-mile check cannot apply (all kept); names differ between sources (e.g. "James Tom Mini-Tour, Casual Style" on X and a longer title here), so the same show can appear twice until fuzzier matching exists; a few labels are loose (a children's theatre piece is `comedy_theatre`).
- **Terms:** still forbid copying or publishing site content and name no feed; no permission yet, so this is local development only, every event carries a link back to Choose Chicago (`source_url`), and the permission email is still to be sent.

## Verdict
Steps 0.1–0.3 pass, so building the Scout as an A2A service is feasible. The only open question is Grok itself (0.4). Until we have the key, the Scout can be built and tested with a faked Grok response. The manual checks (0.4b) changed the design: see [`DESIGN.md`](./DESIGN.md).
