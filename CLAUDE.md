# SeatAll — context for Claude Code

SeatAll is a UChicago capstone: a group-outing planner. Friends chat in a group, the agent
(`@SeatAll`) proposes venues, members vote, and the plan organizer books. This repo is the
**production system** (target: GCP), not a POC.

- **In scope:** `apps/api` (FastAPI + LangGraph ReAct agent, Gemini on Vertex AI) and `apps/mobile`
  (Expo, shipped as a **web** app). `apps/fake_booking` = demo booking provider (Alberto).
  `apps/mcp` is archived — don't touch it.
- **Team:** Anu (owner of data model + memory, works with Claude), Beste, Alberto, Minhae (testing).

## Read first

`docs/README.md` (index) → `docs/ROLLOUT_PLAN.md` (steps S0–S20, the working agreement) →
`docs/DATA_MODEL.md` (schema source of truth) → `docs/MEMORY.md` → `docs/ARCHITECTURE.md`,
`docs/AGENT_DESIGN.md`, `docs/QA_TEST_PLAN.md` (TEST_001 "3 Girls" happy path, scenarios A/B/C).

## Working agreement (must follow)

1. **Plan before code.** Small steps, one rollout step (S<n>) at a time.
2. After each step: show `git status` + diff summary, run the tests, then **stop and wait for Anu's
   explicit "approved, commit"** before committing.
3. **Never push, never change GCP** (Cloud SQL, Cloud Run, secrets, IAM) without separate explicit approval.
4. Commits: **Conventional Commits** with a scope — `feat(db): …`, `fix(api): …`, `docs(plan): …`,
   `refactor(…)`, `test(…)`, `chore(…)`. Body explains why and ends with `Plan step: S<n>`.
5. **No merge commits** — rebase unpushed work onto `origin/master`.
6. Keep code minimal; update the docs in the same commit when a decision or schema changes.
7. **Secrets:** never print or commit values from `apps/api/.env` or `apps/api/seed/accounts.local.json`
   (both git-ignored). Real emails never go into committed files.

## Key decisions

