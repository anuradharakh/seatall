# SeatAll — Architecture

**Status:** Current (2026-10-07). Replaces the earlier version (stage-gated graph, Firestore, rooms, majority-threshold voting).
**Companion docs:** [`DATA_MODEL.md`](./DATA_MODEL.md) · [`ERD.md`](./ERD.md) · [`MEMORY.md`](./MEMORY.md) · [`AGENT_DESIGN.md`](./AGENT_DESIGN.md) · [`ROLLOUT_PLAN.md`](./ROLLOUT_PLAN.md) · [`QA_TEST_PLAN.md`](./QA_TEST_PLAN.md).

---

## 1. What SeatAll does

SeatAll is an AI assistant inside a web app that helps friends plan and book outings together:

1. A user starts a plan — through the step-by-step wizard, the 1:1 chat with SeatAll, or `@SeatAll` in a group chat.
2. SeatAll works out who's coming, merges their preferences, checks calendars, and suggests venues (Google Places) or events (Luma).
3. Invitees reply **I'm in**, **Can't make it** or **Suggest a change**, then **vote** on the options. SeatAll shows the most popular option and the **organizer** books it (advisory voting — the organizer has the final say).
4. Booking goes through a provider (`apps/fake_booking` demo provider for now): 5-minute hold → organizer confirms → confirmation code. The organizer can cancel.
5. SeatAll remembers preferences and patterns across plans, privately per person.

---

## 2. Decisions

| # | Decision |
|---|---|
| 1 | **LangGraph ReAct agent** is the main path; fixed node pipeline behind `SEATALL_USE_AGENT=false` |
| 2 | **Group chat in scope**: 1:1 chat with SeatAll, a group thread per plan, Friends-tab group chats |
| 3 | **Postgres only** — one Cloud SQL database; no Firebase / Firestore |
| 4 | **One environment (GCP prod)**; built and accepted locally, then promoted |
| 5 | **Web app, serverless where possible** (Cloud Run, Cloud Tasks, Cloud Scheduler); in-app alerts only |
| 6 | Group **admin** (one per group for now) + plan **organizer** (only they book) |
| 7 | Login: email + password and Google sign-in, cookie sessions — no Firebase |
| 8 | **Friends:** `friends` table of one-sided adds (synced contacts or @handle), no request/accept flow; friends shown = those + shared-group members; the **group admin creates groups** from their friends |
| 9 | Data fields follow the team inventory `Seatall_Data_Inputs_v9.xlsx`, synthesized in `DATA_MODEL.md` v2 |

---

## 3. System overview

```
 Browser (web app: Home · Plans · Friends · Profile, bell for alerts)
   │  HTTPS, cookie session                 ▲  SSE: /api/me/stream (messages, plan updates, alerts)
   ▼                                        │
┌─────────────────────────────────────────────────────────────────────────────┐
│ Cloud Run: seatall-api  (FastAPI /api  +  static web build at /)            │
│   auth · rate limit · REST endpoints · SSE stream · ReAct agent runs        │
└───┬─────────────┬──────────────┬───────────────┬───────────────┬────────────┘
    │             │              │               │               │
    ▼             ▼              ▼               ▼               ▼
 Cloud SQL     Vertex AI      Google Places   Google Calendar   seatall-fake-booking
 Postgres 16   Gemini +       (venues)        (free/busy)       (Cloud Run, demo provider)
 + pgvector    embeddings                                       Luma (events, link-only)
    ▲
    │ LISTEN/NOTIFY (live chat fan-out between instances)
    │
┌───┴─────────────────────────────────────────────────────────────────────────┐
│ Cloud Run: seatall-worker (same image) ← Cloud Tasks / Cloud Scheduler       │
│   memory consolidation · hold expiry · reminders · retention · pruning       │
└─────────────────────────────────────────────────────────────────────────────┘
 Cross-cutting: Secret Manager · Cloud KMS (calendar tokens) · Artifact Registry · LangSmith · Cloud Logging
```

Cloud SQL is the only always-on component (smallest tier, can be stopped when idle); everything else scales to zero.

---

## 4. Code layout (`apps/api`, target)

