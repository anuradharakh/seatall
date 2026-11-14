# Events: five sources, one searchable table

[← Back to the README](../../README.md)

How SeatAll finds things to do beyond restaurants, and how much it trusts each event.

## Events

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

The full design (data model, dedupe rules, retrieval, deployment) is in [`docs/events/`](../events/README.md), and the teammate testing checklist in [`docs/events/TESTING.md`](../events/TESTING.md).

