# SeatAll

**You bring the vibes. SeatAll plans the night.**

Say what you're after in the group chat, as loose as *"somewhere cozy"* or as exact as *"Italian next Saturday at 7, and one of us is vegetarian"*, and mention `@SeatAll`. It already knows who's coming, what each person eats and who's actually free, so it comes back with places that have a table open, ranked for the whole group. Everyone votes. One person taps Book.

![A restaurant request in SeatAll: it checks tables and shows the best fits as cards with a match score](docs/images/restaurant-cards.jpg)

*A request in the SeatAll chat. It found Italian places in River North, checked that they have tables at 8 PM, and ranked them for the person asking. In a group chat each card also has a Vote button. Venue photos are loaded live from Google Places and belong to their contributors; this image is a demo screenshot.*

## Contents

- [Why we built it](#why-we-built-it)
- [What it does](#what-it-does)
- [Features](#features)
- [How it works](#how-it-works)
- [What was hard](#what-was-hard)
- [How we check that it works](#how-we-check-that-it-works)
- [Your data](#your-data)
- [Run it yourself](#run-it-yourself)
- [Commands](#commands)
- [Configuration](#configuration)
- [How we work](#how-we-work)
- [Docs](#docs)
- [Troubleshooting](#troubleshooting)
- [Team](#team)

## Why we built it

Planning dinner for six people usually takes a long group chat. Who's free on Saturday? Who doesn't eat meat? Somebody suggests a place, somebody else says it's too far, and in the end one person has to call and book. The thinking is shared, the chore of organizing lands on one person.

We wanted an assistant that sits in that chat and does the legwork, but stays honest about it. It should never book something nobody agreed to, never expose one friend's private details to the others, and never claim a table exists when the restaurant hasn't said so.

## What it does

1. **Chat in a group.** Friends talk as they normally would. Mention **@SeatAll** when you want help ("find us an Italian place next Saturday at 7").
2. **SeatAll plans.** It works out who is coming, remembers what each person likes and can't eat, checks when everyone is free, and finds real restaurants (Google Places), checked for an open table, ranked by how well they fit the whole group, with the reasons.
3. **Everyone answers.** People say they're in or can't make it. "Can't make it, can we do Sunday?" counts as a suggestion for the organizer to decide on, not a no.
4. **The group votes.** One vote each, and you can change it. Most votes is highlighted.
5. **The organizer books.** Only the plan's organizer sees **Book**. It shows exactly what will be booked (venue, day, time, party size) and any cancellation fee, and one more click confirms. If the restaurant cancels later, SeatAll tells the group and offers another table.
6. **SeatAll remembers.** "I hate sushi" goes on your profile. Once a plan is done it learns habits, like "this group usually goes out on Fridays".

A request can be as loose as "somewhere cozy for a date night", or as specific as "vegetarian-friendly, under $$$, near the Loop". Each place gets a match score for the whole group, and SeatAll says what the score is based on. It can also find things to do (concerts, comedy, free events); see [Where events come from](#where-events-come-from).

### Who can do what

| Role | What they can do |
|---|---|
| Member | Chat, answer a plan, vote, suggest a change, say when they're free, add friends, join groups, connect a calendar |
| Group admin | Everything a member can, plus creating the group from their friends. One admin per group |
| Plan organizer | Everything a member can, plus booking, cancelling, moving the plan, editing its details and handing it to someone else. One per plan, usually whoever started it. Only the organizer sees **Book** |

Votes are advice, not a rule. The organizer makes the call.

### How SeatAll behaves

- **When it answers.** In a group chat only when a message contains `@SeatAll`. In your own chat with it, on every message. It never starts talking by itself. It does read what people said in between, as background, and answers only the message that mentions it. If it has just asked you something ("What's your phone number?"), your next plain message counts as the answer.
- **What it knows.** Who is speaking, the plan as it is stored right now (people, answers, options, votes, booking), and its recent conversation about that plan. Each plan has its own memory, so two plans in one chat don't get mixed up.
- **What it won't do without you.** Book, cancel, reschedule or hand over a plan unless the organizer says a clear yes in their next message, or clicks the button after reading the summary. It never says something is booked until the booking system confirms it.
- **When it fails.** You get "Sorry, I couldn't finish that." and nothing risky has happened.

## Features

- **Group chat** with live messages, friends, and groups with an admin: add members, hand on the role, leave. A group can say how often it usually meets, and SeatAll notices when it goes quiet.
- **Planning with `@SeatAll`:** who's coming, everyone's preferences, restaurant search and ranking, and tables checked before a place is shown.
- **Answers and votes:** "I'm in", "can't make it", suggesting a change, voting, a reminder to vote, rescheduling, handing a plan over, cancelling.
- **Finding a time** from connected calendars (free or busy only), times people type in, or their usual times.
- **Booking** with a summary and an explicit confirmation, cancellation fees shown first. The repo includes a demo booking provider; if a venue cancels, SeatAll tells the group and offers another table.
- **Events** from five sources, shown as cards with a match score from the group's availability. Pick one and it becomes a plan option the group can vote on. Events link out to the event's own page.
- **Mood boards:** pick a few pictures and SeatAll turns them into a request.
- **Memory** of preferences, group habits and learned tastes.
- **Add to calendar:** a booked plan gives you a link and an `.ics` file.

## How it works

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

### The pieces

| Piece | What it is | Where |
|---|---|---|
| Web app | Expo (React Native), shipped as a web app | `apps/mobile` |
| API and agent | FastAPI, a LangGraph ReAct agent on Gemini (Vertex AI) | `apps/api` |
| Booking service | A demo provider with its own port, its own Postgres schema, role and migrations. SeatAll only talks to it over HTTP | `apps/fake_booking` |
| Events service | Pulls events from five sources into one deduplicated table that the app reads | `apps/events` |
| Database | PostgreSQL with pgvector: local Docker now, Cloud SQL later. No Firestore | schemas `public`, `langgraph`, `booking`, `events` |
| Live chat | Server-Sent Events plus Postgres LISTEN/NOTIFY | in the API |

### Where events come from

Events have their own service so that a flaky source can never slow down a chat. Nothing is fetched while someone is asking a question. The agent reads a table that a separate ingest fills.

| Source | What it gives us | How we get it |
|---|---|---|
| SeatGeek | Ticketed concerts, sports, comedy and theatre with exact times and prices | Its public API |
| Choose Chicago | Festivals, museums, exhibits and cultural events, some marked free | Its public events API |
| Grok (X posts) | Pop-ups, free food and other things announced on X | Grok's X search (a paid API), run by hand |
| Luma | Community events and meetups | Luma's MCP server, signed in once as the SeatAll account |
| Muse | Events people share from Instagram and Facebook | A webhook that Muse posts to |

Each source keeps its own table with the raw data, and a compile step merges them into one table of unique events (same day, same place, similar title). Because the compile only reads what is already stored, a rule change costs nothing, even for the paid source. The details are in [`docs/events/`](docs/events/README.md).

## What was hard

**Keeping the agent honest about money and other people.** A chat model will happily say "booked!" because that is what the conversation wants. So the dangerous actions are guarded in code, not in the prompt: booking, cancelling, moving or handing over a plan all go through a stored pending action that only a clear yes from the right person completes. The agent can describe the summary, but it can't skip it.

**Group privacy.** The group has to see what it needs to plan ("one vegetarian, budget $$") without learning who it is. Calendars give us free or busy and nothing else. The availability match on an event is a count, never a name. What someone says about a friend applies to that plan only and never changes the friend's profile.

**One memory per plan.** A chat can hold several plans, and a single memory for the whole chat would mix them up. So every plan gets its own thread, and the plan's facts are re-read from the database on every step instead of being remembered from the conversation.

**Two clocks.** "Tomorrow" means the user's calendar. "7pm" means the restaurant's clock. A person planning a Chicago dinner from another time zone breaks any code that mixes them up, so the server owns both and the model can't override either.

**When the restaurant cancels.** The booking service is a separate system, so SeatAll has to notice a cancellation on its own side, put the plan back to planning, tell the group, and offer another table.

**The same event from three places.** A show can appear on SeatGeek, on Choose Chicago and in an X post, with slightly different titles and times. Matching on day, place and title merges those, but two listings from one source are never merged, so a matinee and an evening show stay what they are.

## How we check that it works

- **Automated tests.** More than 1,200 across the API, the booking service and the events service. Many of them run against a real Postgres database instead of mocks.
- **Agent scenarios.** Scripted conversations played through real Gemini, to catch the agent doing something it shouldn't (`make eval-scenarios`).
- **Routing.** SeatAll first works out what kind of outing a message is about. On a labeled set of 126 requests, run three times each, it picked the right restaurant level every time, with a median of 89 ms per call. With routing on, the scenario suite passed 63 of 63; with it off, 62 of 63.
- **People.** A written acceptance plan ([`docs/QA_TEST_PLAN.md`](docs/QA_TEST_PLAN.md)) with a "3 Girls" happy path and three more scenarios, run by two people in two browsers. For the events, [`docs/events/TESTING.md`](docs/events/TESTING.md) is a checklist for teammates.

## Your data

- **The group sees summaries, never one person's details.** SeatAll says "one vegetarian, budget $$", not who. One person's profile is never quoted to the group.
- **What someone says about a friend never changes the friend's profile.** "Jen hates mushrooms" applies to that plan only.
- **Your profile changes only when you say so.** Something clear and lasting ("I'm vegetarian") is saved. Something vague ("I'm trying to eat less meat") becomes a "Save to profile?" suggestion you accept or dismiss.
- **Calendars.** SeatAll asks Google only for free/busy, never titles or details, and busy times are not stored. Your calendar token is stored encrypted. You choose which calendars count and can disconnect at any time.
- **You can see what SeatAll remembers about you and delete its notes.**
- **Booking is guarded.** Only the organizer can book, you confirm explicitly, and cancellation fees are shown before you agree.

## Run it yourself

**1. Install:** Docker Desktop, Python 3.12 (`brew install python@3.12`), Node 22 or newer for the web app (`brew install node@22`), and the Google Cloud CLI (`brew install --cask google-cloud-sdk`).

**2. Log in to Google for Gemini.** Each person does this themselves:

```bash
gcloud auth application-default login
gcloud auth application-default set-quota-project <GCP_PROJECT_ID>
```

**3. Build and fill the local database** from the repo root:

```bash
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

`make status` shows what is running. Then open the web app, pick a test person, and try:

```text
@SeatAll plan dinner for the three of us next Saturday at 7pm, Italian
```

Open a second browser as someone else to see the group side. The seeded groups are Wine Thursday, SeatAll Team, Veg Friends and Booking UI Test.

## Commands

| Command | What it does |
|---|---|
| `make help` | List every command |
| `make test` | The booking service tests, then the API tests |
| `make test-db`, `make test-booking`, `make test-events` | Only the API's database tests, the booking service's, or the events service's (they use the `seatall_test` database, which is wiped) |
| `make migrate` | Apply migrations for every service and create the memory tables |
| `make seed`, `make fresh` | Load the 12 people and 4 demo groups (`ARGS=--all-groups` loads the 17 scenario groups the tests use) / rebuild the local schema from scratch and seed it |
| `make reset-demo` | Delete all local plans, chats and groups and reload the 4 groups. Keeps people, preferences and calendars (asks first) |
| `make demo` | Get a machine ready for a demo: database up, migrated, demo groups reset (asks first), demo events loaded. Then start the API, booking service and web app |
| `make seed-events` | About 24 made-up demo events dated from today, local only, no API calls (handy when you don't want to run the real sources) |
| `make e2e` | Browser end-to-end tests (Playwright) against the running API and web app. They create and remove their own "E2E …" data |
| `make ingest SOURCE=…`, `make compile`, `make embed` | Fetch one events source, rebuild the events table from what is stored (free), give events their vectors |
| `make mood Q="cozy date night"` | Try a mood on the stored events |
| `make psql`, `make psql-events` | Open a SQL shell on the database / on the events schema |
| `make db-reset` | Delete all local data and start fresh (asks first) |

## Configuration

Names only. The values come from the team lead, and `.env.example` has defaults and comments. The settings are in `apps/api/.env`.

| Setting | Purpose |
|---|---|
| `DATABASE_URL`, `TEST_DATABASE_URL` | The local development and test databases |
| `GCP_PROJECT_ID`, `GCP_LOCATION`, `GEMINI_MODEL` | Gemini on Vertex AI (also used for embeddings) |
| `GOOGLE_PLACES_API_KEY` | Restaurant search |
| `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` | Connecting Google Calendar |
| `BOOKING_PROVIDER_URL`, `BOOKING_PROVIDER_KEY` | Where the booking service runs (default `http://localhost:8090`) and the service key it requires (empty locally) |
| `EVENTS_READER_DATABASE_URL` | The read-only database role the agent uses for events (the local default works) |
| `SEATALL_DEMO_TOOLS` | `true` lets the demo button make a restaurant cancel a booking |
| `SEATALL_MAX_TOOL_CALLS`, `SEATALL_CONTEXT_MESSAGES` | Limits per agent run: tool calls, and recent messages shown to the model |
| `SEATALL_KMS_KEY`, `SEATALL_ENV` | Production only: encrypt calendar tokens with Cloud KMS; `prod` refuses the local key |
| `LANGSMITH_*` | Optional agent tracing |

The booking service has its own settings in `apps/fake_booking/.env.example`, and the events service in `apps/events/.env.example`; locally the defaults are enough. **Never commit** `.env`, `accounts.local.json` or the key file (they are git-ignored), and never put a real email address in a committed file, test, doc or commit message.

## How we work

The full working agreement is in [`docs/ROLLOUT_PLAN.md`](docs/ROLLOUT_PLAN.md). In short:

- Plan before code. Small steps, one rollout step at a time.
- Tests pass first, then review. Show the diff and the results, and wait for an explicit "approved, commit".
- Never push or touch GCP (Cloud SQL, Cloud Run, secrets, IAM) without separate, explicit approval.
- Conventional Commits with a scope (`feat(api): …`), a body that explains why, ending in `Plan step: S<n>`. No merge commits: rebase unpushed work onto `origin/master`.
- Update the docs in the same commit when a decision or the schema changes.

## Docs

Start at [`docs/README.md`](docs/README.md). The ones you'll use most:

| Doc | Read it for |
|---|---|
| [`ARCHITECTURE.md`](docs/ARCHITECTURE.md) | How the system fits together, and the decision log |
| [`DATA_MODEL.md`](docs/DATA_MODEL.md) | Every table and column (source of truth for the schema) |
| [`MEMORY.md`](docs/MEMORY.md) | What SeatAll remembers, for how long, and the privacy rules |
| [`AGENT_DESIGN.md`](docs/AGENT_DESIGN.md) | How the agent and its guarded tools work |
| [`ROLLOUT_PLAN.md`](docs/ROLLOUT_PLAN.md) | The build plan and what is done |
| [`QA_TEST_PLAN.md`](docs/QA_TEST_PLAN.md) | Acceptance scenarios and the results log |
| [`events/`](docs/events/README.md) | The events service: design, build plan, testing checklist |

## Troubleshooting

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
| Tests fail with "database not reachable" | Run `make db-up` |

</details>

## Team

Minhae, Anu, Beste and Alberto, at the University of Chicago.

| Who | What they own |
|---|---|
| Minhae | Project manager, and the mood board |
| Anu | The database, memory, events and deployment |
| Beste | The agent and the app |
| Alberto | The booking service, and the Luma and Muse event sources |
