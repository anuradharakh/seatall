# Readiness plan: from "coming soon" to tested (drafted 2026-11-02)

Where we stand after UX v2 (PR #45) and the Plans tab rule (PR #46): every screen is built, but about 17 features are
shown as "Coming soon" with nothing behind them, a few agent paths are untested or missing, and our testing is strong
on the API and the agent's guards but has no end-to-end test of the app itself. This plan says what to build, what to
drop, what to decide, and how we test the edge cases. One phase at a time; each step is its own commit and PR, as today.

**Rules that stay:** plan before code; Anu reviews every schema and memory change; nothing is sent or booked without
the person's own action; no dietary need tied to a name; GCP only with Anu's explicit approval.

---

## 1. The coming-soon features: build, keep or drop

Each one gets a verdict, so nothing stays "coming soon" by accident. **Build** = we do it in this plan; **Later** =
real, but after the demo (stays "coming soon"); **Drop** = remove it from the screen (it isn't worth the cost now).

| # | Feature (screen) | What it needs | Verdict | Why |
|---|---|---|---|---|
| C1 | "Seated this month" count (landing) — **built (P2)**: `GET /api/stats/seated`, people at confirmed bookings this month, one total, no names; "Be the first seated this month" at 0 | A count of booked plans this month, no schema | **Build** (small) | One query; makes the landing honest |
| C2 | Continue with Google / sign in (landing) | S12 login: cookie sessions, Google sign-in, a dev password for test people | **Build** (large) | Needed before anyone outside the team uses it; also fixes `user_id` in URLs and the `"user_001"` default |
| C3 | Find my friends / Sync Contacts (Find friends, Friends) | Google People API scope (a web app can't read phone contacts) | **Drop** | A big new permission for little gain; @username and email work |
| C4 | Verify by text (booking sheet) | An SMS provider (Twilio), cost | **Drop** | The demo provider doesn't need it; the phone stays as typed |
| C5 | Profile photo (onboarding, Profile) | Upload + storage (GCS bucket), moderation | **Later** | Initials avatars are fine for the demo |
| C6 | Curated events feed (Home card, curated screen) — **built (P5)**: for each of your groups (the 3 you've talked in most recently), the 3 best events of the next two weeks from the events list: closest in meaning to what the group loves doing (its interests as the search's mood, no category list), then when most of it is free (counts only); someone in no group gets events for their own interests in their private chat (decided 2026-11-02). Home shows the first group's, See all lists every group; "Let's go" types "@SeatAll let's go to …" into the chat, unsent. Nothing invented (`app/services/curated.py`, `GET /api/me/curated`, about 1.5 s) | Master's events service + the group's tastes; no schema | **Build** | Events exist now: show the 3 best events for your groups, each opening the chat with "Let's go to X" ready |
| C7 | **Rhythm — built (P2)** (Home "SeatAll noticed", Group info, friend profile; decided 2026-11-02) | The group's stated habit (`groups.recurring`, exists: "weekly, Thursday") set in Group info, or the usual gap learned from 3+ past outings; no schema | **Build first in P2** | "You usually meet on Thursdays; nothing's planned this week. Start a plan?" on Home; "usually meets" in Group info; "you go out about monthly" on a friend's profile. The nudge *inside* the group chat needs a plan-less trigger kind: added to B-V7 (Anu) |
| C8 | SeatAll nudges mute (Group info) | `group_members.nudges_muted_at` (schema, Anu) | **Later, with push notifications** (decided 2026-11-02) | Not needed yet: nudges are capped in code (4 per plan, 2 h apart, each moment once; offers once a week; "SeatAll noticed" has Not now) and alerts are bell-only, so nothing interrupts anyone; a mute would only hide "the plan is tomorrow". The coming-soon row is gone |
| C9 | Notification settings (Profile) | `users.notification_prefs` jsonb (schema, Anu) | **Later, with push notifications** (decided 2026-11-02) | With alerts only in the in-app bell, switching one off only means missing it; settings matter once alerts reach phones (then C8 is one more switch there). The coming-soon switches are gone; Profile says "You get every alert in the bell" |
| C10 | Message a friend (friend profile) | 1:1 chats (B-V5) | **Drop** → "Plan with {name}" | Decided 2026-11-02: SeatAll is a planner; plan chats already cover two people |
| C11 | Nights out / Together / rhythm (friend profile) | Past plans you both were in, no schema | **Built (P2)** (all three; rhythm restored 2026-11-02, see C7); **Drop** online dot | Real data we already have |
| C12 | What friends are up to (Home) | An activity feed (S18), privacy rules | **Later** | Needs a privacy decision on what friends may see |
| C13 | Day-of card (plan details) — **built (P2)**: on the plan's own day only: "Today, 7:00 PM at Beatrix", who's going, the booking code, I'm here / Running late (the plan's chat with it typed, not sent); nothing on other days | The plan's time, place, who's in, directions; no schema | **Build** | On the day the plan screen leads with it; uses data we have |
| C14 | Nearby places with a table (Suggest alternative) — **built (P5)**: "Find places nearby" on the Place tab runs the agent's search, ranking and table check (`app/services/nearby.py`, `GET /api/plans/{id}/nearby`) near the plan's area, else the leading place, for its day, time and party; nothing is saved by looking; a pick (`POST …/nearby/{place_id}`, looked up again, never taken from the browser) joins the plan's places last, and a guest's pick is also suggested to the organizer; restaurant or bar plans only. Also fixed: the screen took the first-ranked option as the plan's place (now the A10 rule) | search + table check for one area and time, no schema | **Build** (medium) | The agent already does it in chat; reuse `scout_venues` |
| C15 | Delete account (Profile) | S19 retention and deletion rules | **Later** | Needs the data-retention decision first |
| C16 | Invite someone not on SeatAll (Create group) | S14 guest links | **Later** | Real, but its own rollout step |
| C17 | Pick friends / curated "who's joining → review" | done (Pick friends) / covered by C6 | — | — |

**Decided (Beste, 2026-11-02):** the verdicts as above. **Done in P0:** the drops C3 (the landing's "See which friends
are here", the Find friends screen and the Sync Contacts card are gone), C4 (Verify by text), C10 (the friend profile's
button is "Plan with {name}") and rhythm. **Decided:** C6 for someone in no group shows events for their own interests, opened in their private chat. **Anu:** the
two columns in C8 and C9 (later, with push notifications).

---

## 2. Agent gaps

| # | Gap | Fix | Size |
|---|---|---|---|
| A1 | The agent ignores `activity_interests` (saved in onboarding since B-V2) — **built (P3)**: counted in the plan profile (`activities_loved`, no names); while no outing is named and SeatAll hasn't asked yet, the outing block lists them with the group's "usually" and the agent suggests one or two (`app/agents/outing_ideas.py`); a named outing gets none. Scenarios `vague_outing_suggests_interests` (5/6 on real Gemini) and `clear_dinner_ignores_interests` (4/4); the full set 28/28 | Read them into the person's profile block and routing hints ("loves bowling, live music"); a scenario that shows it | M |
| A2 | No scenario covers events (`search_events`, `choose_event`) — **built (P3)**: scenarios `events_whats_on`, `event_sets_the_time_for_the_organizer`, `guest_picks_event_time_not_set`, `events_list_empty_nothing_invented` (E22), with made-up events in the scenario (`setup.events`, `events_list: empty | fails`); 11/12 then 8/8 on real Gemini, the full set 31/32 (the miss: `natural_yes_books`, unrelated). They found two bugs, both fixed: picking an event in a later message failed (the model passes the option_id the plan block shows; `choose_event` now takes it), and a guest's pick was said to be "suggested to the organizer" with nothing sent (now `choose_event` files the time suggestion) | 4 scenarios: what's on this weekend; pick one → option with votes; event sets the time (organizer) / doesn't (guest); nothing invented when the list is empty | M |
| A3 | `ChatRequest.user_id` and `agents/context.py` default to `"user_001"` (gone) — **built (P3)**: `/chat` and `/chat/stream` need a real user (missing: 422, unknown: 400 "pick who you are"), the agent context has no fallback person; who the user is still comes from the picker until S12 | Require a real user (falls out of S12, C2) | S |
| A4 | A plan can't start from plain chat without `@SeatAll` — **built (P3)**, decided by Beste 2026-11-02: in a group chat with nothing planned, friends agreeing on an outing get ONE offer ("Want me to start a plan for bowling saturday? Just say yes."; Jev 0.7: agreeing scored 0.89–0.98, other talk ≤ 0.08); at most once a week per chat; nothing is created until someone says yes within 30 minutes, and whoever says yes organizes (`app/chat/offer.py`, `SEATALL_OFFER=off`) | Decide first (the speak gate is deliberate); if yes, the gate's "start a plan" intent opens one | D + S |
| A5 | Option rejection reasons aren't learned ("too loud", "too far") — **built (P3)**: `note_why_not` keeps the speaker's own reason in their words (no fixed list, decided by Beste 2026-11-02; the same meaning shares one phrase by embeddings), as `rejects:<reason>` signals; a reason said about someone else saves nothing (`about_speaker`). Scenarios `turn_down_reason_is_noted`, `someone_elses_reason_is_not_noted` 6/6; the full set 32/34 (misses: `test_001_happy_path` at the decline step, an old flake 6/70 before A5; `vague_outing_suggests_interests`, the known 5/6) | Save them as `user_signals` when someone says why they don't want a place | M |
| A6 | The group chat options card has no table line — **built (P2)**: `table_check` on each scouted venue (status, the time asked, up to 4 open times, party) → "Table for 4 at 7:00 PM ✓" or "No table at 7:00 PM · closest …"; kept out of saved options (it goes stale) | Send the table check (time, ✓ / closest) with each option, as `scout_venues` already knows it | S |
| A7 | "Invite more" on the plan screen — **built (P2)**: the plan's chat (group, plan chat, else private) with "@SeatAll add " typed | Prefill the plan chat with "@SeatAll add …" (chat accepts a prefill since V7) | S |
| A10 | The plan's name and picture were the first-ranked place even after votes moved — **built (P2)**: a plan is named from its title / group / people, never a place; its place is the booked one, else the chosen one, else the vote leader ("Top pick: X · 2 votes"); with no place, a picture of its outing type (`plans.subcategory`, saved by routing and kept current) from the bundled onboarding pictures. The outing type also feeds `does:` signals and a group's "Usually" (Group info, `recall_memory.group_habits`) | Name and place rules in `persistence/plans.py` (`plan_name`, `plan_place`); web `planDisplay.ts`, `PlanCover.tsx` | S |
| A8 | Out-of-date docs (`AGENT_DESIGN.md` says `search_events` isn't built; "21 scenarios") | **Done (P0):** AGENT_DESIGN and the evals README | S |
| A9 | Live checks never run by a person: "ask dietary once" for a new user, dietary privacy in group chat — **built (P3)**: scenario `new_user_asked_dietary_once` (asked once, skipped, never again: 3/3); group privacy already had 6 scenarios; what a person must read is the manual checklist in QA_TEST_PLAN §5d (E42, three steps for L4). Found: the question is sometimes worded to Sam in Beste's private chat | Add to the manual run (§4) | — |

---

## 3. Data and configuration (so the app works on every machine)

| # | Gap | Fix | Owner |
|---|---|---|---|
| D1 | **Built (P1):** `make seed-events` (apps/events/scripts/seed_demo.py): 24 made-up events dated from today, labelled "SeatAll demo data", local only, each run replacing the last. Was: the events table is empty locally, so events features find nothing | A **demo events seed**: `make seed-events` loads a fixed JSON of ~40 real-looking Chicago events (no API calls, no cost), and the live `make ingest` stays for real data | us + Anu |
| D2 | **Settled (P1), no code:** a venue's seatings are picked once, when it's first registered, so old local venues kept dinner only; `make demo` (its reset) empties the booking service's venues, and they register again with brunch and lunch. Was: local booking venues only have dinner seatings (17:00–21:30), though master supports brunch/lunch | Re-seed the booking service from master's slot templates (`make migrate` + its seed) and add it to `make fresh` | Alberto |
| D3 | `test_book_endpoint::…offers_other_times_when_full` fails on master (11 am now has a table) | **Done (P0):** the test asks for 03:00, which no venue serves | us |
| D4 | Old test plans clutter local data and never expire | **Rule decided and built (P0, Beste 2026-11-02):** no time, no booking and no message or change for 14 days → folded away on the Plans tab ("Show older plans"), left off Home, never cancelled. `make reset-demo` still clears local test data (run it yourself: it deletes every local plan) | done; reset by hand |
| D4b | Too many old drafts and chats to wade through | **Built (P0):** the organizer deletes a draft from its card, or all their older drafts at once; it's cancelled for everyone and its chats leave Messages (cancelled plans' chats are hidden there). The Plans tab now loads up to 200 plans | done |
| D5 | **Built (P1):** `make demo` (Postgres, migrate, reset (asks), demo events). One command to a demo-ready machine | `make demo` = db-up, migrate, reset-demo, seed-events, booking seed, start api + booking + web | us |

---

## 4. Edge cases and how we test them

We test in four layers; each edge case lives in the cheapest layer that can catch it.

| Layer | What | Runs | Today |
|---|---|---|---|
| L1 Unit + DB tests | Rules in code: who may do what, state changes, migrations | `make test` (no Gemini) | ~640 tests |
| L2 Agent scenarios | What the agent says and which tools it calls, in a scripted chat | `make eval-scenarios` (real Gemini) | 26 scenarios |
| L3 App end-to-end (new) | A real browser clicking the real app against the local API | `make e2e` (Playwright, headless) | none |
| L4 Manual two-browser run | Two people at once, the feel, the copy | A checklist, once per release | S10 still open |

### 4.1 The case matrix

Every case is a **who × plan state × action**. Who: organizer, invitee (not opened / opened), group admin, member,
someone who left, someone who declined. Plan state: draft (no time, no place), planning (options), ready to book,
booked, venue-cancelled, event plan, cancelled, past. Below are the cases we will write down and cover (IDs go into
`docs/QA_TEST_PLAN.md` §5d, with the layer that covers each).

**Invitations and the Plans tab** (PR #46)
- E1 Invited in a group chat, never opened → Invitations; opening the group chat → Drafts (L1 ✓, L3)
- E2 Invited from a private chat → `invited` alert + Invitations; tapping the alert opens the plan → Drafts (L3)
- E3 Invited, then removed by the organizer before opening → gone from the tab (L1)
- E4 Opened, time moved (answers reset) → stays in Drafts, "Are you in?" asks again (L1, L3)
- E5 Two invitations for the same group → each its own card; opening the group chat opens both (L1)
- E6 Booked plan, invitee never opened → still an invitation, opening shows the booking (L3)

**Groups** (B-V6)
- E7 Admin tries to leave → told to hand on admin; hands on, then leaves (L1 ✓, L3)
- E8 Organizer of an open group plan leaves → refused until handed off (L1 ✓)
- E9 Member leaves with a vote on an open plan → vote removed, organizer told, plan ranking updates (L1)
- E10 Someone who left is added back → sees the chat again, not the old plans they declined (L1)
- E11 Last member leaves → group archived, gone from everyone's lists and the agent's directory (L1)

**Voting and booking**
- E12 Tie at the top → Book allowed on either (today's rule), the organizer sees "It's a tie" (L1 ✓, L3)
- E13 Organizer books while a guest is changing their vote → the vote check is re-run at the yes (L1)
- E14 Booking service down → clear message, nothing saved as booked (L2 ✓ scout; L1 for the button)
- E15 Venue cancels a booked plan → plan back to planning, group told, places labelled (L1 ✓, L3)
- E16 Table size changes after people drop out → the organizer's alert says so (L1 ✓)
- E17 Event plan → no Book button, "Get tickets" link; votes work (L3, L2 new)

**Time and availability**
- E18 Plan in another time zone / DST week (L1 ✓ some)
- E19 Brunch request → venues with brunch seatings only (after D2) (L2)
- E20 Nobody has a calendar or usual times → availability says so, never invents (L1 ✓)

**Agent honesty and privacy**
- E21 Search finds nothing → says so, invents nothing (L2 ✓)
- E22 Events list empty → says so, offers places (L2 new)
- E23 Someone's dietary need never named in a group chat (L2 ✓, L4 human read)
- E24 A non-organizer asks the agent to book / cancel → refused with who can (L2 ✓)
- E25 Gemini or Jev down → "Sorry, I couldn't finish that", chat still usable, Try again works (L1, L3)

**Two people at once** (L4, some L3)
- E26 Two members vote within a second → both counted, the card updates live for both
- E27 Organizer cancels while a guest has the plan open → the guest's screen shows it cancelled on refresh, no buttons that can't work
- E28 Network drops mid-chat → the message isn't lost; reconnect replays what was missed (SSE)

**Accounts and data** (after S12)
- E29 Sign out and in as someone else → no data from the last person on screen
- E30 A URL to someone else's plan → 403, a friendly "not your plan"

### 4.2 The new end-to-end tests (L3) — first three built in P1 (`make e2e`; QA_TEST_PLAN §5d)

Playwright against `make demo` data, in `apps/mobile/e2e/`, `make e2e`. The agent is replaced by recorded replies
(the same replay idea as the scenarios), so they run without Gemini, fast and free. First set, one test each:
landing → sign in → onboarding; Start a plan → private chat → plan chat; group chat → options → vote → Book preview →
confirm; invitation → opened → draft; Group info add / hand on / leave; Moods → result → find places; Profile
preference edit; the events card → Get tickets (E17).

---

## 5. Order of work

| Phase | Steps | Needs first |
|---|---|---|
| **P0 Clean base** (1–2 days) | D3 test fix; D4 reset + stale-plan decision; A8 docs; C10 Message → "Plan with" and remove C3, C4, rhythm/online | the drop verdicts |
| **P1 Test harness** (2–3 days) | D1 events seed; D2 booking seed; D5 `make demo`; L3 Playwright set-up with the first 3 flows; write §4.1 cases into QA_TEST_PLAN §5d | — |
| **P2 Cheap real features** (2–3 days) | **C7 + C11 rhythm first**, then C1, C13, A6, A7 (no schema); demo past outings in the seed so rhythm can be seen | — |
| **P3 Agent** (3–4 days) | A1, A2 (+ E22), A5; run `make eval-scenarios` 3× and record | Gemini access |
| **P4 Schema features** | ~~C8 mute, C9 notification settings~~ → **Later, with push notifications** (decided 2026-11-02): the coming-soon rows removed, no schema | — |
| **P5 Bigger features** | C6 curated feed, C14 nearby places | P1 events seed |
| **P6 Login** | C2 / S12, which closes A3 and E29–E30 | Anu: session design |
| **P7 Acceptance** | L4 two-browser run with the team (S10 + E26–E28); fix what it finds | everything above |

GCP (S3, S11, S13, BK7) stays where it is: Anu's call, and nothing here depends on it.

## 6. What we need from people

Updated 2026-11-03, after P5. What blocks the plan now: **Anu's session design (P6)** and **Minhae's two-browser run (P7)**.

- **Anu:**
  - **Blocks P6:** the session design for S12 login (C2). Our proposal is email + password for the test people (one shared dev password), Google sign-in, and cookie sessions. Anu approves or changes it because it adds a sessions table and changes how every endpoint knows who is calling. Until it lands, the user picker stands in and `user_id` travels in the URL, so A3 and E29–E30 stay partly open.
  - **GCP (S3, S11, S13, BK7):** her explicit approval, before anything is deployed. Nothing in this plan needs it; BK8 follows it.
  - **Reviews:** every change before it merges (now PR #55: C14, C6; no schema).
  - **Later, with push notifications (her schema):** C8 `group_members.nudges_muted_at`, C9 `users.notification_prefs`, and the B-V7 plan-less trigger, so the rhythm nudge can appear inside the group chat.
  - **Her call, optional:** removing the four real emails from git history. It needs a history rewrite and a force-push.
- **Minhae:**
  - **Blocks P7:** owns the L4 two-browser run: S10 (the pre-run is in QA_TEST_PLAN §7), E26–E28, and the E42 dietary-privacy checklist (§5d). It covers what tests can't: two people live at once, how it feels, and the wording.
  - Reviews §4.1 for cases we missed. Still open: E3, E4, E6, E17, E19, E25, E27.
- **Team:**
  - The majority Book rule (B-V8). Today's rule stays until decided: at least one vote and the top choice.
  - Whether 1:1 chats ever come back (B-V5; dropped as C10).
  - Privacy and retention before C12 (what friends may see) and C15 (delete account, S19).
- **Done, nothing waiting:**
  - **Alberto:** D2 settled (`make demo` re-registers the venues with brunch and lunch) and D3 fixed.
  - **Anu:** D1 built (`make seed-events`).
  - **Team:** the §1 verdicts, D4 and A4 decided (2026-11-02).
