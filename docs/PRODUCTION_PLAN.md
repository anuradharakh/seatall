# SeatAll — POC to Production Plan

**Scope:** `apps/api` (FastAPI + LangGraph) + `apps/mobile` (Expo React Native)
**Target:** a shared group chat — several people and SeatAll in one group, planning many outings over time
**Platform:** Google Cloud (Cloud Run, Cloud SQL Postgres, Firestore, Vertex AI)
**Design reference:** [`ARCHITECTURE.md`](./ARCHITECTURE.md) — this file is the *order of work*; that file is the *design*.
**Out of scope:** `apps/mcp` — archived POC

---

## Where we are today

**Works:** Gemini + Google Places venue search; group preference merging and scoring (`consensus.py`); calendar availability (real + mock); SSE step streaming; mobile chat UI with venue cards.

**Blocks production:**

| Gap | Where |
|---|---|
| No authentication — any caller can act as any `user_id` | `main.py` |
| CORS `*` with credentials | `main.py` |
| SQLite + in-memory dicts — lost on restart, unsafe on Cloud Run | `persistence/`, `state/memory.py` |
| Real emails hardcoded in source | `data/mock_users.py` |
| Single-user chat model — one thread per group (POC `group_id`) | `runner.py`, `main.py` |
| Booking rules live in a prompt; booking tool accepts a model-written venue | `prompt.py`, `tools.py` |
| No Dockerfile, no tests, no structured logging | — |
| Google Calendar code exists but isn't connected anywhere; free-time calculation ignores members who haven't connected | `google_calendar.py`, `availability_service.py` |

---

## Key decisions

Full reasoning in `ARCHITECTURE.md` §18.

