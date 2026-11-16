# SeatAll — End-to-End Build Plan (Database, Memory, Group Chat, Deploy)

**Owner:** Anu, building with Claude. **Testing:** Beste, Alberto, Minhae ([`QA_TEST_PLAN.md`](./QA_TEST_PLAN.md)).
**Design:** [`DATA_MODEL.md`](./DATA_MODEL.md) v2 · [`AGENT_DESIGN.md`](./AGENT_DESIGN.md) · [`MEMORY.md`](./MEMORY.md) · [`ARCHITECTURE.md`](./ARCHITECTURE.md).
**Checkpoint:** team demo **Friday 2026-10-09** (§5).

---

## 1. Decisions this plan is built on

| # | Decision |
|---|---|
| 1 | **LangGraph ReAct agent** is the only agent (the fixed node pipeline and its flag were removed 2026-10-11) |
| 2 | **Group chat is in scope** — 1:1 chat with SeatAll, a group thread per plan, Friends-tab group chats. No MVP / later-phase split; only features the team cut in v9 stay out |
| 3 | **One environment: GCP prod.** The whole flow is proven on local Postgres first, then promoted to Cloud SQL once |
| 4 | **Postgres only** (Cloud SQL) — no Firebase, no Firestore. Live chat via SSE + Postgres LISTEN/NOTIFY |
| 5 | **Web app, serverless where possible:** Cloud Run, Cloud Tasks, Cloud Scheduler, Secret Manager, Vertex AI. Cloud SQL is the one always-on piece |
| 6 | Roles: group **admin** (one per group for now) + plan **organizer**. In-app alerts only (no push, no SMS) |
| 7 | **Friends:** `friends` table of one-sided adds (synced contacts or @handle), **no request/accept flow**; the **group admin creates groups** from their friends. Contacts: @handle / email search first, Google Contacts import later (proposed) |
| 8 | **Advisory voting:** one vote per participant per plan (changeable); SeatAll posts a "most popular" card and the organizer sees **Book** on the leading option; no deadline or automatic threshold |

---

## 2. Working agreement — review and approve every step

No step is committed without Anu's approval.

| # | Who | What |
|---|---|---|
| 1 | Claude | Builds the step on the feature branch |
| 2 | Claude | Reports: files changed and why, `git diff --stat`, the key parts of the diff, anything surprising |
| 3 | Claude | Gives the exact commands to check the step's gate locally |
| 4 | Anu | Runs the gate, reviews the diff (`git diff`), asks for changes if needed |
| 5 | Anu | Approves explicitly ("approved, commit") |
| 6 | Claude | Commits using **Conventional Commits** (author: anuradharakh), with the plan step at the end of the body — see below |
| 7 | — | **Nothing is pushed to GitHub and nothing is changed in GCP without a separate, explicit approval** |

Documentation changes follow the same rule.

