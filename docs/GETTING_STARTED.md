# Getting started: run SeatAll yourself

[← Back to the README](../README.md)

Setup, every command, configuration, tests, how the team works, and troubleshooting.

## Run it yourself

**1. Install:** Docker Desktop, Python 3.12 (`brew install python@3.12`), Node 22.13 or newer for the web app (`brew install node@22`), and the Google Cloud CLI (`brew install --cask google-cloud-sdk`).

**2. Log in to Google for Gemini.** Each person does this themselves:

```bash
gcloud auth application-default login
gcloud auth application-default set-quota-project <GCP_PROJECT_ID>
```

**3. Build and fill the local database** from the repo root:

```bash
git clone https://github.com/anuradharakh/seatall.git
cd seatall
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
# or, with no API calls at all:
make seed-events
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

Optional: `make triggers` for nudges, `make webhook` for Muse. `make status` shows what is running. For a demo machine, `make demo` does the setup in one go. Then open the web app, sign in with a teammate's email and the shared `SEATALL_PASSWORD` (set it in `apps/api/.env` first, then `make seed`), and try:

```text
@SeatAll plan dinner for the three of us next Saturday at 7pm, Italian
```

Open a second browser as someone else to see the group side. The seeded groups are Wine Thursday, SeatAll Team, Veg Friends and Booking UI Test.

---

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
| `make seed-events` | About 24 made-up demo events dated from today, local only, no API calls |
| `make e2e` | Browser end-to-end tests (Playwright) against the running API and web app. They create and remove their own "E2E …" data |
| `make ingest SOURCE=…`, `make compile`, `make embed` | Fetch one events source, rebuild the events table from what is stored (free), give events their vectors |
| `make mood Q="cozy date night"` | Try a mood on the stored events (`ARGS=--all` runs the eight starter moods) |
| `make webhook` | Start the Muse webhook on port 8097 (expose it with ngrok; `cd apps/events && python -m scripts.muse_show_urls <ngrok url>` prints each person's URL) |
| `make triggers` | Event-driven nudges, a pass every 30 seconds (`ARGS=once`; `ARGS="once --advance-hours 25"` to fast-forward) |
| `make eval-validate` | Check every agent scenario file (no Gemini, no Jev, no database) |
| `make eval-scenarios` | Play the agent scenarios through real Gemini on the test database (`ONLY=…`, `REPEATS=n`, `ROUTING=off/shadow/on`) |
| `make eval-routing`, `make eval-yes` | Measure outing routing and the booking yes check against their labeled sets, with real Jev |
| `make psql`, `make psql-events` | Open a SQL shell on the database / on the events schema |
| `make db-reset` | Delete all local data and start fresh (asks first) |

---

## Configuration

Names only. The values come from the team lead, and `.env.example` has defaults and comments. The settings are in `apps/api/.env`.

| Setting | Purpose |
|---|---|
| `DATABASE_URL`, `TEST_DATABASE_URL` | The local development and test databases |
| `GCP_PROJECT_ID`, `GCP_LOCATION`, `GEMINI_MODEL`, `GEMINI_LOCATION`, `GEMINI_THINKING` | Gemini on Vertex AI; default model `gemini-4-hydrogen` on the `global` endpoint (`GEMINI_LOCATION`) at `low` reasoning (`GEMINI_THINKING`); `GCP_LOCATION` is the region for embeddings |
| `SEATALL_LLM_TIMEOUT_SECONDS`, `SEATALL_LLM_RETRIES` | Give up on a Gemini call after 60 s, retry twice |
| `GOOGLE_PLACES_API_KEY` | Restaurant search |
| `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`, `GOOGLE_OAUTH_REDIRECT_URI` | Connecting Google Calendar |
| `BOOKING_PROVIDER_URL`, `BOOKING_PROVIDER_KEY` | Where the booking service runs (default `http://localhost:8090`) and the service key it requires (empty locally) |
| `EVENTS_READER_DATABASE_URL` | The read-only database role the agent uses for events (the local default works) |
| `SEATALL_DEMO_TOOLS` | `true` lets the demo button make a restaurant cancel a booking |
| `SEATALL_MAX_TOOL_CALLS`, `SEATALL_CONTEXT_MESSAGES` | Limits per agent run: tool calls (8), and recent messages shown to the model (24) |
| `SEATALL_SCOUT_CANDIDATES` | How many top places Venue Scout checks for a table (5) |
| `SEATALL_KMS_KEY`, `SEATALL_ENV` | Production only: encrypt calendar tokens with Cloud KMS; `prod` refuses the local key |
| `LANGSMITH_*` | Optional agent tracing |
| `JEV_API`, `SEATALL_JEV_MODEL` | The Jev key and model (`jev-1.13.0`). Without a key, every Jev feature falls back to the rules |
| `SEATALL_ROUTING`, `SEATALL_ROUTING_THRESHOLD`, `SEATALL_ROUTING_SPECIFIC` | Outing routing: `on` (default), `shadow` (label and log only) or `off`; thresholds 0.6 and 0.85 |
| `SEATALL_GATE`, `SEATALL_GATE_THRESHOLD` | The speak gate for untagged messages (`off` to disable; 0.6) |
| `SEATALL_YES_GATE`, `SEATALL_YES_THRESHOLD` | The Jev yes check for guarded actions (`off` = rules only; 0.85) |
| `SEATALL_OFFER`, `SEATALL_OFFER_THRESHOLD` | The once-a-week plan offer (`off` to disable; 0.7) |
| `SEATALL_REPLY_CLASSIFIER` | Shadow reply classifier: `off` (default), `regex` or `jev` |
| `SEATALL_TRIGGER_*`, `SEATALL_NWS_USER_AGENT`, `SEATALL_WEATHER_CACHE_MINUTES` | Nudge timing and limits, and the weather service |