```
apps/api/
├── main.py                  # app factory, routers, SSE endpoint, static web files
├── app/
│   ├── core/                # config, auth (sessions, Google sign-in), errors, rate limit
│   ├── db/
│   │   ├── session.py       # engine + sessions from DATABASE_URL
│   │   ├── models/          # SQLAlchemy models (DATA_MODEL.md §2)
│   │   └── repositories/    # users, groups, plans, conversations/messages, memory
│   ├── agents/
│   │   ├── orchestrator.py  # ReAct agent (default)
│   │   ├── tools.py         # tools read/write the plan tables; guardrails inside
│   │   ├── prompt.py
│   │   ├── graph.py, nodes/ # legacy pipeline (SEATALL_USE_AGENT=false)
│   │   └── runner.py        # agent runs + streaming steps
│   ├── chat/                # conversations, messages, SSE broker (LISTEN/NOTIFY)
│   ├── persistence/         # PostgresSaver (short-term), PostgresStore (long-term)
│   ├── services/            # consensus scoring, availability, places, booking client, Luma
│   └── jobs/                # worker handlers for Cloud Tasks / Scheduler
├── migrations/              # Alembic
├── scripts/seed.py
└── tests/
apps/fake_booking/           # demo booking provider (separate Cloud Run service)
docker-compose.yml           # local Postgres 16 + pgvector
```

---

## 5. Agent

Details: [`AGENT_DESIGN.md`](./AGENT_DESIGN.md).

| Aspect | Design |
|---|---|
| Engine | LangGraph `create_react_agent` with Gemini (Vertex AI) |
| Tools | Resolve participants, check availability, search venues / events, rank options, check table, book, cancel, read/write plan state, save preference |
| Guardrails inside tools | Book/cancel by `plan_options.id` only; organizer-only; explicit confirmation required; IDs injected from the request; max tool calls per turn; idempotency keys |
| Memory | Short-term: `PostgresSaver`, thread = plan ID. Long-term: preferences, signals, Store notes/facts ([`MEMORY.md`](./MEMORY.md)) |
| In group chats | Runs only on `@SeatAll` or when an action is needed; one run per conversation at a time; knows the sender of every message |
| Fallback | `SEATALL_USE_AGENT=false` → legacy fixed pipeline, same database |

---

## 6. Chat and live sync

| Aspect | Design |
|---|---|
| Conversations | `assistant` (user ↔ SeatAll), `plan` (thread per plan with 2+ participants), `group` (Friends-tab group chat) — one `conversations` table, one `messages` table |
| Chat ↔ wizard | Both edit the same `plans` row; `plans.version` prevents silent overwrites |
| Send | `POST /api/conversations/{id}/messages` → membership check → insert (dedupe by `client_msg_id`) → `NOTIFY conversation_events` (IDs only) |
| Receive | Each browser tab keeps one SSE stream `/api/me/stream`; every API instance LISTENs and forwards events to its connected members |
| Reconnect | Events carry `messages.id`; browser resends `Last-Event-ID`; server replays newer rows |
| Ordering | By `messages.id`, never the client clock |
| Access | `assistant` → owner; `plan` → participants (incl. guests via link); `group` → active members; otherwise 403 |
| Testing | Same URL in two browsers, two users ([`QA_TEST_PLAN.md`](./QA_TEST_PLAN.md) §1) |

---

## 7. Plan lifecycle

```
draft ──► planning ──► ready_to_book ──► booked ──► completed
  ▲          │                              │
  └── reschedule (revision + 1) ◄───────────┤
                                            └──► cancelled (everyone told)
```

| Stage | What happens |
|---|---|
| `draft` | Wizard or chat started; details incomplete (draft can be saved) |
| `planning` | Participants invited (`pending`); availability gathered (calendar → offered slots → preferred times); options ranked |
| `ready_to_book` | Organizer picked an option; table checked |
| `booked` | Hold (5 min) → organizer confirms → `bookings.status = confirmed` |
| `cancelled` | Organizer cancels (policy/fee shown first) or the venue cancels |
| `completed` | Event date passed → feedback, attendance, memory consolidation |

RSVP: `pending` / `accepted` / `declined` + separate "Suggest a change" records (`plan_suggestions`) — the organizer decides. Options get **advisory votes** (one per participant, changeable); the leading option carries the organizer's **Book** button. Guests join through a 7-day invite link without an account.

---

## 8. Roles and permissions

| Action | Group admin | Organizer | Participant (accepted/pending) | Declined | Guest |
|---|---|---|---|---|---|
| Chat in the thread | ✅ | ✅ | ✅ | ✅ | ✅ (plan thread) |
| RSVP, suggest a change | ✅ | ✅ | ✅ | ✅ (change RSVP) | ✅ |
| Vote (one per plan, changeable) | if participating | ✅ | ✅ | ❌ | ✅ |
| Book / cancel booking (Book shown on the leading option) | only if organizer | ✅ | ❌ | ❌ | ❌ |
| Hand off organizer | ❌ | ✅ (to an accepted participant) | ❌ | ❌ | ❌ |
| Create a group from their friends, manage members and settings | ✅ (creator becomes admin) | ❌ | ❌ | ❌ | ❌ |
| Add a friend (by @handle / email, or from synced contacts) | ✅ | ✅ | ✅ | ✅ | ❌ |

