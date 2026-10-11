# SeatAll

**SeatAll plans group outings so friends don't have to.** Friends chat in a group, the planner (`@SeatAll`) finds places that fit everyone, the group votes, and the person organizing books the table.

A University of Chicago capstone project. This repository is the production system (target: Google Cloud); today it runs locally.

> **Which part should I read?**
> **[Part 1: For everyone](#part-1--for-everyone)** explains what SeatAll does, who can do what, what works today, and how your data is treated.
> **[Part 2: For developers](#part-2--for-developers)** covers setup, architecture, commands, testing and how we work.

---

# Part 1 — For everyone

## What SeatAll does

Planning a dinner for six people usually means a long group chat: who's free, who eats what, where, then someone has to book it. SeatAll does the legwork inside the chat.

1. **Chat in a group.** Friends talk as normal. Mention **@SeatAll** when you want help ("find us an Italian place next Saturday at 7").
2. **SeatAll plans.** It works out who is coming, remembers what each person likes and can't eat, checks when everyone is free, and finds real restaurants (Google Places) ranked by how well they fit the whole group, with the reasons.
3. **Everyone answers.** People say they're in or can't make it. If someone says "can't make it, can we do Sunday?", that's a *suggestion* the organizer decides on, not a no.
4. **The group votes.** Each person can vote for one option and change their mind. The most-voted option is highlighted.
5. **The organizer books.** Only the plan's organizer sees **Book**. SeatAll checks the table is really open, shows any cancellation fee first, and asks for an explicit yes. The organizer can also cancel (fee shown first) or move the plan.
6. **SeatAll remembers.** When someone says "I hate sushi" it goes on their profile. When a plan is finished, SeatAll learns habits ("this group usually goes out on Fridays") for next time.

## Who can do what

| Role | What they can do |
|---|---|
| **Member** | Chat, answer a plan, vote, suggest a change, say when they're free, add friends, join groups, connect a calendar |
| **Group admin** | Everything a member can, plus creates the group (from their friends). One admin per group |
| **Plan organizer** | Everything a member can, plus books, cancels, moves the plan, edits its details and hands it to someone else. One organizer per plan, usually whoever started it; only they see **Book** |

Votes are advice, not a rule: the most-voted option is highlighted, but the organizer decides.

## What works today (October 2026)

| Area | Status |
|---|---|
| Group chat with live messages, friends, creating groups | Working |
| Planning with `@SeatAll`: who's coming, preferences, restaurant search and ranking | Working |
| Voting, "I'm in / can't make it", suggesting a change, rescheduling, handing over, cancelling a plan | Working |
| Finding a time: from calendars, from times people type in, or from their usual preferred times | Working |
| Booking and cancelling | Working, but against a **demo booking provider**: no real reservation is made with a restaurant |
| Memory of preferences, group habits and learned tastes | Working |
| Google Calendar connection (shows only when you're busy) | Working while the app is in Google's *testing* mode (connections expire weekly and need reconnecting) |
| Real sign-in | **Not yet.** For now you pick a test person at the start |
| Running in the cloud for the whole team | **Not yet.** Everything runs on a developer's laptop; cloud deployment is planned |
| Invite links for friends without an account, events, bell/notification screen, importing contacts | **Not yet** (planned) |
| Starting a plan from plain chat without typing `@SeatAll` | **Not yet** |

## Your data and privacy

- **The group sees summaries, never one person's details.** SeatAll says "one vegetarian, budget $$", not who it is. One person's profile is never quoted to the group.
- **What someone says about a friend never changes the friend's profile.** "Jen hates mushrooms" applies to that plan only.
- **Your profile changes only when you say so.** Something clear and lasting ("I'm vegetarian") is saved; something vague ("I'm trying to eat less meat") becomes a "Save to profile?" suggestion you accept or dismiss.
- **Calendars:** SeatAll asks Google only for *free/busy*, never event titles or details, and busy times are not stored. Your calendar token is stored encrypted. You choose which calendars count and can disconnect any time.
- **You can see what SeatAll remembers about you and delete its notes.** This works through the API today; a screen for it is planned.
- **Booking is guarded:** only the organizer can book, you must confirm explicitly, and cancellation fees are shown before you agree.

## Trying it and testing it

Ask the team for access to a running copy, or run it yourself (Part 2). Testers should follow the scenarios in [`docs/QA_TEST_PLAN.md`](./docs/QA_TEST_PLAN.md): the "3 Girls" happy path (TEST_001) and scenarios A, B and C, with two people in two browsers. Log what you find in section 7 of that file.

A message to try in a group chat:

```text
@SeatAll plan dinner for the three of us next Saturday at 7pm, Italian
```

---

# Part 2 — For developers

## Stack

| Layer | Technology |
|---|---|
| App | Expo (React Native) shipped as a **web** app |
| API | FastAPI (Python 3.10+, 3.12 recommended) |
| Agent | LangGraph ReAct agent, Gemini on Vertex AI; one memory per plan |
| Data | **PostgreSQL only** (local Docker, Cloud SQL in production) with pgvector; no Firestore |
| Live chat | Server-Sent Events + Postgres LISTEN/NOTIFY |
| Places | Google Places API |
| Booking | `apps/fake_booking`: a separate demo provider on its own port |

```text
Web app ──► FastAPI ──► ReAct agent (Gemini) ──► tools ──► Google Places · demo booking provider
              │                 │
              │                 └─ memory: LangGraph checkpoints (per plan) · notes store (pgvector)
              └─ Postgres: users, groups, plans, votes, bookings, messages, memory tables
   ▲ live messages: Postgres NOTIFY → every API instance → open browser streams (SSE)
```

The database is the source of truth. The agent re-reads plan facts from it on every step and never relies on old chat for them; the tools enforce the rules (only the organizer books, ids come from the server, never the model).

## Repo layout

```text
apps/api            FastAPI app, agent, tools, persistence, migrations, seed, tests
apps/mobile         Expo app (served as a web app)
apps/fake_booking   Demo booking provider (separate service, own venv)
apps/mcp            Archived: don't touch
docs/               Design docs and the build plan (start at docs/README.md)
Makefile            Everything you run day to day (`make help`)
```

## Set up your machine (new teammate)

**1. Install:** Docker Desktop · Python 3.12 (`brew install python@3.12`) · Node 20 for the web app (`brew install node@20`, add `/opt/homebrew/opt/node@20/bin` to your PATH) · Google Cloud CLI (`brew install --cask google-cloud-sdk`).

**2. Log in to Google for Gemini** (each person does this themselves):

```bash
gcloud auth application-default login
gcloud auth application-default set-quota-project <GCP_PROJECT_ID>
```

**3. Build and fill the local database** (from the repo root):

```bash
make setup      # Python venv + requirements; also creates apps/api/.env and the accounts file if missing
make db-up      # local Postgres 16 + pgvector in Docker, waits until healthy
make migrate    # all tables + agent memory tables
make seed       # 12 test people + 4 groups (Wine Thursday, SeatAll Team, Veg Friends, Booking UI Test), empty chats (safe to re-run)
make reset-demo # start over: delete all local plans, chats and groups, reload the 4 groups (keeps people and calendars; asks first)
make test       # everything should pass
```

**4. Add your private values.** These are *not* in git, on purpose:

| File | What it holds | How you get it |
|---|---|---|
| `apps/api/.env` | Keys and settings (see the table below). `make setup` creates it from `.env.example` | Ask the team lead for the real values over a private channel (password manager), never by email, chat or git |
| `apps/api/seed/accounts.local.json` | Which Google account belongs to each test person (`alberto`, `anu`, `beste`, `minhae`, `sam`). `make accounts` creates it from the example | Leave it as is to use the shared `seatall.test.*` accounts, or edit it to your own accounts, then `make seed` |
| `apps/api/.local_encryption_key` | Local key for encrypting calendar tokens | Created automatically on first use; belongs to your machine only |

Everyone's database gets the **same** people and groups with the same ids (they are derived from the handle), so teammates see consistent data. Plans, votes and notes you create stay on your machine. After pulling new code, run `make migrate` again.

**5. Run it** (three terminals):

```bash
make api        # API on http://localhost:8080
make booking    # demo booking provider on http://localhost:8090
make web        # web app on http://localhost:19006 (Expo's Metro manifest is on :8081)
```

`make status` shows what is running.

## Everyday commands

| Command | What it does |
|---|---|
| `make help` | List every command |
| `make test` / `make test-db` | All API tests / only the database tests (they use the separate `seatall_test` database, which is wiped) |
| `make migrate` | Apply migrations and create the memory tables |
| `make seed` / `make fresh` | Load test data (idempotent) / rebuild the local schema from scratch and seed it |
| `make accounts` | Create the accounts file from the example if missing |
| `make db-check` / `make psql` | Check the database / open a SQL shell |
| `make db-reset` | **Delete** all local data and start fresh (asks first) |

## Configuration (`apps/api/.env`)

Names only; values come from the team lead. `.env.example` has defaults and comments.

| Setting | Purpose |
|---|---|
| `DATABASE_URL`, `TEST_DATABASE_URL` | Local development and test databases |
| `GCP_PROJECT_ID`, `GCP_LOCATION`, `GEMINI_MODEL` | Gemini on Vertex AI (also used for embeddings) |
| `GOOGLE_PLACES_API_KEY` | Restaurant search |
| `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` | Connecting Google Calendar |
| `BOOKING_PROVIDER_URL` | Where the demo booking provider runs (default `http://localhost:8090`) |
| `SEATALL_MAX_TOOL_CALLS`, `SEATALL_CONTEXT_MESSAGES` | Limits per agent run: tool calls, and recent messages shown to the model |
| `SEATALL_KMS_KEY`, `SEATALL_ENV` | Production only: encrypt calendar tokens with Cloud KMS; `prod` refuses the local key |
| `SEATALL_USE_AGENT` | `false` switches to the fallback pipeline (same Postgres memory, no demo-provider booking) |
| `LANGSMITH_*` | Optional agent tracing |

**Never commit** `.env`, `accounts.local.json` or the key file (they are git-ignored), and never put a real email address in any committed file, test, doc or commit message.

## How we work

The full working agreement is in [`docs/ROLLOUT_PLAN.md`](./docs/ROLLOUT_PLAN.md). In short:

- **Plan before code.** Small steps, one rollout step (S1 to S20) at a time.
- **Tests pass, then review.** After each step, show the diff and test results and wait for an explicit "approved, commit".
- **Never push or touch GCP** (Cloud SQL, Cloud Run, secrets, IAM) without separate explicit approval.
- **Conventional Commits** with a scope (`feat(api): …`), a body that explains *why*, ending in `Plan step: S<n>`. No merge commits: rebase unpushed work onto `origin/master`.
- **Update the docs in the same commit** when a decision or the schema changes.

## Docs

Start at [`docs/README.md`](./docs/README.md). The ones you will use most:

| Doc | Read it for |
|---|---|
| [`ARCHITECTURE.md`](./docs/ARCHITECTURE.md) | How the system fits together, plus the decision log |
| [`DATA_MODEL.md`](./docs/DATA_MODEL.md) | Every table and column (source of truth for the schema) |
| [`MEMORY.md`](./docs/MEMORY.md) | What SeatAll remembers, for how long, and the privacy rules |
| [`AGENT_DESIGN.md`](./docs/AGENT_DESIGN.md) | How the agent and its guarded tools work |
| [`ROLLOUT_PLAN.md`](./docs/ROLLOUT_PLAN.md) | The build plan S0 to S20 and what is done |
| [`QA_TEST_PLAN.md`](./docs/QA_TEST_PLAN.md) | Acceptance scenarios, P0/P1 cases, results log |

## Troubleshooting

| Symptom | Fix |
|---|---|
| `docker: command not found` | Open Docker Desktop, or fix your PATH |
| Gemini says `DefaultCredentialsError` | Run the two `gcloud auth application-default` commands above |
| `gcloud: command not found` after installing | Open a new terminal tab |
| Web app is blank at `:8081` | That port only serves Expo's manifest: use `http://localhost:19006` |
| Calendar connect says "Access blocked" | Your Google account must be listed under *Test users* in the Google Cloud console (Audience), and the app's scopes under *Data Access* |
| Calendar was connected last week and now asks to reconnect | Expected: in Google's testing mode connections expire after 7 days |
| New tables missing after `git pull` | Run `make migrate` |
| Tests fail with "database not reachable" | `make db-up` |