| Area | Decision |
|---|---|
| Agent | Stage-gated LangGraph workflow: code routes, LLM understands / explores / replies. Not pure ReAct. |
| Domain data | Cloud SQL Postgres (users, groups, plans, votes, bookings) + Alembic |
| Conversation state | `langgraph-checkpoint-postgres`, `thread_id = plan_id` |
| Chat delivery | Firestore — clients read (realtime), all writes via API |
| Agent execution | Off the request path: API → Cloud Tasks → `seatall-worker`, one run per group at a time |
| Auth | Firebase Auth; API verifies ID tokens; Firestore rules restrict reads to group members |
| LLM SDK | `google-genai` directly; drop `langchain` + `langchain-google-vertexai` |
| Booking | Code-only node after `interrupt()` confirmation by the **plan host** (checked server-side) |
| Roles | **Group admin** manages members; **plan host** books (defaults to the plan's creator, can be handed to any attendee) |
| Memory | Postgres truth, per-plan checkpoint, background long-term store — see [`MEMORY.md`](./MEMORY.md) |

---

## Phase 0 — Local dev baseline

**Goal:** everyone can run the current app locally and see traces.

- [x] Fix `requirements.txt` (missing LangChain packages)
- [x] `.env.example` with LangSmith + feature flag
- [ ] Run API + mobile locally end-to-end; confirm traces in LangSmith
- [ ] Google Calendar, local: enable Calendar API; OAuth consent screen (External, Testing) with teammates as test users; Web OAuth client with redirect `http://localhost:8080/calendar/google/callback`; client ID/secret in `.env`; connect from Profile screen and confirm real busy times come back
- [ ] `docker-compose.yml`: Postgres + Firestore emulator for local dev
- [ ] `README` "run locally" section that actually works from a clean clone

**Done when:** a teammate can clone, follow the README, and chat with SeatAll in under 15 minutes.

---

## Phase 1 — Foundation: security, config, data

**Goal:** close the security gaps and put real storage underneath.

API
- [ ] `core/config.py` with `pydantic-settings`; no secrets or passwords in code
- [ ] Firebase ID-token verification middleware; `user_id` comes only from the token
- [ ] CORS from `ALLOWED_ORIGINS` env var
- [ ] Exception handlers: proper 401 / 403 / 404 / 422 / 500; no stack traces in prod
- [ ] JSON structured logging with `request_id`
- [ ] SQLAlchemy models + Alembic migrations for the schema in `MEMORY.md` §3 / `ERD.md` (people + groups tables first: `users`, `user_preferences`, `friendships`, `groups`, `group_members`, `consents`)
- [ ] User fields per the team sheet: first/last name, `@handle`, timezone assigned from the device (never asked); phone collected later at the reservation step
- [ ] Preferences per the team sheet: neighborhood, budget per activity, transport, preferred times, soft/strict max travel, "prefer not to say" fields
- [ ] Repositories for users, preferences, groups, plans
- [ ] `scripts/seed.py` replaces `mock_users.py`; delete `mock_users.py`
- [ ] Calendar tokens moved from SQLite to Postgres (`calendar_connections`), encrypted
- [ ] Calendar OAuth `state` tied to the signed-in user (today it's the raw `user_id`, so anyone could attach a calendar to someone else)
- [ ] Narrow the Calendar scope from `calendar.readonly` to free/busy only (`calendar.freebusy`) — confirm it covers the freeBusy call; less data, easier Google review
- [ ] Handle expired/revoked tokens: mark connection broken, ask that user to reconnect (instead of silently treating them as not connected)
- [ ] Tests: auth middleware, repositories (Postgres via testcontainers)

Mobile
- [ ] Firebase Auth sign-in (email + Google); replace `UserSelectScreen` and the mock password
- [ ] Onboarding collects only what the sheet marks "onboarding" (name, handle, email, dietary, budget, neighborhood); cuisines-avoid mockup (Minhae)
- [ ] Attach `Authorization: Bearer` on every request; stop sending `user_id`
- [ ] Remove `localhost` fallback in `api.ts`

**Done when:** every endpoint except `/health` requires a valid token, and a restart loses nothing.

---

## Phase 2 — Deploy a walking skeleton to staging

**Goal:** get to GCP early so deployment problems surface now, not at the end.

- [ ] Multi-stage `Dockerfile` (non-root, slim), `.dockerignore`
- [ ] GCP: Artifact Registry, Cloud SQL, Firestore (Native), Secret Manager, Cloud Tasks queue
- [ ] Cloud Run `seatall-api` (public) and `seatall-worker` (private) from the same image
- [ ] Service accounts with least privilege
- [ ] GitHub Actions: test → build → push → deploy staging (Workload Identity Federation, no JSON keys)
- [ ] Migrations run as a Cloud Run job on deploy
- [ ] `/ready` endpoint checks DB
- [ ] Rate limiting on message endpoints (`slowapi`)
- [ ] Separate OAuth client per environment; register the staging Cloud Run callback URL as a redirect URI; `GOOGLE_OAUTH_REDIRECT_URI` from config, never defaulting to localhost outside dev

**Done when:** a push to `main` deploys to staging automatically and the mobile app (preview build) talks to it.

---

## Phase 3 — Plan domain + new agent graph

**Goal:** replace the pure ReAct agent with the stage-gated graph. Single group, single plan is enough for this phase.

- [ ] `domain/plan.py`: stages, transitions, invalidation rules (§4) — pure Python, fully unit-tested
- [ ] `PlanUpdate` schema (§5.2) built from today's `BookingRequest`
- [ ] Nodes: `load_context`, `understand`, `apply_update`, `route`, `prepare`, `explore`, `select`, `confirm` (`interrupt()`), `book`, `respond`, `persist`
- [ ] Tools take `place_id` from saved candidates; tools never receive IDs from the model
- [ ] `BookingProvider` interface; current mock becomes `MockBookingProvider`; idempotency key per plan
- [ ] Booking flow per the team sheet: 5-minute hold → host confirms → confirmation number; deposit / cancellation policy shown before confirming; "doesn't take reservations" → venue phone for the host; slot gone at confirmation → other times at the same venue, else back to time/area
- [ ] Luma as an events source (search + sign-up link only, no direct booking)
- [ ] `prepare` node: "which Sam?" disambiguation by handle; meeting area chosen from attendees' neighborhoods
- [ ] Plan fields: occasion, time flexibility, duration, area, special requests, plus-ones
- [ ] `PostgresSaver` checkpointer, `thread_id = plan_id`
- [ ] Fix availability for partly connected groups: each free window lists who it's confirmed for ("free for 3 of 4 — Mike hasn't connected"), instead of silently ignoring unconnected members. Mock busy slots become a dev-only fixture, never used in staging/prod
- [ ] Structured actions endpoint (`/plans/{id}/actions`) resumes the graph
- [ ] Gemini via `google-genai`; LangSmith `@traceable` with `plan_id`, `user_id`, `stage`, `env` metadata
- [ ] Delete legacy: `graph.py`, `nodes/`, `orchestrator.py`, `state/memory.py`, `SqliteSaver`, `USE_AGENT` flag
- [ ] Agent scenario tests with a fake LLM

Mobile
- [ ] Plan card rendered from plan state; Select / Confirm buttons call `/actions`

**Done when:** a solo user can go from request to confirmed booking, and the model has no path to book without the Confirm tap.

---

## Phase 4 — Multi-user groups

**Goal:** several people chatting with SeatAll in one group. Design: `ARCHITECTURE.md` §16.

API / worker
- [ ] Groups + membership endpoints, invites
- [ ] `POST /groups/{id}/messages` → write Firestore → enqueue Cloud Task (deduped per group) → `202`
- [ ] Worker: debounce, Postgres advisory lock per group, batch new messages, re-enqueue if more arrived
- [ ] Respond gate (rules first, cheap LLM check for unclear messages)
- [ ] Speaker attribution in `understand`; conflict surfacing and quick polls
- [ ] Voting: one vote per attendee, **majority threshold** (2 → both, 3 → 2, 4+ → 75%), **no deadline**; graph resumes when the threshold is reached; reject-with-reason (`suggestion_rejections`)
- [ ] Group kinds: `personal` (individual chat with SeatAll), `pair` (1:1), `group`; aliases, cadence, norms; `one_off` groups archived after the meetup
- [ ] Guests: `guests` table, one-time invite link, preferences via link or stated by a friend, conversion on sign-up
- [ ] Roles: `group_members.role` (admin|member) and `plans.host_id`; host-only booking actions, admin-only member management, 403 + audit event otherwise
- [ ] RSVP (`going` / `maybe` / `declined`): declined members excluded from ranking, availability, voting and memory for that plan; party size updates; `final_only` notifications
- [ ] "Can't make it" (before or after booking) → host chooses **opt out** (no other change) or **reschedule** (plan back to `DRAFT`, `revision + 1`); host can't go → hand off hosting in chat, else prompt an admin; event cancelled → tell everyone
- [ ] Host defaults to the plan's creator (proposer)
- [ ] Notifications: plan created, vote needed, host nudge (anytime), booking confirmed / cancelled / rescheduled, cadence reminder; `push_tokens` + `notifications` log
- [ ] Privacy: only aggregated availability / preferences shown in the group
- [ ] Members without a connected calendar: SeatAll asks them in the group ("Mike, does Fri 7 pm work?") and their answer counts as availability; nudge to connect
- [ ] Firestore writers for messages and live plan snapshots; security rules (members read, nobody writes)
- [ ] Expo push to members not in the group
- [ ] Tests: two members sending at once, majority thresholds for 2 / 3 / 4 / 6 voters, non-host tries to confirm (403), declined member tries to vote, declined member's diet not applied, reschedule resets the plan, hold expiry

Mobile
- [ ] Groups list, group chat with multiple senders (Firestore listeners); individual chat with SeatAll
- [ ] Pinned plan cards, in-chat voting with progress ("3 of 4 needed"), RSVP buttons, plus-ones
- [ ] Book button visible only when `hostUid` = current user; "Hand off host" for admins/host; host "Nudge" button
- [ ] Mockups from Minhae's list: 1:1 plans, guest link flow, several venue photos, deposit/cancellation policy, no-reservation venue, opt out vs reschedule, booking failed after confirmation, how often the group meets
- [ ] Push notification handling

**Done when:** three test users in one group can plan, vote and book together from three phones.

---

## Phase 5 — Long-lived groups with many plans

**Goal:** a group with several past and upcoming outings still behaves correctly. Design: `ARCHITECTURE.md` §17.

- [ ] Plan resolver: explicit reference → strong match → new-plan intent → default → ask when unsure on booked plans
- [ ] Messages tagged with `plan_id` in Firestore
- [ ] Per-plan context builder (§17.3) + rolling `plan_summaries` + group summary
- [ ] Preference scope: plan by default; "Save to your profile?" confirmation for durable statements
- [ ] Lifecycle: `BOOKED → COMPLETED` Cloud Task, feedback + attendance prompt, `venue_history`, `groups.last_meetup_at`, checkpoint pruning
- [ ] Cadence reminders when a group misses its usual interval
- [ ] Recent-venue penalty in `consensus.py`
- [ ] Long-term memory per `MEMORY.md` §5: `PostgresStore` + pgvector (Vertex AI embeddings), `user_signals`, `memory_suggestions`; background consolidation task on plan completion; read path filtered to attendees
- [ ] Retention jobs: checkpoint pruning (30 days after close), unused memory expiry (12 months), signal decay
- [ ] "What SeatAll remembers about me" screen (view / delete memories, accept / dismiss suggestions); account deletion flow (`MEMORY.md` §8.3)
- [ ] Tests: "move it to 8" with two open plans, new-plan detection, stale preference not applied

Mobile
- [ ] Plan chip on composer, plan tags on messages, collapsed history

**Done when:** in a group with 3 booked plans, planning a 4th never modifies the others, and context size per run stays flat.

---

## Phase 6 — Quality, evals, hardening

Runs alongside Phases 3–5, finished before release.

- [ ] LangSmith eval dataset (~30 conversations incl. multi-user and multi-plan cases); nightly run
- [ ] Pass criteria: never books without confirmation, never invents a venue, never edits the wrong plan, correct stage after each turn
- [ ] Timeouts + retries (tenacity) on Places, Calendar, Gemini; friendly degradation
- [ ] Per-turn token budget, explore loop ≤ 3 rounds
- [ ] Metrics: node latency, tokens per run, funnel (plans → options → booked)
- [ ] Input limits (message length, IDs), prompt-injection cases in evals
- [ ] Load test: many groups at once, bursts in one group

---

## Phase 7 — Release

- [ ] `eas.json` (development / preview / production), `app.config.js`, bundle IDs
- [ ] Production GCP project / environment, promoted by release tag
- [ ] Error boundaries in the app
- [ ] Google OAuth consent screen: decide Testing (listed test users only; connections may expire after ~7 days — confirm) vs. publishing (Google verification; plan lead time). Production OAuth client with prod redirect URI
- [ ] Demo seed data: a group with history for the capstone presentation
- [ ] Runbook: deploy, rollback, rotate secrets, read traces

---

## What we are dropping

- `apps/mcp/` — archived
- `graph.py` + `nodes/` (fixed pipeline) and `orchestrator.py` (pure ReAct) — replaced by the stage-gated graph
- `state/memory.py` (`GROUP_MEMORY` etc.), `SqliteSaver`, `seatall.db`
- `data/mock_users.py`
- `langchain`, `langchain-google-vertexai` packages
- `/chat` and `/chat/stream` single-user endpoints — replaced by group messages

---

## Open questions

| # | Question | Default if undecided |
|---|---|---|
| 1 | One GCP project for everything, or separate staging / prod projects? | Separate projects |
| 2 | Keep mock booking for the capstone, or integrate a real provider? | Mock behind `BookingProvider` |
| 3 | Mobile distribution: EAS preview (QR) or App Store / Play Store? | EAS preview |
| 4 | Custom domain or default `*.run.app`? | `*.run.app` |
| 5 | Who can confirm a booking? | Plan host only (defaults to the plan's creator) |
| 6 | When does SeatAll speak in a group? | Mentions, replies to it, buttons, answers to its questions, plan changes |
| 7 | Write booked events to Google Calendar (broader permission) or send an `.ics` invite? | `.ics` invite; keep free/busy-only permission |
| 8 | Voting, guests, alternative plans, one-off archiving | See `MEMORY.md` §12 (questions 1–7) |

**Out of scope (team decision):** age / 21+, accessibility needs, favorite / blocked venues, blocked users, voting deadline, cancellation reasons, Outlook / Apple calendars. **Next steps, not built:** weather / traffic, more people joining after booking, live location.