The UI hides what a user can't do; the API enforces the same rules (403 + `activity_events` row).

---

## 9. Login and security

| Area | Design |
|---|---|
| Login | Email + password (argon2id) or Google sign-in (`users.google_sub`) |
| Sessions | Short-lived access + refresh tokens in `HttpOnly`, `Secure`, `SameSite=Lax` cookies; refresh tokens hashed in `user_sessions` |
| Protection | CSRF token, rate limits, lockout after failed logins, input length limits |
| Secrets | Secret Manager; calendar refresh tokens encrypted with Cloud KMS |
| Privacy | Aggregates only in groups; home address owner-only; busy times never stored ([`MEMORY.md`](./MEMORY.md) §6) |

---

## 10. Deployment

| Piece | Service |
|---|---|
| API + web app | Cloud Run `seatall-api` (`min-instances=1` during demos) |
| Background jobs | Cloud Run `seatall-worker` + Cloud Tasks + Cloud Scheduler |
| Demo booking provider | Cloud Run `seatall-fake-booking` (`max-instances=1`, in-memory) |
| Database | Cloud SQL for PostgreSQL 16 + pgvector, automated backups + PITR |
| LLM + embeddings | Vertex AI |
| Images / CI | Artifact Registry; GitHub Actions (tests with Postgres, deploy on merge) |
| Local development | Docker `pgvector/pgvector:pg16`, same migrations and seed as prod |

Promotion path and step-by-step approval: [`ROLLOUT_PLAN.md`](./ROLLOUT_PLAN.md) §2–3.

---

## 11. Observability and quality

- LangSmith traces with `plan_id`, `conversation_id`, `user_id`
- Structured JSON logs; Cloud Monitoring alerts on 5xx and DB connection errors
- Tests against a real Postgres test database; acceptance scenarios A/B/C ([`QA_TEST_PLAN.md`](./QA_TEST_PLAN.md) §2)
- Intent-parser eval with a fixed date (~40 cases)

---

## 12. Decision log

| # | Decision | Alternatives | Why |
|---|---|---|---|
| 1 | ReAct agent default, fallback pipeline behind a flag (same Postgres memory since S16a) | Stage-gated graph; fixed pipeline only | Team decision; flexibility with rules enforced in tools |
| 2 | Postgres only, LISTEN/NOTIFY + SSE for live chat | Firestore; WebSockets + Redis | One database to run and secure; fits one university GCP project |
| 3 | One `conversations` table for 1:1, plan threads and group chats | Thread id on plans only | Covers all chat types without schema changes |
| 4 | Advisory voting: most-voted option gets the organizer's Book button; no deadline or automatic threshold | No voting (v9); automatic majority threshold | Team decision 2026-10-08 (TEST_001) |
| 5 | Group admin + plan organizer | Owner only | Decided 2026-10-07; works when the admin isn't attending |
| 6 | Single prod environment, local acceptance first | Staging + prod | University project; replayable migrations keep it safe |
| 7 | Web-only, in-app alerts | Push + SMS verification | Simpler, no extra providers |
| 8 | Own login (cookie sessions, Google sign-in) | Firebase Auth | No Firebase dependency |
| 9 | `friends` table, one-sided adds, no request flow; admin creates groups | Mutual friend requests (`friendships`) | v9 GR-15; simplest flow, matches Figma; adding only enables invites, which can be declined |
| 10 | Contacts: @handle / email search first, Google Contacts import later (proposed) | Phone contact picker | Browsers can't read phone contacts except Chrome on Android; only matches with existing users are stored |
| 11 | The demo booking provider (`apps/fake_booking`) stays a **separate service** and keeps its data in the **same Cloud SQL instance and database** as SeatAll, in its own schema (`booking`) with its own database role and its own migrations. The two services talk only over HTTP and never read each other's tables | One database per service; a separate instance; staying in memory | It stands in for an outside system (OpenTable/Resy), so the boundary must stay in code and permissions even though the server is shared: one resource to run and pay for, no cross-reading by design. It fixes the restart problem (in-memory data is lost). Decided 2026-10-10 with the booking service's owner; tables in [`BOOKING_SERVICE_DATA_MODEL.md`](./BOOKING_SERVICE_DATA_MODEL.md); not built yet |