The booking service has its own settings in `apps/fake_booking/.env.example`. The events service has its own in `apps/events/.env.example`: `SEATGEEK_CLIENT_ID`, `XAI_API_KEY` and `XAI_MODEL` (Grok), `GROK_SPEND_CAP_USD`, `GROK_COOLDOWN_SECONDS`, `GROK_HANDLES` (the trusted X accounts), `GROK_TOOLS`, `EVENTS_SCOPE`, `EVENTS_RADIUS_MILES`, `EVENTS_MIN_DAYS_AHEAD`, `EVENTS_SECRETS`, and `LUMA_MCP_URL`, `LUMA_CLIENT_METADATA_URL`, `LUMA_CALLBACK_PORT`. Locally the defaults are enough for everything except the paid and signed-in sources.

**Never commit** `.env`, `accounts.local.json` or the key file (they are git-ignored), and never put a real email address in a committed file, test, doc or commit message.

---
---

## Testing

```bash
make test             # booking service, then API tests (needs make db-up)
make test-db          # API database tests only
make test-booking     # booking service only
make test-events      # events service only
make e2e              # Playwright; start make api, make booking and make web first
make eval-validate    # every scenario file, no model or database
make eval-scenarios   # scenarios through real Gemini
make eval-routing     # routing accuracy with real Jev
make eval-yes         # yes-check accuracy with real Jev
```

- **Automated tests.** 971 test functions (55 of them parametrized into several cases each) across the API, the booking service and the events service. Many run against a real Postgres database instead of mocks. Tests never call Jev (`SEATALL_GATE=off` in `tests/conftest.py`).
- **Agent scenarios.** 47 scripted conversations played through real Gemini, to catch the agent doing something it shouldn't.
- **People.** A written acceptance plan ([`docs/QA_TEST_PLAN.md`](QA_TEST_PLAN.md)) with a "3 Girls" happy path and three more scenarios, run by two people in two browsers. For the events, [`docs/events/TESTING.md`](events/TESTING.md) is a checklist for teammates.

---

## How we work

The full working agreement is in [`docs/ROLLOUT_PLAN.md`](ROLLOUT_PLAN.md). In short:

- Plan before code. Small steps, one rollout step at a time.
- Tests pass first, then review. Show the diff and the results, and wait for an explicit "approved, commit".
- Never push or touch GCP (Cloud SQL, Cloud Run, secrets, IAM) without separate, explicit approval.
- Conventional Commits with a scope (`feat(api): …`), a body that explains why, ending in `Plan step: S<n>`. No merge commits: rebase unpushed work onto `origin/master`.
- Update the docs in the same commit when a decision or the schema changes.

---
---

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
| SeatAll ignores untagged messages | `JEV_API` is missing or `SEATALL_GATE=off`: it answers only when tagged |
| Tests fail with "database not reachable" | Run `make db-up` |

</details>
