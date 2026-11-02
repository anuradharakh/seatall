# SeatAll — context for Claude Code

SeatAll is a UChicago capstone: a group-outing planner. Friends chat in a group, the agent
(`@SeatAll`) proposes venues, members vote, and the plan organizer books. This repo is the
**production system** (target: GCP), not a POC.

- **In scope:** `apps/api` (FastAPI + LangGraph ReAct agent, Gemini on Vertex AI) and `apps/mobile`
  (Expo, shipped as a **web** app). `apps/fake_booking` = the booking service (Alberto; a demo provider with its own Postgres schema).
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
make api          # :8080      make web   # Expo web http://localhost:19006 (Expo SDK 58 / React 19, Metro)     make booking  # :8090
make eval-validate  # check the agent scenarios in apps/api/evals/scenarios (no Gemini)   make eval-routing  # the routing label set through real Jev   make eval-yes  # the booking yes check (rules + Jev)
make triggers     # event-driven nudges, a pass every 30 s (ARGS=once; ARGS="once --advance-hours 25" to fast-forward)
make demo         # a demo-ready machine: db-up, migrate, reset-demo (asks), seed-events; then make api / booking / web
make seed-events  # ~24 made-up demo events dated from today (local only, no API calls)
make e2e          # browser end-to-end tests (Playwright, apps/mobile/e2e) against the running api + web; makes and removes "E2E …" data
```

Local DBs: `seatall` (dev) and `seatall_test` (wiped by tests) in container `seatall-postgres`.
Prod plan: Cloud SQL instance `seatall-db`, database `seatall`, user `seatall_app`.
Gemini needs `gcloud auth application-default login` on the Mac (Anu does this herself).

CI: `.github/workflows/ci.yml` runs the tests on every PR (events, API, booking, web type check). Container files: `apps/*/Dockerfile`. Deployment plan: `docs/DEPLOYMENT_PLAN.md` (nothing is deployed).

## Code map (data + memory + booking)

- `apps/api/app/registry/outings.yaml` + `outings.py` — the team's slim outing sheet (`docs/SeatAll_Outings_Slim.xlsx`, kept out of git; regenerate with `python3 scripts/build_outings.py`): 32 activities in 5 categories, each with where, how it's booked and the words Jev reads, plus 16 occasions in 7 rule groups. Estimates: hints only. Used by `app/agents/routing.py` (S24b: Jev answers What / Where / Occasion in one call, `SEATALL_ROUTING=on` by default since S24c batch 7).
- `apps/api/app/agents/prompts/` — the system prompt as files (S24a): `identity.md`, `rules.md`, `tools.md` frozen; `strategy/` editable (GEPA may change only this; `restaurants.md` = finding places, `tables.md` = table check and booking; in routing `on` mode they and their tools are left out by level: `search` for a confident non-food outing, `none` at someone's home). Assembled by `app/agents/prompt.py`.
- `apps/api/app/db/` — SQLAlchemy models (`models/`), `session.py` (`DATABASE_URL`), `base.py`.
- `apps/api/migrations/versions/` — `0001_initial` (27 tables), `0002_group_aliases_norms`, `0003_plan_thread_id`, `0004_pending_actions`, `0005_booking_provider_fields`, `0006_agent_triggers`, `0007_weather_trigger`, `0008_conversation_reads` (unread counts), `0009_moods` (mood boards), `0010_event_options` (a plan option can be an event), `0011_usual_times_per_day` (usual times stored per day: `monday_morning` … `sunday_evening`), `0012_participant_seen_at` (when someone first opened a plan: the Plans tab's invitations).
- `apps/api/app/data/directory.py` — users/groups from Postgres in the record shapes `resolution.py`
  uses (`USERS`, `GROUPS`, `MOCK_USERS`, `MOCK_GROUPS`), 30 s cache, `override()` for tests. IDs are UUID strings.
- `apps/api/app/persistence/checkpoint.py` — `PostgresSaver` pool + `setup_tables()`.
- `apps/api/app/persistence/calendar.py` + `app/security/crypto.py` — Google Calendar connections in Postgres, refresh token encrypted (KMS in prod, local key in dev). No SQLite anywhere in `apps/api`.
- `apps/api/seed/` — `data.py`, `mock_calendars.json` (dev-only: only marks who "has a calendar" in a plan's scheduling summary; availability reads real connections),
  `accounts.local.json` (git-ignored test Gmail mapping).
- `apps/api/app/services/place_photos.py` + `app/routers/places.py` — venue photos (UX refresh B3): `GET /api/places/photo?place_id=` finds the place's first Google photo and redirects to it (key stays on the server, browser keeps it a day); the web's `VenuePhoto` lays it over the card. Nothing stored; the agent's search is unchanged.
- `apps/api/app/memory/profile_prefs.py` — your own preferences from the Profile and onboarding (`GET/PUT /api/me/preferences`, UX refresh B4): a field is replaced, `[]` = none, `declined` = prefer not to say, `field_meta.source` profile | onboarding. Web: `src/components/PreferencesPanel.tsx` (tiles + sheets, and the Profile's usual week), `src/prefs.ts` (choices, labels), `app/onboarding.tsx` + `OnboardingScreen.tsx` (offered on Home and Profile, never forced).
- `apps/api/app/services/rhythm.py` — how often a group (or two friends) go out (readiness plan C7, C11): the stated habit in `groups.recurring` (the admin's "We usually meet…" in Group info, `PUT /api/groups/{id}/rhythm`) or the usual gap from 3+ past outings; `GET /api/me/noticed` (Home's "SeatAll noticed": past the rhythm, nothing planned), `GET /api/me/friends/{id}/together` (nights out, rhythm, the outings). No schema. The seed adds past outings to the demo groups so it shows locally. What a group usually does (`usual_outings`, from `plans.subcategory`) shows as "Usually:" in Group info and in `recall_memory` (`group_habits`); where it went (`last_outings`: the last 3 settled places) is in a group chat's plan block and in `group_habits.last_places`, for "same as last time" (2026-11-04).
- `apps/api/app/services/curated.py` — C6: curated events for each of your groups (most recently active 3; or just you), from the events list by the group's interests as the mood, then how many are free; `GET /api/me/curated`. Web: `CuratedEvents.tsx` (card, `useCurated`), Home's "Picked for …" (or inside "SeatAll noticed" as one card, the noticed group's events first via `?first=`), `CuratedScreen`; "Let's go" = `nav.openCuratedEvent` (the chat with it typed in).
- `apps/api/app/chat/again.py` — a past plan's "Plan it again" (2026-11-03, `POST /api/plans/{id}/again`): SeatAll's line from the plan record (place, weekday, time, party; "You never settled…" with the voted places), posted in the group's chat (anyone's yes starts it, like `offer.py`) or, with no group, opening the private chat (`again_plan_id` on `/chat/stream` gives the first reply the line as context); nothing booked or created. `plans.current_plan` no longer picks a past plan as a chat's default. Web: `PastPlan` in `PlanDetailScreen.tsx` (photo card, grey booking via `BookingBanner past`, Said yes / Didn't answer), the Plans tab's Past chip (`PastCard`), `nav.openPlanAgain`.
- `apps/api/app/services/nearby.py` — C14: nearby places with a table for the plan screen's "Suggest a different place" (the scout's search and table check, nothing saved until a pick; a pick is looked up again; a guest's pick is suggested to the organizer). Web: `NearbyPlaces` in `SuggestScreens.tsx`; `src/planDisplay.ts` has the shared table line.
- `apps/api/app/memory/turn_downs.py` — A5: why someone turned a place down (`note_why_not`), their own short phrase with no fixed list (the same meaning shares one phrase by embeddings), in `activity_events` → `rejects:<reason>` signals; only the speaker's own reason.
- `apps/api/app/agents/outing_ideas.py` — A1: while no outing is named, the outing block lists what the people love doing (onboarding's `activity_interests`, counted, never who) and what the group usually does, and the agent suggests one or two; `resolution.rank_activities` also fills the plan profile's `activities_loved`.
- `apps/api/app/persistence/plans.py` `plan_name` / `plan_place` — a plan is never named after a place; its place is booked → chosen → the vote leader. Web: `src/planDisplay.ts`, `src/components/PlanCover.tsx` (the outing type's bundled picture when no place is picked).
- `apps/api/app/memory/moods.py` — mood boards (UX refresh B5, `GET/POST/PUT/DELETE /api/me/moods`, table `moods`; PUT renames a mood or changes its pictures). Web: the Moods tab ("Inspiration Gallery": full-width cards, M1 of the mood redesign, `docs/ux_refresh_report.md` §7), `mood/create`, `mood/result`, `mood/who` ("Who's coming?": `src/components/MoodWho.tsx`; a saved mood's Find places goes to a group chat, a new group or the private chat) (`src/components/MoodScreens.tsx`), `src/moods.ts` (the 51 bundled inspiration pictures in `assets/moods/`, Unsplash licence, each tagged with one of our vibe words, and the request a mood becomes). "Find places" types the request into the chosen chat; nothing is sent until the person sends it. The words typed with a mood are not in that request: `mood_id` rides along with the first send (`/chat/stream`, `POST /api/conversations/{id}/messages`) and the agent gets them as context (`moods.agent_note` / `with_note`, never posted; only the sender's own mood). A mood's vibes need 2+ pictures and a quarter of the picks (`vibesOf`).
- `apps/fake_booking/` — booking service: `app/store.py` (SQL), `migrations/` (schema `booking`), `scripts/setup_database.py` (role + schema), own tests and README. SeatAll talks to it only via `app/services/booking_provider.py` (HTTP).
- `apps/mobile/app/` — Expo Router routes (UX refresh step 3): `(tabs)/` = Home / Plans / Moods / Friends / Profile; `messages`, `chat/[id]`, `plan/[id]` (+ `change`, `time`, `place`: Suggest a change, UX refresh step 10), `friends/add`, `friends/[id]` (a friend's profile, V14), `group/new` and `group/[id]` (Group info, V16) (Find friends, the 3-step Create group: `FriendFlows.tsx`, step 11a; `group/new?with=` opens it with the Friends tab's selection picked), `onboarding`, `curated` (curated events, coming soon, V6), `concierge` (the private SeatAll chat, mounted once in `_layout.tsx` so it survives navigation). `_layout.tsx` = header (Messages icon, bell), calendar reconnect banner, notifications. `src/session.tsx` = who is signed in (kept in the browser until S12), `src/navigation.ts` = every jump between screens. `src/constants/theme.ts` + `src/components/ui/` = the shared theme and UI kit.
- `apps/mobile/src/components/` — `MyPlansScreen` (the Plans tab, "My Plans": invitations until you open the plan, drafts until it's booked or an event is picked, upcoming, can't make it; no answering on the tab; `seen` / `decided` in `/api/me/plans?all=true`; "+ Start a plan" opens the "Who's this plan with?" sheet, `src/startPlan.tsx`), `MessagesScreen` (the header's Messages icon: every group chat, plan chat and past 1:1 SeatAll chat, with search, filter chips and a plan strip; New chat opens the start sheet; `GET /api/me/conversations`, `app/chat/hub.py`; unread counts on the rows and the icon, `app/chat/reads.py` + `src/unread.ts`, `POST /api/conversations/{id}/read`), `GroupChatScreen` (chat, vote cards, the organizer's "Remind to vote": `POST /api/plans/{id}/remind-votes`, once an hour), `BookPanel` (Book / Cancel), `PlanDetailScreen` (tap a plan on Home: time, place, guests, booking + cancellation window, I'm in / leave, cancel plan, open chat), `HomeScreen`, `NotificationsPanel`, `RichText`.
- `apps/events/` — events ingest service (branch `events`): five sources (SeatGeek, Choose Chicago, Grok/X, Luma, Muse) → per-source tables → deduplicated `events.seatall_events` + mood embeddings; the app reads it through the read-only role `events_reader`. Docs: `docs/events/`. The agent's `search_events` tool (`apps/api/app/services/events_search.py`) reads it; `search_events` shows event cards (`EventCard.tsx`) with a % match from the group's availability (`plan_availability.fit`, counts only); `choose_event` saves a picked event as a plan option (votes, RSVP, time from the event; never bookable, the plan screen shows Get tickets). Own venv, tests `make test-events`, `make psql-events`.
- `docs/ARCHITECTURE.md` — the diagrams (system, agent run, confirmation gate, venue cancellation, data, deployment).
- `apps/api/tests/fixtures/` — Beste's original mock personas/groups (fixed `user_001` ids) for the
  resolution scenario tests; `tests/db/` = tests against real Postgres.

## Status (update this section after every commit)

Branch `feature/postgres-memory` (tracks origin; many local commits are **not pushed**: push only when Anu asks).
Everything runs **locally**; nothing is deployed and GCP has not been touched. `apps/mobile/package-lock.json` is committed since the SDK 58 upgrade (branch `feature/ux-refresh`).

**Done and committed (local):**
- S1–S2 Postgres + schema; S4 seed (12 people + **4 demo groups**: Wine Thursday, SeatAll Team, Veg Friends, Booking UI Test; `make reset-demo`); S5 directory adapter; S6 short-term memory.
- S7 plans/options/bookings through the agent tools **and the web Book / Cancel buttons** (`POST /api/plans/{id}/book`, preview then confirm).
- S8 live group chat (SSE + LISTEN/NOTIFY); S9 long-term memory; S15 plan flows (RSVP, suggest a change, reschedule, hand off, cancel plan, availability slots, plan versions); S16a/b calendar in Postgres (encrypted, free/busy only, signed OAuth state; S16c contacts import not built).
- **ReAct agent is the only agent** (flag and fixed pipeline removed 2026-10-11). One memory per plan; plan facts re-read from the tables; code-enforced confirmation (`pending_actions`) for book / cancel booking / cancel plan / reschedule / hand off, and for accepting a suggested time (`decide_suggestion`); `update_plan_details` (title, party size, occasion) needs no yes (decided 2026-10-24). No tool relies on a model-set `confirmed` flag. Named times ("lunch", "afternoon") resolve on the server (`services/time_text.py`).
- **Booking service on Postgres, BK1–BK6** (schema `booking`, role `booking_app`, own Alembic): service key, prod guards, `/health/ready`; SeatAll reconciles with it (`services/booking_sync.py`), so a venue-side cancellation puts the plan back to planning, tells the group, and the agent offers another table (demo trigger `POST /api/demo/plans/{id}/venue-cancel`, needs `SEATALL_DEMO_TOOLS`). Plan: `docs/BOOKING_SERVICE_ROLLOUT_PLAN.md`.
- The agent reads the group chat it was not mentioned in (up to 15 messages since its last reply, as context) but answers only on `@SeatAll` or when the person it just asked a question replies (`agent_runner.unseen_chat`, `runner._with_background`, `answers_agent_question`; agent replies keep `reply_to_id`).
- Web: Home shows real plans (`GET /api/me/plans`); the bell shows real notifications (`GET /api/me/notifications`, polled every 8 s); the agent's Markdown renders properly; landing screen lists Anu second and labels a never-filled-in person "Guest".
- S24a (merged, PR #20): the system prompt split into frozen files and an editable `strategy/`. S24b: Jev outing routing (What / Where / Occasion); **on by default** since S24c batch 7 (real Jev: restaurant level 100% on 126 cases × 3, median 89 ms; scenarios on 63/63 vs off 62/63). S24c (PR #30, merged): the design audit and fix plan, batches 0–7 done; the vote rule on branch `feature/vote-rule` (`docs/AGENT_DESIGN_AUDIT.md`, `docs/AGENT_FIX_PLAN.md`, `make eval-scenarios`).
- S24c smarter yes (branch `feature/smarter-yes`): the booking yes check is the rules (`confirmations.is_affirmative`, "let's do it" fixed) then, for a reply they refuse, Jev against the exact summary (`app/chat/yes_gate.py`, 0.85, hard no's first; `make eval-yes`). The plan block shows the speaker's waiting summary (`plan_context._waiting_line`), so a reply that isn't a go-ahead gets one short re-ask. On top (branch `feature/move-shows-tables`): a time move's summary says which places have a table at the new time before the go-ahead (`tables_at_new_time`, `booking_flow.recheck_options(at=)`), open times closest first. Add to calendar (branch `feature/add-to-calendar`): a booked plan shows "Add to Google Calendar" (a pre-filled link) and an `.ics` file in the booking banner (`app/services/calendar_links.py`, `GET /api/plans/{id}/calendar.ics`); no calendar permission. Writing the event straight into connected calendars waits for Anu (a scope beyond free/busy, and an event-id table). RSVP on the web (branch `feature/rsvp-screens`): an "Are you in?" card pinned under the chat header for the chat's newest plan (asks again after a time move, which resets answers), "Your answer: … · Change" with Works for me / Can't make it / Not sure yet on the plan screen (wording and the opt-out step from `SeatAll UX Design/`); a cancelled plan shows who cancelled it and when, with no answers or votes, a "Your answer needed" chip on Home (`my_rsvp` in `/api/me/plans`); `apps/mobile/src/components/RsvpPanel.tsx`. Voting anywhere: the chat's newest vote card and a "Places" section on the plan screen list every place with Vote / Your vote (another place moves it), until the plan is booked, cancelled or over, or you declined (`VotePanel.tsx`; before, only the options card could vote, and it scrolls away). Rules decided 2026-10-28: a time move asks everyone again, including people who had declined; on a booked plan the organizer's alert says when the table size no longer matches who can still come; a place the restaurant cancelled is labelled in the vote list (votes kept) until booked again. Every RSVP / voting / cancelled-booking case, with what is fixed and what still needs a decision: `docs/QA_TEST_PLAN.md` §5b.
- Repeat-call loop fixed (branch `fix/agent-repeat-call`, 2026-11-09): the agent could call the same tool with the same details over and over in one turn (`set_plan_time` 8 times at "ok, let's move it to Sunday", until the step cap). The confirmation gate's next step is now the reply, and `app/agents/repeat_guard.py` stops a third identical call with an unchanged answer and ends the pass with one tool-free reply; the step cap is 15 rounds (`SEATALL_MAX_TOOL_CALLS`, was 8). `docs/AGENT_FIX_PLAN.md` "After the batches".
- Separate plan in the same chat (branch `fix/separate-plan`, 2026-11-09): a different outing while a plan is open got saved into that plan (no tool could start a second one). `start_new_plan` makes it (the speaker organizes; the open plan unchanged), routing's turn moves to the new plan (`routing.move_to_new_plan`: the old plan's outing type back, no carried occasion), the turn leaves the old plan's memory. `docs/AGENT_FIX_PLAN.md`.
- S23a: live Jev speak gate for group/plan chats (`app/chat/gate.py`, threshold 0.6, tag-only without a Jev key). A4: after the gate says no in a group chat with nothing planned, friends agreeing on an outing get one offer to start a plan (`app/chat/offer.py`, Jev 0.7, once a week per chat); anyone's yes within 30 minutes starts it and they organize. What runs after a chat message (the agent, an offer's yes, Plan it again, the gate) is one function, `app/chat/dispatch.py`, called by the chat API and by the scenario runner. S22g: shared chat opens with a plan-data summary, never the private reply (`plan_summary.py`).
- S22a (branch `feature/plan-constraints-and-invites`, local only): price requests saved on the plan (`set_plan_budget`, `plans.budget_tier` wins in `build_plan_profile`, shown in the plan block). S22b: adding someone in a private chat is confirmed first (`confirm_invite`), adding is additive (`replace_people` for "just me and X"). S22c: invited people get an `invited` alert and a line in the plan chat (not in group-chat plans). S22d: Home and alerts open a plan's shared chat when it has no group (`plan_chat_id` in `/api/me/plans`). S22 complete (`docs/ROLLOUT_PLAN.md` §S22).
- S21 (merged, PR #9): decision log `app/agents/decisions.py` → `activity_events` (`type = agent_decision`) + LangSmith. S21b: `get_plan_status` tool (`app/agents/plan_status.py`, pure `blockers()`). S21c: `cast_my_vote` (the sender only). S21d: booking warnings in the confirmation summary (re-checked at the yes). S21e: event-driven nudges (`app/agents/triggers.py`, `make triggers`, table `agent_triggers`). S21f: reply classifier in shadow mode (`app/chat/reply_classifier.py`, off by default; regex stays authoritative). S21g: Jev backend (`typesafe-sdk`, key `JEV_API`; note PyPI `typesafe` is an unrelated package). S21 complete; next is the eval harness.
- S10: pre-run done by Claude (`docs/QA_TEST_PLAN.md` §7); **the team's own two-browser run is still open**.

**Not done / waiting:**
- S3, S11, S13, BK7 (Cloud SQL, Cloud Run) need Anu's explicit GCP approval. BK8 demo readiness follows.
- **S12 login** (a user picker stands in; `user_id` travels in the URL). Plan: email + password for the test people (one shared dev password) and Google sign-in, cookie sessions.

## Known gaps (next candidates)

- **Availability-first:** partly done in S24d: `scout_venues` checks the top 5 places for a table before they're shown (`app/services/venue_scout.py`). Every demo restaurant has dinner seatings (17:00, 18:30, 20:00, 21:30); brunch (10:00, 11:00) and lunch (every 30 minutes, 12:00–15:00) only where Google's `servesBrunch` / `servesLunch` say so (a fixed share by place ID when Google doesn't say), picked once at the venue's first registration. Still open: brunch only on weekends needs a day-of-week column on `booking.slot_templates`.
- Booking needs at least one vote and the top choice (a tie for the top is fine), in chat and on the button (decided 2026-10-26; `plan_status.vote_refusal`). The organizer's "Remind to vote" is built (button and `@SeatAll remind everyone to vote`, PR #34).
- Tagging friends in chat; web screens for notes; group rename.
- `/chat` needs a real user since A3 (no `"user_001"` fallback); proving who they are waits for S12 login.
- Four real emails remain in git history (`tests/fixtures/mock_users.py` was fixed in 688f5de); removing them needs a history rewrite and force-push, which needs Anu's approval.
- `make migrate-redo` and `make db-reset` wipe the dev database (keep using `make reset-demo` for a clean chat).