- Postgres only (local Docker → Cloud SQL), **no Firestore**. One environment: **GCP prod**, proven locally first.
- The only agent is the ReAct agent (`create_react_agent`, `app/agents/orchestrator.py`). The old fixed node pipeline and its `SEATALL_USE_AGENT` flag were removed (2026-10-11): it needed Gemini too, so it was no safety net. A failed turn ends with a plain "Sorry, I couldn't finish that" reply (`/chat`, `/chat/stream`, the conversation API), never a broken stream. No state lives in Python dicts.
- Memory: short-term = LangGraph `PostgresSaver` (schema `langgraph`), one thread per plan (`thread_id = plans.id`; the chat's id until a plan exists), the plan chosen by the server and injected into the run, context rebuilt from the tables and the transcript trimmed (decision 2026-10-10); long-term = `PostgresStore` +
  pgvector + `user_signals` / `memory_suggestions` tables. Postgres tables are the source of truth.
- Live group chat: SSE + Postgres LISTEN/NOTIFY. Say "group", never "room".
- Roles: one **group admin** per group; the **plan organizer** alone sees Book. Advisory voting
  (`plan_votes`, one vote per participant, most-voted option gets the Book button). No deadline.
- `friends` table = one-sided adds (source `contacts` | `handle`), **no request/accept flow**.
  Friends shown = friends rows ∪ shared-group members. Admin creates groups from friends.
- Preferences are tri-state: `None` = never answered, `[]` = answered "none"; `declined_fields`;
  `field_meta[field].source` = onboarding | profile | chat | accepted_suggestion | inferred.

## Commands (repo root; `make help` lists all)

```
make setup / make db-up / make db-check
make migrate      # alembic upgrade head + LangGraph tables (scripts/setup_langgraph.py) + booking service schema
make accounts      # create seed/accounts.local.json (handle -> Google account) from the example if missing (make setup runs it)
make seed         # idempotent seed: 12 personas + 4 demo groups (Wine Thursday, SeatAll Team, Veg Friends, Booking UI Test); `make seed ARGS=--all-groups` = the 17 scenario groups the tests use; make fresh = redo + seed
make reset-demo   # delete local plans/chats/groups + agent short-term memory, reload the 4 demo groups (keeps people, preferences, calendars)
make test-db      # DB tests on seatall_test (needs db-up);  make test = all API tests + make test-booking
make api          # :8080      make web   # Expo web http://localhost:19006 (Metro :8081; needs Node 20)     make booking  # :8090
```

Local DBs: `seatall` (dev) and `seatall_test` (wiped by tests) in container `seatall-postgres`.
Prod plan: Cloud SQL instance `seatall-db`, database `seatall`, user `seatall_app`.
Gemini needs `gcloud auth application-default login` on the Mac (Anu does this herself).

## Code map (data + memory)

- `apps/api/app/db/` — SQLAlchemy models (`models/`), `session.py` (`DATABASE_URL`), `base.py`.
- `apps/api/migrations/versions/` — `0001_initial` (27 tables), `0002_group_aliases_norms`, `0003_plan_thread_id`, `0004_pending_actions`, `0005_booking_provider_fields`.
- `apps/api/app/data/directory.py` — users/groups from Postgres in the record shapes `resolution.py`
  uses (`USERS`, `GROUPS`, `MOCK_USERS`, `MOCK_GROUPS`), 30 s cache, `override()` for tests. IDs are UUID strings.
- `apps/api/app/persistence/checkpoint.py` — `PostgresSaver` pool + `setup_tables()`.
- `apps/api/app/persistence/calendar.py` + `app/security/crypto.py` — Google Calendar connections in Postgres, refresh token encrypted (KMS in prod, local key in dev). No SQLite anywhere in `apps/api`.
- `apps/api/seed/` — `data.py`, `mock_calendars.json` (dev-only: only marks who "has a calendar" in a plan's scheduling summary; availability reads real connections),
  `accounts.local.json` (git-ignored test Gmail mapping).
- `apps/api/tests/fixtures/` — Beste's original mock personas/groups (fixed `user_001` ids) for the
  resolution scenario tests; `tests/db/` = tests against real Postgres.

## Status (update this section after every commit)

Branch `feature/postgres-memory` (tracks origin; pushed through the S10 pre-run, commit `84285b3`).

- Done + committed: S1 local Postgres, S2 schema, S4 seed, S5a group aliases/norms, S5b directory adapter, S6 short-term memory, S7a messages saved, S7b plans/participants/options (+ `GET /api/plans/{id}`), S7c booking via fake_booking (organizer-only, guarded), S7d cancel (policy/fee preview, then cancel).
- S3 (Cloud SQL early check) not done — needs GCP approval.
- S6 short-term memory: committed. Verified locally: `make migrate`, `make test-db`, chat remembers across an API restart.
  `apps/mobile/package-lock.json` (rewritten by `npm install`) deliberately left uncommitted.
- S9a chat-stated preferences (`remember_preference` tool), S9b suggestions accept/dismiss, S9c vector notes store + `recall_memory`, S9d learned signals, S9e consolidation after a plan completes — S9 done.
- **S10 local acceptance: pre-run done by Claude** (results in `docs/QA_TEST_PLAN.md` §7: Scenarios A/C pass, B passes except B3, TEST_001 passes the steps that exist). **Still open: the team's own run in two real browsers**, and S15-dependent steps (RSVP/suggest-a-change/rename/plain-chat plans). Next: team acceptance → S11 promote to Cloud SQL (needs GCP approval). TEST_001 steps T04/T05/T07/T08 and B3 now pass (S15); only T02 (group rename) and plain-chat plans remain.
- **Plan-scoped agent memory done** (P0-11 resolved): thread per plan, server-injected `plan_id`, plan block from the tables, trimmed history, `switch_plan`, focus follows the last agent reply, turns carried to the plan a run ends on. **Code-enforced confirmation done** for book / cancel booking / cancel plan / reschedule / hand off (`pending_actions`; lower-risk edits such as `update_plan_details` and `decide_suggestion` still use the model-set `confirmed` flag).
- **S16a done** (calendar connections in Postgres, encrypted; SQLite removed from the code; the fallback pipeline and chat-described people also moved off Python dicts). The free/busy-only Google scope and the signed OAuth state are in (S16b done); S16c (Contacts import) is not built. Google console must list those scopes under Data Access and the test Gmail accounts under Audience → Test users.
- S15a RSVP and S15b suggest-a-change / reschedule / hand-off / cancel-plan done (committed locally); S15c availability slots and S15d `plans.version` done — **S15 plan flows complete** (committed locally, not pushed). Next: S16 calendar in Postgres + contacts import.
- **Booking service on Postgres (BK1–BK6 done, local):** schema `booking`, role `booking_app`, own Alembic in `apps/fake_booking`; SQL store replaces pandas (restart keeps bookings). Plan: `docs/BOOKING_SERVICE_ROLLOUT_PLAN.md`; hardened (service key, prod guards); SeatAll notices a venue-side cancellation (`app/services/booking_sync.py`, demo trigger `POST /api/demo/plans/{id}/venue-cancel` with `SEATALL_DEMO_TOOLS`). Acceptance done (`tests/db/test_booking_acceptance.py`, live run logged in QA §7). BK7 deploy and BK8 demo readiness wait for GCP approval.
- **Web Book and Cancel buttons done:** `POST /api/plans/{id}/book` (organizer only; preview shows venue/day/time/party/fee, `confirm: true` books), `BookPanel`/`BookingBanner` in the group chat's options card; the plan card refreshes for everyone on any system line.
- **Bell done:** `GET /api/me/notifications`, `POST /api/me/notifications/read`; the web app polls every 8 s, shows an unread count and a list; tapping an alert opens its group chat. Home shows real plans (`GET /api/me/plans`).
- S8 live group chat: done (S8a message API, S8b SSE + LISTEN/NOTIFY, S8c agent on @SeatAll, S8d friends/groups, S8e voting, S8f web screens, S8g two-server test). Tested in the browser.

## Known gaps (fix in the step noted)

- Agent `thread_id` = client-generated conversation id → plan id in S7.
- `ChatRequest.user_id` and `agents/context.py` default to `"user_001"` (no longer exists) → S12 login.
- Stray `apps/api/app/.env` can be deleted (keys already in `apps/api/.env`).