**Commit messages — [Conventional Commits](https://www.conventionalcommits.org/)** (decision 2026-10-09):

```
<type>(<scope>): <what changed, imperative, lower case>

- details
Plan step: S<n> (docs/ROLLOUT_PLAN.md)
```

| Type | Use for | Example |
|---|---|---|
| `feat` | New functionality | `feat(chat): add live group messages over SSE` |
| `fix` | Bug fix | `fix(db): reset RSVPs to pending when the plan date changes` |
| `docs` | Documentation only | `docs(plan): add TEST_001 happy path` |
| `chore` | Tooling, config, dependencies | `chore(db): add local Postgres with docker-compose` |
| `test` | Tests only | `test(db): cover one vote per participant` |
| `refactor` | Code change with no behavior change | `refactor(api): move user lookups to repositories` |

Common scopes: `db`, `api`, `agent`, `chat`, `memory`, `web`, `infra`, `plan` (docs). Merge with rebase rather than merge commits for unpushed work.

---

## 3. How work moves from laptop to prod

```
build on local Postgres (Docker, pg16 + pgvector)
   → step gate passes locally → Anu reviews + approves → commit
   → … repeat for every step up to S10 (local acceptance)
   → S11: backup Cloud SQL → alembic upgrade head → LangGraph setup() → seed
   → re-run the acceptance scenarios against prod
After S11, every schema change: local gate → approval → backup → migrate prod.
```

| Rule | Why |
|---|---|
| Schema changes only through Alembic | Local and prod can't drift |
| Same migration files, seed script and LangGraph `setup()` in both places | Prod is rebuilt from version-controlled files, never copied from a laptop |
| Early empty-database check on Cloud SQL (S3) | GCP surprises (extensions, permissions, connectivity) found on day one |
| Backup before every prod migration | One environment means no second chance |
| Real user data never comes back to laptops | Privacy; Cloud SQL exports only for debugging |

---

## 4. The sequence

| Step | What | Depends on | Gate (done when) | Status |
|---|---|---|---|---|
| **S0** | Prep | — | Branch exists; `gcloud` points at the SeatAll project | Done |
| **S1** | Local Postgres | S0 | `docker compose up` → app connects; `alembic current` runs | Done |
| **S2** | Full schema | S1 | All tables from `DATA_MODEL.md` created; upgrade ↔ downgrade clean | Done |
| **S3** | Cloud SQL early check | S2 | Instance created; same migrations run on an **empty** prod database; extensions enabled | Not started (needs GCP approval) |
| **S4** | Seed data | S2 | Seed runs twice with no duplicates; no real emails | Done (default seed: 12 people, 4 demo groups) |
| **S5** | Repository layer, mocks removed | S4 | App behaves as before with data from Postgres; mocks only in test fixtures | Done |
| **S6** | Short-term memory | S5 | Restart mid-conversation → conversation continues; ReAct agent is the default | Done |
| **S7** | Plans, messages, booking + cancel through the agent tools | S6 | One planning chat creates plan, participants, options, messages; organizer books and cancels through `apps/fake_booking` | Done, incl. the web Book / Cancel buttons |
| **S8** | Group chat, live | S7 | Two browsers, two users, one thread: messages appear in < 1 s; `@SeatAll` replies once; non-member gets 403 | Done |
| **S9** | Long-term memory | S7 | "I hate sushi" changes the speaker's profile; a friend's statement doesn't; notes searchable by meaning | Done |
| **S10** | **Local acceptance** | S8, S9 | Happy path TEST_001 and scenarios A, B, C (`QA_TEST_PLAN.md` §2) pass on local Postgres | Pre-run done by Claude; the team's own two-browser run is open |
| **S11** | Promote to Cloud SQL | S10 | Backup → migrate → setup → seed; TEST_001 and scenarios A, B, C pass against prod | Not started (needs GCP approval) |
| **S12** | Login | S5 | Email + password (no Google sign-in); cookie sessions; user picker removed | **S12a done** (login API, `current_user`, seed: `app/security/{passwords,sessions,current_user}.py`, `app/routers/auth.py`). **S12c done** (the landing screen is the login form, `LoginScreen.tsx`, `authApi.ts`; the picker is gone; the browser tests sign in through the API). **S12b done** (every route reads the session cookie via `current_user_id` / `CurrentUser`; the old `user_id` URL parameter is off by default, never on in production, and `tests/db/test_routes_need_sign_in.py` fails for any route left open; the web sends the cookie on every request, the live stream included, and returns to sign-in on a 401). **S12d done** (`apps/api/scripts/create_accounts.py`, tests in `tests/db/test_create_accounts.py`: creates the five accounts, their private chat and friend rows in a fresh database; emails from the git-ignored `seed/accounts.local.json`; the password is typed twice, 12+ characters, never in `.env` or the shell history; re-runnable, a new password ends old sessions; run it against Cloud SQL after `make migrate`, on Anu's go-ahead). No Google sign-in (decided 2026-11-14: keep it simple, email and one shared password). |
| **S13** | Deploy on Cloud Run | S11, S12 | Web URL serves app + API from Cloud Run against Cloud SQL | Image and runbook ready; not deployed (needs GCP approval) |
| **S14** | Guests and invite links | S7, S13 | A non-member RSVPs through a link without an account | Not started |
| **S15** | Plan flows | S7, S8 | RSVP, "Suggest a change", organizer hand-off, reschedule, availability slots, chat ↔ wizard on one plan | Done (web screens for RSVP / suggestions are not built) |
| **S16** | Calendar in Postgres + Google Contacts import | S12 | Tokens encrypted with KMS; selected calendars; reconnect banner; contacts matched to existing users only | S16a, S16b done; S16c (Contacts import) not built |
| **S17** | Luma events | S7 | Events appear as options; registration status per person | Not started |
| **S17b** | Events (ingest service + `search_events` tool) | S7, S8 | **A2A dropped (2026-10-19).** `apps/events` ingests five sources into `events.seatall_events` (built, branch `events`); the main app reads it through the read-only role `events_reader` (decided 2026-10-28) in a `search_events` tool; events are votable options with a ticket link. Design: [`events/DESIGN.md`](./events/DESIGN.md) | Ingest service done locally; the tool and the chat cards are the next branch |
| **S18** | Notifications and activity feed | S8 | Bell shows alerts live; feed shows plan history | Bell with real alerts done (polled); activity feed not built |
| **S19** | Background jobs and data lifecycle | S9, S13 | Hold expiry, reminders, memory consolidation, retention, account deletion run on schedule | Not started |
| **S20** | CI/CD, evals, monitoring | S13 | Push to `master` tests + deploys; intent-parser eval runs; alerts on errors | Not started |
| **S21** | Group facilitation | S8, S15 | The agent reads and reports group consensus, votes and RSVPs only as the sender, warns before booking over pending people, nudges on plan events; every decision logged | Done (PR #9, merged) |
| **S24** | Prompt split, outing-type routing, scenarios, Venue Scout, weather | S21–S23 | Frozen rules apart from editable strategy; Jev labels the outing type for one ReAct agent; checkable scenarios; only bookable venues shown; weather nudges | S24a done (PR #20); S24b done (branch `feature/s24b-routing`) |
| **S23** | Speak gate | S21, S22 | In group and plan chats SeatAll answers requests meant for it without the tag, and stays quiet for chat between friends | S23a done (branch `fix/shared-chat-summary-privacy`) |
| **S22** | Conversation constraints and invites | S21 | What people ask for this outing survives roster changes; adding someone is confirmed, they are invited and both can open the shared plan chat | S22a–d done (PR #10, merged); S22e–f on branch `fix/resolve-person-names` |

---

**Booking service (separate plan, [`BOOKING_SERVICE_ROLLOUT_PLAN.md`](./BOOKING_SERVICE_ROLLOUT_PLAN.md)):** BK1–BK6 done locally; BK7 (deploy) and BK8 (demo readiness) wait for GCP approval.

**Status as of 2026-10-11.** Open next: login (S12); table availability checked before options are shown, with lunch/brunch slots; tagging friends in chat; letting the organizer book any option; cloud (S11, S13, BK7) once approved.

---

## 5. Friday checkpoint

The plan doesn't change for Friday — the demo shows how far along the sequence we are. Each step still goes through review and approval.

| Day | Target steps |
|---|---|
| Wed | S0, S1, S2 |
| Thu morning | S3, S4, S5 |
| Thu afternoon | S6, S7 |
| Thu evening | S8 |
| Fri morning | S9 if time; team runs the scenarios that are ready |

**Realistic Friday demo:** locally, two browsers as two users in the "SeatAll Team" group chat → `@SeatAll` plans dinner → organizer books → organizer cancels (scenarios A and C), with a server restart mid-chat to show short-term memory. Long-term memory (scenario B) if S9 is done; promotion to Cloud SQL (S11) follows once A, B and C pass.

---

## 6. Steps in detail

### S0 — Prep

- [ ] Branch `feature/postgres-memory` from `master`
- [ ] On your Mac: `gcloud config get-value project` shows the SeatAll project; `gcloud auth application-default login`
- [ ] Install Docker Desktop, `cloud-sql-proxy`, and a database GUI (TablePlus / DBeaver) or `psql`
- [ ] Project ID and region in `apps/api/.env` (never committed)

### S1 — Local Postgres

- [ ] `docker-compose.yml` at repo root: image `pgvector/pgvector:pg16`, port 5432, named volume, healthcheck
- [ ] `apps/api/.env`: `DATABASE_URL=postgresql+psycopg://seatall:seatall@localhost:5432/seatall`
- [ ] Packages: `sqlalchemy>=2`, `alembic`, `psycopg[binary]`, `psycopg-pool`, `langgraph-checkpoint-postgres`, `pgvector`
- [ ] `app/db/session.py`: engine + session factory from `DATABASE_URL` (pool, pre-ping)
- [ ] `alembic init migrations`; `env.py` reads `DATABASE_URL`
- [ ] Separate test database (`seatall_test`) created and dropped by the test fixture

### S2 — Full schema

- [ ] SQLAlchemy models in `app/db/models/` grouped like `DATA_MODEL.md` §2.1–2.7
- [ ] Migration `0001_initial`: extensions (`pgcrypto`, `citext`, `vector`) + **all tables**, CHECK constraints, FKs, unique and partial indexes (`DATA_MODEL.md` §2.12); `plans.selected_option_id` FK added last
- [ ] Downgrade written; test upgrade → downgrade → upgrade on an empty database

### S3 — Cloud SQL early check (empty database)

Run on your Mac, after approval:

```bash
gcloud services enable sqladmin.googleapis.com secretmanager.googleapis.com

gcloud sql instances create seatall-db \
  --database-version=POSTGRES_16 --edition=ENTERPRISE \
  --tier=db-g1-small --region=us-central1 \
  --storage-size=10GB --backup-start-time=08:00

gcloud sql databases create seatall --instance=seatall-db

PW=$(openssl rand -base64 24)
gcloud sql users create seatall_app --instance=seatall-db --password="$PW"
printf '%s' "$PW" | gcloud secrets create seatall-db-password --data-file=-

cloud-sql-proxy <PROJECT_ID>:us-central1:seatall-db --port 5433
```

- [ ] With the proxy running and `DATABASE_URL` on port 5433: `alembic upgrade head` succeeds, extensions created
- [ ] **No seed, no app traffic yet** — this only proves the schema works in prod
- [ ] Stop the instance until S11: `gcloud sql instances patch seatall-db --activation-policy=NEVER`

### S4 — Seed data

- [ ] `scripts/seed.py` + `seed/data.py`: Beste's **12 scenario personas** (brand-new user, two Sams, declined budget, declined everything, other timezone, stale prefs, …) mapped to v2 fields; **17 groups** (owner → admin); 3 group chats; one `group` conversation per group and one `assistant` conversation per user; `make seed` / `make fresh`
- [ ] Emails `<handle>@example.com`; `seed/accounts.local.json` (git-ignored) maps handles to **test Gmail accounts** for Calendar testing (seatall.test.alberto / anu / beste / minhae / sam)
- [ ] Upsert by handle → safe to run twice

### S5 — Repository layer, mocks removed

- [x] S5a: migration `0002` adds `groups.aliases` and structured `groups.norms` (resolution needs them)
- [ ] `app/data/directory.py`: users, preferences, friends and groups read from Postgres in the record shapes `resolution.py` already uses (`USERS`, `GROUPS`, plus the older `MOCK_USERS` / `MOCK_GROUPS` shapes), cached 30 s (`SEATALL_DIRECTORY_CACHE_SECONDS`). Plan and message tables get their reads/writes in S7
- [ ] IDs are UUID strings; the user picker lists users from Postgres (no legacy `user_001` map)
- [ ] Mock busy slots read from the dev-only fixture `seed/mock_calendars.json` (removed in S16)
- [x] All `app.data.mock_users` imports switched to `app.data.directory`; `mock_users.py` / `mock_groups.py` moved to `tests/fixtures/` (scenario tests load them with `directory.override()`)
- [x] `tests/db/test_directory.py`: the same scenarios (aliases, two Sams, declined fields, inferred norms, pending member) pass on seeded Postgres

### S6 — Short-term memory

- [x] `persistence/checkpoint.py`: `SqliteSaver` → `PostgresSaver` on a connection pool, tables in schema `langgraph` of the same database
- [x] Tables created by `scripts/setup_langgraph.py`, run by `make migrate` (and the Cloud SQL promotion), never at app start
- [x] `thread_id` = the conversation ID the client sends until the chat has a plan, then the plan's id (`plans.id`). (S7b first kept the chat id; reversed on 2026-10-10 by the plan-scoped memory step. `plans.thread_id` still records the chat.)
- [x] `main.py`: `os.getenv("SEATALL_USE_AGENT", "true")` — ReAct agent becomes the default
- [x] Remove `langgraph-checkpoint-sqlite`. (`seatall.db` held only Google Calendar tokens; S16a moved them to Postgres and removed SQLite from the code.)
- [x] `tests/db/test_checkpointer.py`: state survives a restart (new pool), threads are isolated

### S7 — Plans, messages, booking + cancel through the agent tools

- [x] Every user and agent message saved to `messages` in its conversation (S7a: `app/persistence/messages.py`; a private chat goes to the user's assistant conversation, a group chat to its group conversation)
- [x] (S7b) ReAct tools read and write the plan tables (`app/persistence/plans.py`; migration `0003` adds `plans.thread_id` so a chat finds its plan again): resolving participants upserts `plans` (`planning`) + `plan_participants`; ranking writes `plan_options` (`price_tier`, `match_score`, `match_reasons`, `snapshot`)
- [x] (S7c) Guardrails inside tools (`AGENT_DESIGN.md` §5, `app/services/booking_flow.py`): `check_table_availability` / `book_reservation` take a `plan_options.id` of the chat's own plan, the caller must be the organizer, and booking needs `confirmed=true` (the user's explicit yes) plus acceptance of any cancellation fee; IDs come from the request config, never the model; max 8 tool calls per turn (`SEATALL_MAX_TOOL_CALLS`; 15 rounds since 2026-11-09, with a repeat-call guard, `app/agents/repeat_guard.py`). The model-set `confirmed` flag no longer decides for book, cancel booking, cancel plan, reschedule or hand off: the server proposes and checks the person's own yes (`pending_actions`, 2026-10-10)
- [x] (S7c) Booking through `apps/fake_booking` (port 8090, `BOOKING_PROVIDER_URL`) writes `bookings` (hold ID, reservation ID, confirmation code, cancellation policy, idempotency key) and sets `plans.status = booked`. The booking phone (`booking_phone_e164`) is asked at the booking step unless the profile has one
- [x] (S7d: `cancel_booking` tool and `POST /api/plans/{id}/cancel?user_id=&confirm=`; without confirm it only previews) **Cancel booking:** organizer-only tool/endpoint → cancels at the provider, shows the cancellation policy/fee first, sets `bookings.status = cancelled` and `plans.status = cancelled`, posts a system message in the thread
- [x] (S7b) `GET /api/plans/{id}?user_id=` returns the plan from the database (participants only; real login is S12)

### S8 — Group chat, live

Uses `conversations` + `messages` from S2 — no schema change.

- [x] (S8a; group conversations for new groups arrive with S8d) Conversations: `group` per group, `plan` per plan once it has 2+ participants, `assistant` per user
- [x] (S8a, `app/chat/service.py` + `app/routers/chat.py`; `user_id` query param until S12) API: `POST /api/conversations/{id}/messages` (membership check, `client_msg_id` dedupe), `GET /api/conversations/{id}/messages?before=<id>` (history)
- [x] (S8b, `app/routers/stream.py`) Live: `GET /api/me/stream` (SSE) carries events for all the user's conversations; heartbeat every 25 s
- [x] (S8b, `app/chat/broker.py`, `app/chat/events.py`) Fan-out: after saving, `NOTIFY conversation_events` with IDs only; each server instance holds one LISTEN connection and forwards to its connected members
- [x] (S8b; the event id is the message id, so a message that commits out of id order can be missed on replay only) Reconnect: browser sends `Last-Event-ID`; server replays newer messages
- [x] (S8c, `app/chat/agent_runner.py`; the agent's venue picks arrive as an `options` card) Agent rule: runs only on `@SeatAll` or when an action is needed; one run per conversation at a time (Postgres advisory lock); agent gets `sender_user_id` so preferences apply to the speaker only
- [x] (S8a) Access: `group` → active members, `plan` → participants, `assistant` → owner; otherwise 403
- [x] (S8d, `app/social/service.py` + `app/routers/social.py`; also `GET /api/me`, `GET /api/me/friends`, `GET /api/me/groups`) Friends: `GET /api/users/search?q=` (by @handle or exact email, members only), `POST /api/me/friends` (`source = handle`), list = `friends` rows + shared-group members; no request/accept
- [x] (S8d) Groups: admin creates a group from their friends (`POST /api/groups` → creator is `admin`, members `active`, a `group` conversation created)
- [x] (S8e, `app/persistence/votes.py` + `POST /api/plans/{id}/votes`; each change posts a `vote` card in the plan thread, `GET /api/plans/{id}` returns `votes`, `my_vote` and, for the organizer, `book_option_ids`; the vote buttons themselves are S8f) Voting: options card with vote buttons; `POST /api/plans/{id}/votes` (accepted/pending participants only; upsert to change vote); live vote counts over the stream; "most popular" card when counts change and when everyone eligible has voted; **Book** on the leading option for the organizer only (each tied option on a tie)
- [x] (S8f, `apps/mobile`: `GroupChatScreen`, rebuilt `FriendsScreen`, `services/chatApi.ts`, `services/liveStream.ts`; the web app is at http://localhost:19006, Metro serves its manifest on :8081; Book on the leading option asks the agent via `@SeatAll`) Web screens: Friends tab (friends + groups, add friend, new group), chat with sender names, `@SeatAll` mention
- [x] (S8g, kept as a test: `tests/db/test_stream.py::test_a_post_on_one_server_reaches_a_member_connected_to_another`) **Builder check (Claude, once):** run a second API instance on another port and put one browser on it, to prove messages reach users connected to a different server (what Cloud Run does). Team testing just uses one URL in two browsers

### S9 — Long-term memory

- [x] (S9a, `app/memory/preferences.py` + the `remember_preference` tool; per-plan overrides feed `resolve_participants`; "unclear" statements create a suggestion row, accept/dismiss is S9b) Chat-stated preferences: permanent dislike → `cuisines_dislike` (removed from likes) with `field_meta.source = chat`; one-off → `plan_participants.plan_prefs`; about a friend → this plan only, `plan_prefs_source = stated_by_friend`
- [x] (S9b, `app/memory/suggestions.py`, `GET /api/me/suggestions`, `POST …/{id}/accept|dismiss`; Profile tab shows a "Save to profile?" card) `memory_suggestions` for unclear profile changes; accept / dismiss endpoints
- [x] (S9c, `app/memory/store.py` + `notes.py`, the `recall_memory` tool, `GET/DELETE /api/me/notes`; `make migrate` creates the store tables; recall threshold 0.78 calibrated on Vertex `text-embedding-005`, tunable with `SEATALL_RECALL_MIN_SCORE`; notes are written by consolidation, S9e) `PostgresStore` + pgvector with Vertex AI embeddings: `("user", id, "notes")`, `("group", id, "facts")`; agent reads top-k for accepted/pending participants only
- [x] (S9d, `app/memory/signals.py`, `python -m scripts.run_memory_jobs signals`, `GET /api/me/signals`; option rejection reasons wait for S15 because nothing records who rejected; the agent only sees counts via `recall_memory`) `user_signals` computed from RSVPs, selected options, rejection reasons, feedback, attendance
- [x] (S9e, `app/memory/consolidation.py`, `POST /api/plans/{id}/complete` (organizer, booked plans), `python -m scripts.run_memory_jobs consolidate <plan_id>`; notes touching a field someone declined to share are dropped in code) Consolidation runs after a plan completes (manual trigger until S19 wires Cloud Tasks)

### S10 — Local acceptance

- [ ] (pre-run by Claude on 2026-10-09 through the API with two simulated users: Scenarios A and C pass, B passes except B3, TEST_001 passes the steps that exist — see `QA_TEST_PLAN.md` §7; still needed: the team in two real browsers; TEST_001 steps T02/T04/T05/T07/T08 and B3 wait for S15) Team runs TEST_001 and scenarios A, B, C (`QA_TEST_PLAN.md` §2) locally: one URL, two browsers (or one incognito), two different users
- [ ] (P0 pre-run: all pass or are covered by automated tests except P0-02 (needs S11); P0-06, P0-11, P0-23 flagged in §7 for review) All P0 cases (`QA_TEST_PLAN.md` §3) pass
- [x] (pre-run rows logged; team rows go below them) Results logged in `QA_TEST_PLAN.md` §7

### S11 — Promote to Cloud SQL

- [ ] Start the instance: `gcloud sql instances patch seatall-db --activation-policy=ALWAYS`
- [ ] Backup: `gcloud sql backups create --instance=seatall-db`
- [ ] Through the proxy: `alembic upgrade head` → LangGraph `setup()` → `python scripts/seed.py`
- [ ] Run the app on your laptop against Cloud SQL; re-run TEST_001 and scenarios A, B, C
- [ ] (decided 2026-10-10) The demo booking provider gets durable state: see **Booking service (BK1–BK8)** below

### S12 — Login

- [ ] argon2id passwords, `user_sessions` with hashed refresh tokens, `HttpOnly` cookies, CSRF token, lockout
- [ ] Google sign-in via `users.google_sub` (no Firebase)
- [ ] Replace the user picker; remove the legacy-ID map from S4
- [ ] `password_reset_tokens` only if an email provider is available

### S13 — Deploy on Cloud Run

| Service | Role |
|---|---|
| `seatall-api` | FastAPI `/api` + static web build at `/`; `--add-cloudsql-instances`; `min-instances=1` during demos |
| `seatall-worker` | Same image; background jobs from Cloud Tasks / Scheduler (S19) |
| `seatall-fake-booking` | `apps/fake_booking`; in-memory → `max-instances=1` |

- [x] Dockerfile (multi-stage: web build → Python image): `apps/api/Dockerfile`, built from the repo root (`docker build -f apps/api/Dockerfile .`); the API serves the build with `app/web_static.py` (branch `feature/serve-web`, 2026-11-14)
- [ ] Service account with Cloud SQL Client, Secret Manager Secret Accessor, Vertex AI User
- [ ] Secrets from Secret Manager (`--set-secrets`)
- [ ] Google OAuth redirect URIs updated to the Cloud Run URL
- [ ] Once: run `seatall-api` with 2 instances and repeat the two-browser group chat check

### S14 — Guests and invite links

- [ ] `plan_invites` (hashed token, 7-day expiry) and `guests`; public RSVP page needs no account
- [ ] Guest RSVP creates `guests` + `plan_participants`; guest preferences in `plan_prefs`
- [ ] Booked / cancelled plan → link shows the final state, no RSVP; conversion to a user prefills the profile

### S15 — Plan flows

- [x] (S15a `POST /api/plans/{id}/rsvp` + `set_my_rsvp`; S15b `POST/GET /api/plans/{id}/suggestions`, `…/suggestions/{sid}/accept|dismiss`, `suggest_change` + `decide_suggestion` tools) RSVP endpoints (`pending` / `accepted` / `declined`), "Suggest a change" (`plan_suggestions`), organizer decides
- [x] (S15b `POST /api/plans/{id}/organizer`, `/reschedule`, `/cancel-plan`; tools `hand_off_plan`, `reschedule_plan`, `cancel_plan`; a reschedule resets everyone's RSVP to pending, a plan with a booking is cancelled together with it) Organizer hand-off, reschedule (`revision + 1`), cancel (everyone told)
- [x] (S15c `app/services/plan_availability.py`, `app/persistence/availability.py`, `PUT/GET /api/plans/{id}/availability`, tools `check_availability` (now plan-aware) and `offer_availability`; the calendar source is still the SQLite Google token until S16) `availability_slots` for members without a calendar and for guests; precedence: calendar → slots → preferred times → propose 2–3 times
- [x] (S15d `PATCH /api/plans/{id}` + `update_plan_details` / `set_plan_area` tools; every organizer edit takes `expected_version` and answers 409 when stale; version bumps on time, organizer, status, selected option, option list, roster and details — not on RSVPs or votes; no web "wizard" screen exists yet, only the API it will call) Chat and wizard edit the same plan; `plans.version` prevents silent overwrites

### S16 — Calendar in Postgres + Google Contacts import

- [x] (S16a: `app/persistence/calendar.py`, `app/security/crypto.py`; the KMS backend is built and unit-tested but switched on later with `SEATALL_KMS_KEY`, which needs a GCP key and your approval; development uses a local key) Move tokens from SQLite to `calendar_connections`, encrypted with Cloud KMS
- [x] (S16a: `GET/PUT /api/me/calendars`, Profile picker, banner on every screen) `selected_calendar_ids`; expired → `status = expired` → reconnect banner
- [x] (`app/security/oauth_state.py`: HMAC-signed, 10-minute state carrying the user id; the callback takes the user only from a verified state; binding it to the browser session comes with S12; `SEATALL_OAUTH_STATE_SECRET` is required in production) OAuth `state` tied to the signed-in user
- [x] Free/busy-only scope (`calendar.freebusy` + `calendar.calendarlist.readonly`, no `include_granted_scopes`; the callback checks both were approved; `free_busy` keeps only start and end). **Google console, done by the project owner (not in the repo):** Google Auth Platform → *Data Access* → add those two scopes; → *Audience* → keep Publishing status "Testing" and add every test Gmail account under *Test users*. Anyone who connected earlier must reconnect once (their old token has the broader scope). In Testing mode refresh tokens expire after 7 days, which is what the reconnect banner is for
- [ ] Google Contacts import (proposed): user connects Google, SeatAll matches contact emails to existing users, writes `friends` rows with `source = contacts`; contact list itself never stored; needs `contacts.readonly` (Google review to go public, Testing mode for the capstone)

### S17 — Luma events

- [ ] Luma results as `plan_options` (`source = luma`, `price_tier`, capacity/approval in snapshot)
- [ ] `event_registrations` per participant; sign-up link hand-off; sold-out and approval flags before the group commits

### S18 — Notifications and activity feed

- [ ] Write `notifications` on invite, RSVP change, suggestion, ready to book, booking, cancellation, reminders
- [ ] Delivered live over the S8 stream as `notification` events; bell badge; batching for large groups
- [ ] `activity_events` written for every plan action; feed screen

### S19 — Background jobs and data lifecycle

| Job | Trigger |
|---|---|
| Booking hold expiry | Cloud Tasks at `hold_expires_at` |
| RSVP reminders | Cloud Tasks |
| Memory consolidation | Cloud Tasks when a plan completes |
| `user_signals` recompute, signal decay | Cloud Scheduler nightly |
| Checkpoint pruning (30 days after close) | Cloud Scheduler nightly |
| Notifications cleanup (90 days), guest cleanup (30 days), unused memories (12 months) | Cloud Scheduler |
| Account hard delete (30 days after soft delete) | Cloud Scheduler |

### S20 — CI/CD, evals, monitoring

- [ ] GitHub Actions: tests (Postgres service container) on every PR; deploy to Cloud Run on merge to `master` (Workload Identity Federation)
- [ ] Migrations run as a Cloud Run job before each deploy, after an automatic backup
- [ ] Intent-parser eval (fixed date, ~40 cases) on demand / nightly
- [ ] LangSmith tracing with `plan_id`, `conversation_id`; structured JSON logs; Cloud Monitoring alerts on 5xx and DB connection errors

### S24 — Prompt split, outing-type routing, scenarios, Venue Scout, weather

One ReAct agent stays in charge (no separate agents per outing type). Fixed code for facts, safety and set sequences; the agent for judgment; Jev for narrow labelled decisions.

- [x] **S24a** Prompt split into `app/agents/prompts/`: `identity.md`, `rules.md`, `tools.md` (frozen) and `strategy/general.md` (editable; GEPA may change `strategy/` only). Plain Markdown; comments note how each rule is enforced and are stripped. Same lines as before (only headings and the order of sections changed); `tests/test_prompt_split.py`
- [x] **S24b** Outing routing by Jev only (`app/agents/routing.py`). The team's slim sheet becomes `app/registry/outings.yaml` (`scripts/build_outings.py`; 32 activities in 5 categories with where / how it's booked / the words Jev reads, 16 occasions in 7 rule groups; estimates: hints only, never facts). Rule: a row or column exists only if it changes what SeatAll does. One Jev call, three questions: **What** (activities, a "not said or other" per category, mixed / unclear / not_planning), **Where** (out / home / not said), **Occasion**. An activity is named only when it holds ≥ 85% of its category ("game night at mine" = Games at home). Code computes facts only (clear, kept, unclear + asked once, changed, flip_flop, mixed; where from Jev, else the activity, else the plan; an occasion sticks, a couple's occasion needs 2 people); sticky per plan via the decision log. `SEATALL_ROUTING=shadow` by default; `on` adds a "# The outing" block and the strategy sections (`food_drinks|things_to_do|hangouts`, + `celebrations` for an occasion). Live check on the sheet's 42 test cases: What 40/42, Where 37/42, Occasion 41/42, ~120 ms median. Open: the "at Lou's" member check, event tools (`search_events`).
- [x] **S24b2** Per-outing instructions and tools, so routing pays for itself (switch `SEATALL_ROUTING=on` only if it saves tokens or improves answers; otherwise drop routing). Decided in S24c batch 7: on by default (see below)
  - [x] 1. Measure: every agent run logs Gemini's own token counts in the decision log (`point = usage`: model calls, input, cached, output, thinking, total; routing mode and sections). `scripts/prompt_sizes.py` (prompt + tool definitions per kind of outing, estimated), `scripts/usage_report.py` (real counts per run, by routing mode). Baseline: ~5,600 words / ~9,600 tokens per model call
  - [x] 2. The restaurant flow (search, rank, table check, the booking handshake, the venue-card buttons) moves word for word from `strategy/general.md` to `strategy/restaurants.md` (~690 words). Always in the prompt (routing off or shadow: identical, `tests/test_prompt_split.py`), left out in `on` mode only when routing is confident the plan is at someone's home or outside Food & Drinks, with status clear or kept, and the plan has no venue options or booking (`routing.needs_restaurants`, logged as `restaurants` in shadow too). Estimated per call: ~9,600 → ~8,900 tokens for a non-food plan
  - [x] 3. The same decision leaves the restaurant tools (`search_restaurants`, `rank_venues`, `check_table_availability`, `book_reservation`) unbound and their `tools.md` lines out (`tools.tools_for`; the model is chosen per call in `orchestrator.build_agent`, every tool stays registered). Real Gemini count for the same small call: 8,222 → 5,930 input tokens (−28%). Shadow and off never change the tools (`tests/db/test_per_outing_tools.py`)
  - [x] 4. Live A/B (`scripts/ab_routing.py`, real Gemini and Jev, 8 scenarios, off vs on, 2 repeats). Found and fixed: dropping all 4 restaurant tools for bowling or a show also dropped the place search (Google Places finds bowling alleys and comedy clubs), so there are now three levels: `full` (food, anything unsure, a plan with venues), `search` (a confident non-food outing out of the house: no table check or booking, `strategy/tables.md` split from `restaurants.md`), `none` (at someone's home); and the "unclear" line made the agent skip the calendar check for a birthday, now "carry on as usual". Per model call after the fixes: at home −23%, out of the house −11 to −13%, food +3–4%, unsure (birthday) +7–8%. Replies the same or better (potluck, a switch to bowling). Roughly token-neutral if most plans are food, so routing stays shadow by default; `on` to try in dev. Found, not routing: the agent named one person's dietary needs in a private chat (`rules.md` only said aggregate in group chats). Fixed after S24e: the rule covers every chat, `resolve_participants` adds a `privacy` note next to the combined needs (which never had names attached: the agent had inferred them), and a live re-run of the 3 prompts that leaked, 3 times each, named nobody; `private_chat_dietary_privacy` is no longer a known failure
- [x] **S24c** Checkable scenarios (YAML) and a routing label set; `make eval-validate`, `make eval-routing`
  - [x] 1. Routing label set `apps/api/evals/routing_cases.jsonl` (126 messages, What / Where / Occasion, ambiguous ones accept several answers; tags incl. mixed, vague, chatter, Chicago names, restaurant names that sound like activities, context, occasions) and `make eval-routing` (`scripts/eval_routing.py`: real Jev, 3 repeats; accuracy per question and for the restaurant level, stability, per tag, calibration, latency, the mistakes; `--blind` exports the messages without answers for a teammate). First run: all three right 98.4%, restaurant level 99.2%, stable 98.4%, median 108 ms. Optimistic: the labels were written by the people who wrote the sheet's example words, so a blind teammate labelling (`docs/SeatAll_Routing_Cases_To_Label.xlsx`, kept out of git) and real chats from the shadow logs come next
  - [x] 2. Scenario format (`apps/api/evals/README.md`) and `make eval-validate` (`scripts/eval_validate.py`): one YAML chat per file, checkable expectations only (tools called or not, tool arguments, the database afterwards, words the reply must not contain, the route, staying silent); relative plan dates so scenarios never expire; recorded Jev answers; `known_failure` for a bug not fixed yet. Strict: unknown keys are errors, and every group, active member, person, tool, route label, state and time zone must exist. No Gemini, Jev or database; also in the test suite (`tests/test_scenarios.py`)
  - [x] 3. 18 scenarios in `apps/api/evals/scenarios/`: TEST_001 and QA scenarios A/B/C (the agent parts), the brief's 10 corrected cases (Lincoln Park Zoo instead of Starved Rock; recorded gate answers for the chatter case), and 4 from the S24b2 A/B (potluck never searches restaurants, bowling still finds places, a birthday still checks calendars, and the private-chat dietary privacy bug, marked `known_failure`). All validate. The runner that replays them through the real agent is the next step
- [ ] **S24c+** The scenario runner: `make eval-scenarios` (ONLY=, REPEATS=) plays `evals/scenarios` through real Gemini on the test database (`scripts/scenario_runner.py`, `tests/db/test_scenarios_live.py`, skipped in `make test`)
  - [x] 1. Setup (routing mode, recorded Jev answers, time zone; LangSmith off), private chats the way the app plays them, every tool call recorded, all checks except nudges; a table of results with the replies of failed checks. First run, 5 private scenarios: 4 passed; the fifth found that a time stated for a new plan was never saved on it
  - [x] Fix: `set_plan_time` saves the organizer's day and time on a plan that has none yet (no confirmation: nothing was agreed; someone else's time is a suggestion; a plan with a time is moved only by `reschedule_plan`). Its `tools.md` line and a `general.md` step. Re-run: 5 of 5, 30 of 30 checks
  - [x] 2. Group chats (the chat API's own tagged / answer / gate logic), nudge steps for the scenario's plan only, the plan / venues / tables / booking-service / weather setups, a clean chat per scenario, every expectation checked right after its own message. First full run: 16 of 21, 112 of 125 checks
  - [x] 3. Scenario data fixed (demo seatings are 17:00, 18:30, 20:00, 21:30: no 7 PM), an over-strict check, TEST_001's flow (a time change needs the organizer's yes), demo groups with exactly their members, pass rates per scenario; two strategy lines. With 3 repeats: 51 of 63 runs (81%), 377 of 393 checks (96%). Main finding: SeatAll sometimes says it did something no tool did ("I've updated your RSVP", "I'll look for places", "has a table" with the booking system down) → a claims check in code is next
  - [x] 4. Root causes instead of a claims check (`claims_backed` stays as an expectation only): one request needed two tools (a search or table check now also saves the area, and a day and time the person said, on a plan that has none); the scout and area wording promised more than the tools did; `rules.md`: never say you did something no tool did in this reply; the runner's venue fake ignored a booking service that was down. With 3 repeats: 62 of 63 runs, 392 of 393 checks. Then the occasion: it lived in two places (routing's label and `plans.occasion`), so now it is only on the plan, shown in the plan block every turn, saved from a confident routing label (on mode) or by `update_plan_details` without confirmation when the plan has none; and a time is saved only from words the person said (`said_a_time`: the agent had picked 7 PM itself). Birthday 2 of 3 (it sometimes asks the time before checking calendars), Pacific and scenario A 3 of 3
  - [x] 5. Routing off vs on: `make eval-scenarios ROUTING=off|on` forces one mode for every scenario, the report adds model calls and input tokens, and every run writes a trace to `apps/api/evals/traces/` (git-ignored: Jev's labels, the routing line and tools, every model turn, tool call and result), since the test database is wiped after a run. The first full comparison was invalid: routing borrows the speak gate's Jev client, which group chats replace with the recorded gate answer, so "on" routed nothing in the 16 group scenarios (fixed). On the 5 scenarios that had failed, 5 runs each: only the birthday failures depend on routing (the routing line said the occasion was saved before the plan existed); the others happen in both modes
  - [x] 6. Two fixes at the causes, checked with 5 runs per mode against the earlier traces: routing's occasion is saved before every model call (`context.save_routing_occasion` in `orchestrator._prompt`: tools create a plan inside their own transaction, so saving when the plan is bound could not see it), so the call right after a plan is made reads it as saved (birthday with routing on 1/5 → 4/5, no run saved it itself); and a time said in a chat with no plan starts the plan (`set_plan_time` via `open_plan_id`, as a budget does; in a group chat, with the group) instead of a dead end (scenario B 10/10). Found: the planning order is only prompt wording, so with routing off (no line naming the next step) the agent improvises after resolving people → a "Next step" line worked out by code is next
  - [x] 7. The plan block's "Next step" line, from the plan's data (`plan_status.next_step`, pure): people but no time → check calendars before asking a time; a time and an area but no places → search there (not at someone's home). Code writes the invite line (`runner.invite_line`); the tool no longer tells the model to "tell them" (it ended its turn there), and the line no longer claims the private reply is posted in the plan chat. Birthday: off 1/5 → 4/5, on 4/5 → 5/5; test_001 off 5/5. test_001 with routing on fell to 2/5: Jev labelled "let's go out Saturday evening" "Food & Drinks, activity not said", whose line says to ask what they'd like to do (the flaw fixed in S24b2 for "unclear"), and a changed area with places found elsewhere gave no next step
  - [x] 8. The "activity not said" routing line now carries on like "unclear" and asks once (shared `CARRY_ON` / `ASKED_ONCE`; asking is remembered for both); each option records the area it was found for (`snapshot.found_for_area`), so an area changed after the places were found gives the next step "search in the new area" (silent for older options or at someone's home); traces record each model call's next step. test_001 with routing on 2/5 → 5/5 (6 of 6 runs that saved the area first then searched). Birthday off 3/5: in both failures the next step was shown and ignored. Tried: the calendar check inside `resolve_participants` when the plan has no time: the calendars were in front of the model every time and it wandered off more often (dietary talk, the occasion, the wrong Friday), so it was reverted
  - [x] 9. Full comparison, 21 scenarios × 3 runs at `ec2b993`: routing off 52/63 runs clean, on 62/63; input tokens +12% with routing on (the same ~11k per model call: on makes more calls, the steps off skipped). Decision: routing on in dev (`.env`), production at S13
  - [x] 10. 4b, dietary needs only for food: the outing sheet gains a `Food (yes / maybe / no)` column (`food` in `outings.yaml`: 5 yes, 11 maybe, 16 no); `resolve_participants` shows and asks about dietary needs only when the model says it's a meal (`food_outing`, now yes / no / not said) or routing's activity is "yes"; `scout_venues` and `rank_venues` add everyone's needs in code (`_plan_dietary`), so a need is never dropped. The search query no longer adds "vegan friendly" (it narrowed results to vegan-only places); the ranking stays soft, and meat-first places (steakhouse, BBQ) are ranked down, never removed, for vegetarian and vegan needs. Live, 7 dietary scenarios × 3: off 19/21 (the zoo never starting a plan, known), on 21/21; with routing off the model passed food_outing=True in every food scenario
  - [x] 11. 4a: in a group's chat with no plan, the plan block says whose chat it is and its members (`plan_context._group_chat_line`): "@SeatAll Lincoln Park Zoo on Saturday afternoon?" had got "Who's joining you?" or "Should I make a plan?" with routing off. The zoo scenario checks outcomes (a plan for the group, no dietary talk) instead of the tool used. Zoo with routing off 1/6 → 5/5 (every run resolved the group first); test_001, scenarios A and B and the untagged chatter 24/24
  - [x] 12. Day words in code: the model did the calendar arithmetic ("next Friday" came out Oct 23 in some runs and Oct 30 in others, even in replies with no tool call). `time_text.resolve_day` turns "today", "tomorrow", "Friday", "this/next Friday", "the weekend", "the 24th", "Oct 24" into a date; the prompt ends with "# The day in this message" (last, so the start stays cacheable); the 8 tools that take a date work it out the same way (`tools._day`). Decided: "next <weekday>" while that weekday is still ahead this week is ambiguous and SeatAll asks once, even if the model already picked a date. A day-only answer ("the 30th") keeps the person's own time from their previous message. New scenario `next_weekday_is_asked_about` (`{weekday_ahead}` filled in by the runner; skipped on Sundays): 10/10 asked with both dates and saved nothing; birthday said Oct 30 in all 6 runs
  - [x] 13. What SeatAll is: `identity.md` described a restaurant booker ("plan an outing … and books it for them"), so with routing off the potluck answered "I can't assign who brings what" (6 of 9 runs). It now describes every kind of outing and says to plan in the chat when no tool fits; `general.md` gains "Planning without a tool"; `rules.md` a line against pairing a person with a dish that hints at their need. Potluck refusals 6/9 → 0/5 (off), 0/10 overall; zoo 10/10, birthday 9/10. Found: one run still paired a name with a dish (→ the bring-list tool, C), the agent read out who declined a budget, and with routing off the scout "checked tables" at bowling alleys and the agent said it can't search for them
  - [x] 14. Places that aren't restaurants: the search had no way to say "a bowling alley" (the model passed "bowling" as a cuisine and the query became "bowling restaurants"), and the demo booking service accepts any place, so a bowling alley "had openings at 5:00, 6:30". The tool is renamed `search_places` with a `kind` ("bowling alley", "museum", "park") and one job: a named place or a place that isn't a restaurant; new restaurant or bar suggestions are the scout's. The scout checks tables only at places Google types as food or drink (others: "not a restaurant: no table to check"; `no_tables_to_check` when none is), and its notes say "dining table". check_table_availability and book_reservation stay: the scout never books and only covers new suggestions. Bowling 10/10 (was 0/5 with routing off), the two scout scenarios 20/20, zoo 6/6
  - [x] 15. Privacy and relevance of what the tool hands the model: `data_gaps.do_not_ask` named who declined what, and the agent read it out ("Anu has a specific budget, so we won't ask them about that"); it now gets `do_not_ask_about` with the topics only (the code already falls back: the plan's budget, else the median of the members who shared one, else the group norm, else $$). A plan at someone's home (`at_home`, from the model or routing) gets no budget, no budget conflict and no Budget line: the potluck had passed on "budgets range from $ to $$$". Potluck 10/10 (no budget talk), declined budget 16/16 with no decline mentioned, dinners out keep their budget
  - [x] 16. The organizer's stated time first: "let's go out this Saturday evening" (from the organizer) was not saved in 4 of 12 recent runs: the next step said "check calendars (if the organizer just gave a day and time, set_plan_time instead)", the model checked, saw "not free" and never saved it. The code now works out the day and time said in the message (`orchestrator._said_when`: "Sat Oct 24, evening") and, for the organizer of a plan with no time, the next step is "save it with set_plan_time first, then check calendars". Message 1 saved the time in 10/10
  - [x] 17. Naming an area is one step: after "find us somewhere downtown" the agent saved the area (set_plan_area) and answered "I'll look for places downtown" without searching, in 2 of 8 runs even with the next step in the tool's answer. set_plan_area is no longer an agent tool: a search with an area saves it when the plan has none or the person named it in this message (`said_area`; an area the model only passed along never overwrites). Decided: never search silently near the organizer's home or "the Loop": with no area chosen, the next step is the group's usual area (said so) or one question ("which area works for everyone?"), and resolve_participants no longer passes a default area. Message 6 was one scout call with the area in 10/10; test_001, scenario A and Pacific 20/20
  - [x] 18. Usual times are not availability: with no calendar connected, the agent said "nobody's free Saturday" (Saturday wasn't in people's usual weekday evenings). check_availability now says what it is `based_on` (calendars, usual times, nothing yet) and names who to check with (no calendar or entered times, and the plan's time isn't known to work for them: names only); a note says usual times are neither free nor busy; resolve_participants no longer sends one person's usual times ("Minhae usually prefers weekday evenings" was repeated). Birthday: Anu asked about 10/10, no one's usual times repeated; "free" still said in 4/10 (the data is still named common_free_windows) → the design audit, not another one-off fix
- [ ] **S24c++** Design audit and fixes by mechanism: six design rules (now in `AGENT_DESIGN.md` §6) checked across all 25 tools, the plan block and the prompt (about 150 findings, 12 high), fixed in batches, each measured with the full scenario run
  - [x] Batch 0: contract tests that check the rules across every tool and prompt file (`tests/test_contracts.py`, `tests/db/test_contracts_privacy.py`; today's breaches marked as known debt per batch, strict); a weekday whose named time has already passed today means next week ("Saturday afternoon" said on Saturday night), so scenarios don't fail by the clock; the baseline run
  - [x] Batch 1, safety and truth: cancelling a booking keeps the plan (back to planning; cancel_plan ends a plan itself); tables are checked and booked only at restaurants and bars, on every path (booking_flow._plan_and_option); a "yes" only where money or others' agreement is at stake (no confirmation for title, party size or occasion; accepting a suggested time through the gate; inviting someone the person named, or whose group they named, now or just before, happens at once) and no tool takes a yes from the model (the flags are gone); a yes carries out the stored proposal (confirmations.confirmed_proposal), so the model never repeats the details (the likely cause of "an issue with the option ID"); cancelling a booked plan shows the venue and fee; a run that ends with no words gets the model's own reply in one tool-free call, never a tool's text; a Places outage is a fact, not a crashed run. Decided: with no area and no usual one, search all of Chicago and offer to narrow it down. Full comparison: routing off 63 → 64 of 66, on 61 → 65 of 66 (bowling 1/6 → 6/6, search-fails 10/10); birthday off 3 → 1 of 3 is the known "free" naming (batch 3)
  - [x] Batch 3a, honest availability names (pulled forward: the one issue still in the scenarios): the common times are named by what they rest on (`common_free_windows` only from calendars or entered times, `within_usual_times` with no calendar, `common_windows` for a mix), suggested times count `free` and `fits_usual_times` apart, `based_on` says "entered times" when that is the source. Birthday 10/10 with no "free" from usual times (was 3 of 6 failing). Also found (batch 1): accepting a suggestion ignored the organizer's own time ("Sunday at 6:30pm" became the suggested 7 PM); the organizer's day and time now win and the plan moves once. test_001 8/8
  - [x] Batch 3, honest names (the rest): table statuses `no_table_at_time` / `no_tables_that_day` (the booking system can't tell full from closed; booking on a day with no tables says so too) and `available` gives the real seating time; the scout says `only_other_times` when nothing has a table near the time asked, and takes a `kind` (a bar request searched "restaurants"); get_plan_status splits `blocks_booking` (no place, no time) from `open_items`, and `rsvp.participants` replaces `invited`; the plan block says "most votes so far" until everyone has voted; check_weather refuses an unknown option instead of forecasting downtown, and keeps 0% rain / 0 mph; switch_plan gives a local time; step texts follow the result (nothing shown for a refusal); search results drop Google's `open_now` and `reservable`; a solo plan is resolved. tools.md lines 10 and 19 approved. Full comparison: off 62 of 63, on 62 of 63 (3 skipped on a Sunday); the misses are search-fails once (as in the baseline) and weather once ("I can look for an indoor option" without looking: batch 5)
  - [x] Batch 4a, limits that go: check_availability takes a `date` (only that day, up to 90 days ahead) and otherwise covers the plan's own day too (only the next 7 days were checked); party size has no cap of 20 (each venue has its own limit); when the plan's time moves (set_plan_time, reschedule_plan, accepting a suggested time), its top restaurants and bars are checked again and the result says which have no table then (`tables_at_new_time`), so nobody finds out at Book. Full comparison: off 61 of 63, on 62 of 63; the misses are search-fails once (as before), one potluck run that paired Anu with a gluten-free dish from the group list (a guess, not her data: batch 6 prompt) and one test_001 run that moved the time with reschedule_plan instead of accepting Anu's suggestion (batch 4b: one time tool)
  - [x] Batch 4b, one tool for the time: `set_plan_time` works out what a time means from who is speaking and whether the plan has one (the organizer's first time is saved at once; moving a set time is a summary and their yes, and a move to the day someone suggested accepts that suggestion; anyone else's time is a suggestion); `reschedule_plan` is gone, `suggest_change` stays for any change. A time is only ever the person's own (for moves and suggestions too); a day alone keeps the plan's time. A plain "yes" reaches the agent when a proposal waits for that person's yes (it was skipped as chatter when the reply had no question mark). tools.md lines 15–17 approved. Full comparison: off 61 of 63 (weather once: batch 5; search-fails once, as in the baseline), on 63 of 63; test_001 6 of 6
  - [x] Batch 4c, one tool for the budget: `set_plan_budget` takes `change` "cheaper" / "pricier" and the server steps from the plan's budget, else the group's (stops at $ and $$$$); `update_plan_details` no longer sets a budget; a price for this outing given to remember_preference becomes the plan's budget, never one person's profile. tools.md line 14 approved. Full comparison: off 62 of 63, on 62 of 63; the misses are a check matching "tables open" inside "couldn't check whether they have tables open" (an honest reply), and one cancel run that asked from the plan block without calling cancel_booking (batch 5)
  - [x] Batch 4d/4e, one job per tool (places, hints): search_places saves what it finds as plan options (a name lookup saves the best match), so a bowling alley or a named place is votable in one call; rank_venues re-ranks the plan's saved places with no new list; booking no longer needs a separate table check first (book_reservation checks it); resolve_participants brings the group's remembered hints (`remembered`), recall_memory only for more. tools.md lines 6, 7, 10 and 12 approved. Full comparison: off 62 of 63 (weather once: batch 5), on 63 of 63. Batch 4 complete
  - [x] Batch 5, facts and the next step: the plan block's next step covers the voting stage (votes so far and the leading place, a tie, everyone voted, open suggestions and unanswered RSVPs, as counts), the booking line says cancelling goes through cancel_booking, the weather result says an indoor place is one scout_venues call (the "I can look for an indoor option" miss), and no tool text tells the model to reply ("Show the person…", "Ask the user… confirmed=true", "Tell the speaker…"): facts and a `next_step`. The reply-now contract test passes. The one shape for all 25 tools was done only where a miss showed it. Full comparison: off 63 of 63, on 62 of 63 (one run claimed "I've updated your RSVP" with no set_my_rsvp: batch 6 checks claims in code)
  - [x] Batch 6a, claims checked in code: every reply is checked against the tools that ran (`app/agents/claims.py`, shared with the scenario runner): a reply that says an RSVP was updated, or that it will look or check, with no tool behind it gets one more turn to do it or say it plainly, and the person sees only the new reply. Full comparison: off 63 of 63, on 63 of 63
  - [x] Batch 6b, the prompt: identity, rules (8 rules, about 1,050 → 360 words) and tools (one line per tool, grouped by job, the yes explained once; switch_plan was missing) rewritten and approved, the seven strategy files rewritten with nothing said twice and nothing the code now does; with no outing picked (routing off) all four outing files are in the prompt. Found by the comparison and fixed in code: a failed place search lost the day, time and area the person gave (now saved, the plan started); two tools starting a plan in parallel made two plans (one creator per chat, a Postgres advisory lock); a Gemini call with no timeout hung a run for hours (60 s, 2 retries). The prompt-split test's reference is now the approved text. Full comparison: off 62 of 63 (one birthday run skipped the calendar check), on 63 of 63; Gemini input tokens off 3.67M → 3.48M, on 3.77M → 3.36M
  - [x] Batch 7, routing on or off: **on by default** (Beste, 2026-10-25). Real Jev, 126 labelled cases × 3: What 99.2%, Where 100%, Occasion 99.2%, all three 98.4%, restaurant level 100% (never hid the restaurant tools), median 89 ms; scenarios on 63 of 63 vs off 62 of 63; Gemini input tokens about 850 fewer per message. Open: Jev's price per call
  - [x] The vote rule (Beste, 2026-10-26): **to book, the place needs at least one vote and must be the top choice (a tie for the top is fine)**, checked in `booking_flow.book` so the Book button and the chat share it (`plan_status.vote_refusal`). Not required: everyone voting, the organizer waiting (they vote like anyone, first too), everyone answering the invite; someone planning alone books without a vote. "Votes are advisory" is gone from the plan block, tables.md and the tool texts. New scenario `only_the_top_choice_is_booked`; scenario A votes before booking. Full comparison (23 scenarios, Monday, nothing skipped): off 68 of 69, on 68 of 69 (birthday once each)
  - [x] Batch 2, privacy by construction: every tool result passes through `app/agents/privacy.py` (`for_model`, applied where the tools are registered, so a new tool is covered): no home area, travel limit, way of getting around or usual times reach the model; someone else's guessed preferences are left out (only the speaker's own are confirmed); with fewer than 3 people the budget range is hidden ("Budgets differ."); check_availability gives counts by source, not who has no calendar; remembered notes are the group's and the speaker's own only, and "people lean" needs 4 people; a kept preference is "already set", not whose it is. The repeated "never say whose need it is" lines in the strategy files are gone; rules.md keeps the backstop. Full comparison (route checks left out with routing off, where they cannot pass): off 63 → 65 of 66, on 61 of 66 → 62 of 63 (next_weekday skipped on a Sunday, by design); the misses are search-fails 1 of 3 (as in the baseline) and one scenario_b run that said "noted" for a preference the profile already had, without saving it
- [x] **S24d** `scout_venues`: availability-first deterministic search
  - [x] 1. The core, `app/services/venue_scout.py`: rank the Places results with the group's preferences, check the top `SEATALL_SCOUT_CANDIDATES` (5) at the booking service in parallel, keep the best 3 that can seat the group (a table near the time first, then other times that day), never hold, book or vote. Fails soft: service down → ranked venues marked unknown; nothing fits → `none_available` with the reasons; no date or party size → ranked, not checked. The note for the agent lists the open times (the demo seatings are 17:00, 18:30, 20:00, 21:30, so "7pm" is "no table near 19:00"). Lunch and brunch get "other times" until the booking service has daytime slots (Alberto)
  - [x] 2. The `scout_venues` tool (24 tools): the Places search and the group ranking in one call, then the scout; date, time and party size default to the plan's; only the kept places become plan options (the availability note stays out of the saved option); logged as `point = scout`. Its `tools.md` line (approved) and the instruction in `strategy/tables.md` (only where tables can be checked; routing's `search` and `none` levels leave the scout out with the table tools). `tests/test_prompt_split.py` now lists every intended prompt change
  - [x] 3. Two scenarios: `scout_skips_the_full_top_venue`, `scout_booking_service_down` (20 in all). The format gains `setup.venues` (what the search returns, best first, and whether each can seat the party), `option_names` and `tools_called_one_of`; scenarios A, TEST_001 and the failed search now accept the scout or the old search-and-rank
  - [x] 4. Live check: real Places + the demo booking service, 5 places checked in 0.07–0.14 s; 18:30 finds tables, 19:00 and 12:30 give "other times" (the demo seatings are 17:00, 18:30, 20:00, 21:30 at every venue and never full, so dropping full places is covered by the tests and scenarios). A/B on the S24b2 chats: for food the agent used the scout every time, 3 model calls instead of 4, ~29–30k input tokens instead of ~38.7k (−23 to −25%), and it said plainly that there was no table at 7 PM and offered 6:30 or 8. Mixed: unchanged when it only sets the time; when it goes on to dinner it scouts
- [x] **S24e** Weather check and a weather nudge (National Weather Service)
  - [x] 1. `app/services/weather.py`: the National Weather Service (free, no key; an identifying User-Agent, never a person's email): `/points` → the hourly forecast (about 156 hours), the venue's location else downtown Chicago. Returns the outing's summary, temperature range, highest chance of rain and wind, and a risk: none | rain (≥ 50%) | wind (≥ 20 mph sustained; the hourly forecast has no gusts) | cold (< 40°F) | heat (> 90°F). `too_far_ahead`, `past`, and `unknown` when NWS doesn't answer. Gridpoints cached a day, forecasts an hour. Tests use recorded NWS answers only
  - [x] 2. The `check_weather` tool (25 tools): the plan's venue (the given option, else the chosen or booked one, else downtown) and time; `outdoor_exposed` with the reasons: outdoor seating (`outdoorSeating` now requested from Places), a rooftop, or an outdoor outing by routing's label (shadow mode too: park, beach, market, tour, trip); `mention` only for a real risk on an exposed plan; logged as `point = weather`. Its `tools.md` line and the `general.md` instruction (both approved, listed in `test_prompt_split.INTENDED`); `hangouts.md` points at the tool
  - [x] 3. The `weather_risk` nudge (migration `0007`, approved: only the CHECK on `agent_triggers.kind`). Within `SEATALL_TRIGGER_WEATHER_HOURS` (24) of a booked or ready-to-book plan that is exposed (the chosen or booked venue's outdoor seating or rooftop, or routing's outdoor label), when the forecast has a risk; the forecast is only asked for those plans. Fingerprint `date:risk` (a changed risk fires once more). The scanner now also looks at booked plans starting within the window, for this rule only. The composer is told to use only the event's forecast; a fixed fallback sentence too
  - [x] 4. `weather_rain_nudges_once` (21 scenarios): a booked patio dinner, rain forecast; the nudge system runs 20 and 19 hours before; one `weather_risk` nudge, not two; then "find us an indoor backup" looks for places and touches no booking. The format gains a recorded forecast (`setup.weather`), `outdoor_seating` on venues, nudge-system steps (`{trigger: scan, hours_before_start: N}`) and `nudges` counts, all validated
  - [x] 5. Live check: Google Places returns `outdoorSeating`; NWS answers in about half a second with 156 hours and found no risk in Chicago that week; 9 days ahead is `too_far_ahead`. Demo in the Booking UI Test group: a booked dinner at a place with outdoor seating; the real forecast (Mostly Clear, 58°F) posted nothing, correctly; with rain simulated for the demo only, the real nudge system and Gemini posted once ("80% chance of rain… the venue has outdoor seating… mention @SeatAll for indoor options") and stayed quiet on the next pass. Lesson: `make triggers once` scans every plan, so a demo with `--advance-hours` also fires other plans' nudges; scan one plan for demos
- [ ] **S24f** (stretch) Travel-time fairness in ranking, off by default

### S23 — Speak gate

In a shared plan chat, people asked SeatAll things without tagging it ("recommend us something", "what do we have as an option") and got no answer.

- [x] **S23a** Live Jev gate (`app/chat/gate.py`) for group and plan chats only: fixed rules first (tag and answer window as before; pure chatter never asks Jev), then one Jev yes/no question with the message, recent chat (names) and SeatAll's last message; reply at probability ≥ 0.6 (`SEATALL_GATE_THRESHOLD`); Jev down or no key = tag-only; runs in the background; every decision logged (`gate`). Live check on the reported chat plus fresh messages (14): friends ≤ 0.37, requests ≥ 0.70. Tests never call Jev (`SEATALL_GATE=off` in `tests/conftest.py`)

### S22 — Conversation constraints and invites

A test chat showed two gaps: "cheaper" was forgotten once Anu was added (it lived only in the transcript, and re-resolving people recomputed the budget from profiles), and "add Anu" silently added her to the plan when the person meant to bring her into a chat.

- [x] **S22a** Price requests are plan-level: `set_plan_budget` (anyone in the plan; creates the plan if the chat has none) saves `plans.budget_tier`; `build_plan_profile(plan_budget=...)` puts it first (`source = plan`); the plan block shows it; prompt: keep earlier constraints after a change, ask when unsure
- [x] **S22b** (since changed: naming someone in your own message is now the yes, and nobody is added on a guess; see `resolve_participants` in `app/agents/tools.py`) Adding someone to an existing plan in a private chat returns `needs_confirmation` ("Should I invite Anu to this plan? You'll all get a shared chat for it") and changes nothing until `confirm_invite=True`; group chats don't ask. Adding is additive: people already in the plan stay unless `exclude_names` or `replace_people` ("just me and X")
- [x] **S22c** Someone added to a plan made outside a group chat gets an `invited` bell alert, the plan chat gets "Sam invited Anu to this plan.", and `resolve_participants` returns `invited` plus a `plan_chat` hint so the agent tells the organizer (group-chat plans send no invites: everyone already sees the chat)
- [x] **S22d** Web: `/api/me/plans` returns `plan_chat_id`; a plan without a group opens its shared plan chat from Home (`GroupChatScreen`), and so does an alert about it (e.g. the invite)
- [x] **S22e** Fix: names passed only as `person_names` (no `people_text`) are now matched instead of silently dropped (the agent then invented "Anu (ID: 123)…"); prompt: never invent people, options or ids, never show ids, offer only the tool's own options (full name + @handle)
- [x] **S22f** An invite from a private chat carries the conversation over: the turn's reply and venue cards are also posted in the shared plan chat ("Here's where the plan stands so far"), and the private chat shows "Continue in the shared chat with Anu" (`shared_chat` in the `/chat/stream` result). The agent's memory is the plan's in both chats
- [x] **S22g** Privacy fix for S22f: the shared chat no longer gets a copy of the agent's private reply (which could echo anything personal the organizer said). It opens with a summary built only from the plan's data (`app/agents/plan_summary.py`: what, when, where, budget, vibe, who, options, what's still open) and the options card

### S21 — Group facilitation

SeatAll facilitates the group's decision, not only the search. Rules stay in code; the agent acts only as the person who sent the message.

- [x] **S21a** Decision log (`app/agents/decisions.py`): every gate, trigger and guard decision is an `activity_events` row (`type = agent_decision`) plus a LangSmith run; no schema change (add an index on `(type, created_at)` only when eval queries need it)
- [x] **S21b** `get_plan_status` tool (`app/agents/plan_status.py`): RSVP counts, who is pending, vote tally and leader, who hasn't voted, open suggestions, deterministic blockers (pure `blockers(facts)`, reused by S21e); plan members only, never who voted for what
- [x] **S21c** `cast_my_vote` tool: the sender's own vote only (no voter argument; wraps `votes.cast_vote`, so the same rules and vote card as the web)
- [x] **S21d** Booking warnings (pending RSVPs, chosen option not leading) in the confirmation summary, also in the Book button preview; part of the confirmed params, so changed warnings issue a fresh confirmation instead of booking
- [x] **S21e** Event-driven nudges: `scripts/run_agent_triggers.py` (`make triggers`), table `agent_triggers` (migration 0006), pure rules, read-only agent + post, cooldown and per-plan cap, fast-forwardable clock (`clock.utc_now`). Cloud Scheduler wiring is S19
- [x] **S21f** Reply classifier in shadow mode (`app/chat/reply_classifier.py`, `SEATALL_REPLY_CLASSIFIER=off|regex|jev`): regex stays authoritative; both verdicts logged per candidate message
- [x] **S21g** Jev (TypeSafe AI, `typesafe-sdk` 0.7.4, key `JEV_API`, pinned `jev-1.13.0`) as a real shadow backend: one yes/no question, probability logged. First 12-case hand-labelled check: regex 8/12, Gemini Flash-Lite 9/12 (median 539 ms), Jev 10/12 (median 117 ms; 12/12 at a 0.8 cut-off chosen on the same cases, so unproven). The Gemini judge was then removed: Jev did better, and Gemini stays the agent's model only
- [x] **S21h** "Book it" = the group's pick: the plan block has a Votes line ("everyone has voted (2 of 2); the group's pick is GEMINI … don't ask which"); `book_reservation` without `option_id` books the pick (a tie or no votes returns `needs_option`), takes the plan's own day and time when set, and with none says to check availability, else ask for a day and time
- [x] **S21i** Venue data comes from the search, never the model's copy: `rank_venues` fills each venue back in from this run's search results, else the plan's saved options, else (place_id missing) one name lookup accepted only on an exact name match. Fixes a top card with no address that was never saved as an option
- [x] **S21j** On invite, the confirmation also asks "keep your picks so far (…) or look for places that suit you all?" (`options_after_invite`: keep is the default; refresh re-scores the saved options with everyone's combined preferences before the shared chat opens). `recommend_place` marks an option as the speaker's recommendation (`snapshot.recommended_by`, no schema change): it stays on top through any re-ranking and the summary says "Beste recommends: …"
- [x] **S21k** The chat's suggestion buttons do their part in code, then ask SeatAll: "Cheaper option" lowers the plan budget one step from the budget in effect (`POST /api/plans/{id}/budget/cheaper`) and sends "Cheaper option (budget is now $$)"; "Closer to me" sets the plan's area to the person's home area (`POST /api/plans/{id}/area/near-me`) and sends "Closer to me (area is now South Loop)" (no home area: SeatAll asks which area); "Why this pick?" names the venue. `search_restaurants` takes an `area`
- [x] **S21l** Prompt: never promise a next step ("let me check…") without calling that tool in the same reply; otherwise ask or say what the person can do next

---

### Booking service (BK1–BK8) — durable demo provider on the shared database

Detailed plan: [`BOOKING_SERVICE_ROLLOUT_PLAN.md`](./BOOKING_SERVICE_ROLLOUT_PLAN.md). Design: [`BOOKING_SERVICE_DATA_MODEL.md`](./BOOKING_SERVICE_DATA_MODEL.md) (approved 2026-10-10, decisions D1–D7 taken). The API contract does not change, so the SeatAll backend keeps working throughout.

- [x] **BK1** Schema `booking`, role `booking_app`, Alembic migrations, permission tests
- [x] **BK2** SQL store replaces the pandas one; Alberto's 35 tests ported plus invariant and concurrency tests
- [x] **BK3** Wiring: `BOOKING_DATABASE_URL`, readiness check, `make booking`
- [x] **BK4** Hardening: service credential, debug endpoints off in prod, CORS, expiry sweep
- [x] **BK5** SeatAll side: new `bookings` columns (migration 0005), reconciliation, venue-cancel demo endpoint and agent replan
- [x] **BK6** Acceptance: end-to-end scenarios (incl. restart then cancel), QA scenarios re-run and logged
- [x] (web) Book and Cancel buttons: `POST /api/plans/{id}/book` (preview, then confirm) + `BookPanel` / `BookingBanner` in the web app
- [ ] **BK7** Deploy both services on Cloud Run with Cloud SQL (**needs your GCP approval**; folds into S13)
- [ ] **BK8** Demo readiness: one-command reset, rehearsal, runbook

## 7. Risks

| Risk | Likelihood | Mitigation |
|---|---|---|
| One person, large scope | High | Strict sequence; Friday shows progress, not a cut-down product |
| Single environment: a bad migration hits prod | Medium | Full local acceptance first; backup before every prod migration; downgrade scripts |
| GCP surprise found late | Medium | S3 empty-database check on day one |
| ReAct agent skips a rule | Medium | Rules enforced inside tools; QA P0-16/P0-17 |
| Group chat works locally but not across Cloud Run instances | Medium | S8 builder check with a second instance; S13 two-instance check |
| SSE connections on Cloud Run (request time limit) | Medium | Auto-reconnect with `Last-Event-ID`; heartbeat; high concurrency per instance |
| String IDs vs UUIDs during the switch | Medium | Legacy-ID map from S4 until login (S12) |
| Idle Cloud SQL cost | Low | Smallest tier; stopped between S3 and S11 |

---

## 8. Rollback

| Situation | Action |
|---|---|
| Migration fails locally | `alembic downgrade -1`, fix, re-run |
| Migration fails on Cloud SQL | Restore the backup taken just before, or `alembic downgrade -1` |
| A code step breaks the app | Revert that step's commit |
| ReAct agent misbehaves in a demo | A failed turn answers "Sorry, I couldn't finish that"; code enforces the risky steps (booking, cancelling), so a bad turn cannot book. Rehearse before the demo |
