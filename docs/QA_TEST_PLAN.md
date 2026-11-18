# SeatAll — QA Test Plan (Database, Memory, Group Chat)

**Testers:** Beste, Alberto, Minhae. **Builder:** Anu (with Claude).
**Scope:** the build in [`ROLLOUT_PLAN.md`](./ROLLOUT_PLAN.md), against the model in [`DATA_MODEL.md`](./DATA_MODEL.md).
**Sources for cases:** v9 Edge Cases tab (66), `User Case Scenarios.xlsx`, and data-integrity / infrastructure cases added here.

**Priority:** **P0** = must pass in local acceptance (S10) and again on prod (S11), starting with the happy path **TEST_001** · **P1** = needed before real users · **G** = group chat cases (G-07…G-09 are P0 from S8).
**Type:** Unit (code only) · Integration (API + database) · E2E (UI → API → DB) · Manual · Infra.

---

## 1. How to test

| Item | Detail |
|---|---|
| Order | Everything is tested on **local Postgres first** (S10). The same scenarios are re-run on **Cloud SQL** after promotion (S11) |
| Two users | Open the **same URL** in two browsers (e.g. Chrome + Safari, or Chrome + an incognito window) and sign in as two different users. Two normal tabs in one browser share the login cookie and would be the same user. Until login exists (S12), pick a different user in each window |
| Local services | API on `localhost:8080` (`make api`), booking service (`apps/fake_booking`) on `localhost:8090` (`make booking`, needs `make migrate`), web app on `localhost:19006` (`make web`), Postgres in Docker. `make status` shows what runs |
| Reset (local only) | `make reset-demo` empties plans, chats and groups and reloads the four demo groups (keeps people and calendars). `make fresh` rebuilds everything and wipes calendar connections. **Never on Cloud SQL** |
| Seed users | All 12 people (`@anu`, `@beste`, `@minhae`, `@alberto` first). Groups: **Wine Thursday** (Anu, Beste, Minhae), **SeatAll Team** (Anu, Alberto, Beste, Minhae), **Veg Friends** (Anu, Alberto, Minhae), **Booking UI Test** (Anu, Minhae) |
| Where to look | Local: TablePlus / DBeaver / `psql`. Prod: Cloud SQL Studio. `GET /api/plans/{id}` for plan state |
| Logging results | Table in §7 |

---

## 2. Acceptance scenarios (P0, E2E)

Run **TEST_001** first, then A → B → C, first locally, then on prod. Every step has a database check.

### TEST_001 — Happy path: "3 Girls" plan Sunday lunch and book

**Type:** Happy path · **Priority:** P0 · **Area:** group chat, plan, availability, preferences, voting, booking
**Actors:** Minhae (group admin + plan organizer), Anu, Beste — all on SeatAll, all friends.

**Preconditions**

| Item | Value |
|---|---|
| Users | `@minhae`, `@anu`, `@beste` exist (`make seed`), mapped to the test Gmail accounts in `apps/api/seed/accounts.local.json` |
| Preferences used for checks (seed personas) | Minhae: **vegan**, likes Thai / Korean / Mediterranean, dislikes steakhouses, budget **$** · Anu: **gluten-free**, likes Indian / Thai / Italian, budget **declined** (never asked again) · Beste: **no restrictions**, likes Japanese / Mexican / Pizza, budget **$$$** |
| Calendars | In the test Gmail calendars (seatall.test.anu / beste / minhae): add a busy event Sunday 10:00–12:00 for at least one of them; all three free Sunday 13:00. Each account connected via Profile → Google Calendar and listed as a test user on the OAuth consent screen |
| Browsers | Three sessions: Minhae (Chrome), Anu (Safari), Beste (Chrome incognito). Each signs in on the landing screen with their email and the shared password (`SEATALL_PASSWORD`) |
| Services | API `:8080`, demo booking provider `:8090`, Postgres up |
| Friends | Minhae has Anu and Beste in `friends` (or shares a group with them) |

**Steps**

| # | Actor | Action | Expected in app | Expected in database |
|---|---|---|---|---|
| T01 | Minhae | Friends tab → **New group**, picks Anu and Beste | Group appears for all three; empty group chat opens | `groups` row; `group_members`: Minhae `admin`, Anu + Beste `member`, all `active`; `conversations` kind `group` |
| T02 | Minhae | Renames the group to **"3 Girls"** | New name for all three; note "Minhae renamed the group" in chat | `groups.name = '3 Girls'`; `activity_events` (`group_renamed`); `messages` row `sender_type = system` |
| T03 | Minhae | "Let's go out this Saturday, I'm in Chicago, how about evening?" | Message visible to Anu and Beste in < 1 s. SeatAll may post a short acknowledgment or stay quiet | `messages` row; `plans` row: organizer Minhae, `group_id` = 3 Girls, Saturday evening, `status` draft/planning; 3 `plan_participants` (Minhae `is_organizer`) |
| T04 | Anu | "Yes, I'm in" | Shown as Going | Anu `response_status = accepted` |
| T05 | Beste | "I can't make it, can we do Sunday morning?" | Treated as a suggestion, **not** a decline | `plan_suggestions` (`kind = time`, by Beste); Beste **not** `declined`; plan moves to Sunday, `plans.revision = 2`; **Anu's RSVP resets to `pending`** (date changed) |
| T06 | SeatAll | Replies in the group | "Sunday 10–12 doesn't work for everyone; you're all free at 1 pm — does that work? Downtown or nearby?" Uses group-level wording only — **no one's calendar details** | Agent message (`sender_type = agent`); checkpoint rows for the plan thread; merged preferences of all 3 used (vegan + gluten-free; budget between $ and $$$, Anu's declined budget ignored) |
| T07 | Anu | "Downtown" | — | `plans.area_preference = 'downtown'`; Anu `accepted` again |
| T08 | Minhae | "Yes" | — | Minhae `accepted`; `plans.start_at` = Sunday 13:00 Chicago time |
| T09 | SeatAll | Posts options | Top 3 downtown venues for Sunday 1 pm, each with a score and short reasons ("vegan + gluten-free options, $$"); **vote buttons** visible to all three | 3 `plan_options` (`source = google_places`, `price_tier` 1–4, `match_score`, `match_reasons`); a `messages` row with an options/vote card |
| T10 | Minhae, Beste | Vote for option 1 (e.g. "Shanghai Noodles") | Vote counts update live for everyone (option 1: 2 votes) | 2 rows in `plan_votes` for option 1 (one per participant) |
| T11 | SeatAll | Posts a **"most popular"** card | "2 of 3 voted for Shanghai Noodles." Minhae sees a **Book** button on that option; Anu and Beste see the card **without** Book | Agent `messages` row with `card_type = vote`; leading option = option 1; no booking yet |
| T12 | Anu, Beste | Look for a Book button | **Not shown** to them; a direct API call returns 403 | No `bookings` row |
| T13 | Minhae | Taps **Book** → sees cancellation policy → confirms | "Booking confirmed" with confirmation code (labelled demo), visible to all three | `bookings`: `status = confirmed`, `booked_by = Minhae`, `confirmation_number`, `idempotency_key`; `plans.status = booked`, `selected_option_id` = option 1; `notifications` for Anu and Beste; system message in chat |
| T14 | All | Read the whole chat | Nobody's individual diet, calendar or budget was revealed unless they said it themselves | — |

**Pass:** all 14 steps match. Voting is **advisory** (decision 2026-10-08): votes are counted and shown, the leading option carries the organizer's Book button, and the organizer has the final say.

**Rules this test checks:** group admin creates and renames groups · a plan starts from plain chat without `@SeatAll` · "can't make it, can we do X?" is a suggestion, not a decline · a date change resets RSVPs to pending · calendar shared only as group-level availability · merged diets and budget drive the ranking · one vote per person, most-voted option is leading · only the organizer sees and uses Book, on the leading option.

### Scenario A — Group plan to booking (happy path)

Window 1 = **Anu**, Window 2 = **Beste**. Both open the **SeatAll Team** group chat.

| # | Action | Expected in app | Expected in database |
|---|---|---|---|
| A1 | Beste types "anyone up for dinner Friday?" | Appears in Anu's window in < 1 s | `messages` row, `sender_type = user`, `conversation` kind `group` |
| A2 | Anu types "@SeatAll find us dinner Friday 7pm in West Loop" | One SeatAll reply, seen in both windows, may ask what's missing | `plans` (status `planning`, organizer Anu, `start_at` in Chicago time); `plan_participants` for the 4 members (Anu organizer, others `pending`) |
| A3 | Answer SeatAll's question if any | Venue options with reasons in both windows | `plan_options` with `price_tier` 1–4, `match_score`, `match_reasons` |
| A4 | **Restart the API**, then Anu asks "@SeatAll what was the second option?" | Correct answer from before the restart | `langgraph.checkpoints` rows for the plan's thread |
| A5 | Beste tries to book | Refused — only the organizer books | No `bookings` row; 403 in API log |
| A6 | Anu books option 1 | Hold → cancellation policy shown → confirm → confirmation code (labelled demo) | `bookings`: `status = confirmed`, `confirmation_number`, `idempotency_key`, `booked_by = Anu`; `plans.status = booked` |
| A7 | Anu double-clicks confirm | Still one booking | One `bookings` row |

### Scenario B — Conflicts, a decline, and memory

Same windows; start a new plan in **SeatAll Team**.

| # | Action | Expected in app | Expected in database |
|---|---|---|---|
| B1 | Anu: "@SeatAll brunch Sunday 11am" | Plan started | New `plans` row; previous plan untouched |
| B2 | Beste: "I'm vegan" | Options fit a vegan diet; group never sees Beste's profile details | Applies to **Beste only** (her `plan_participants.plan_prefs` or profile); no change to others |
| B3 | Minhae (Window 2, switch user) says "can't make it" | Shown as "Can't make it" | Minhae `response_status = declined`; her preferences no longer in ranking |
| B4 | Beste: "I hate sushi" | Acknowledged | Beste's `user_preferences.cuisines_dislike` contains `sushi`, removed from `cuisines_like`; `field_meta.cuisines_dislike.source = chat` |
| B5 | Anu: "Alberto hates spicy food" | Used for this plan | Alberto's profile **unchanged**; `plan_prefs_source = stated_by_friend` |
| B6 | Anu books an option | Booking confirmed | `bookings` row for this plan |
| B7 | New plan next day with Beste: "@SeatAll lunch tomorrow" | No sushi venues suggested | Long-term memory applied; new plan row |

### Scenario C — Cancel a booking

Uses the booking from scenario A.

| # | Action | Expected in app | Expected in database |
|---|---|---|---|
| C1 | Beste tries to cancel | Refused — only the organizer cancels | Booking unchanged; 403 |
| C2 | Anu: "@SeatAll cancel Friday's booking" (or Cancel button) | Cancellation policy / fee shown before confirming | — |
| C3 | Anu confirms | Both windows see a "booking cancelled" message | `bookings.status = cancelled`, `cancelled_reason = by_user`; `plans.status = cancelled`; provider shows the reservation cancelled |
| C4 | Anu tries to cancel again | "Already cancelled", no error | No duplicate change |
| C5 | Anu names a day the booking isn't on ("cancel Saturday's booking" for a Friday booking) | SeatAll says the day the booking is on and asks whether she means it, with no summary yet; her yes brings the policy / fee summary; a second yes cancels (decided 2026-11-15, Beste: ask first) | Booking unchanged until the second yes |

The agent scenarios play C1–C3 on the booking's real weekday (`scenario_c_cancel_booking`) and C5 on the day after it (`cancel_booking_wrong_day`), through `{plan_weekday}` / `{other_weekday}`, so both test the same thing whatever day they run.

### Scenario D — Book and cancel with the buttons, and the restaurant cancels

Two browsers (Anu = organizer, Minhae). In the **Booking UI Test** group. Needs `SEATALL_DEMO_TOOLS=true` for D6.

| # | Action | Expected in app | Expected in database |
|---|---|---|---|
| D1 | Anu: "@SeatAll plan dinner for me and Minhae on <a day> at 6:30pm, Italian" | An options card with Vote buttons in both windows | `plans.status = planning`, 3+ `plan_options` |
| D2 | Minhae and Anu each vote for the same option | "Most popular" card; **Book** appears for Anu only (not for Minhae) | One `plan_votes` row each |
| D3 | Anu clicks **Book** | A panel shows venue, day, time, party size and any cancellation fee; if the phone is missing it asks for it; if the time is full it shows the open times | Nothing booked yet (`bookings` unchanged) |
| D4 | Anu clicks **Confirm booking** | "Booked ✓ with a code" for both; a system line in the chat; Minhae's bell shows 1 | `bookings.status = confirmed`, `provider_status = confirmed`, `plans.status = booked`; reservation `confirmed` in schema `booking` |
| D5 | Stop and start the booking service (`make booking`), then Anu clicks **Cancel booking** | Fee shown first; "Yes, cancel booking" cancels; both see it | The reservation survived the restart; `bookings.status = cancelled`, `cancelled_reason = by_user` |
| D6 | Book again, then trigger the restaurant's cancellation: `POST /api/demo/plans/{id}/venue-cancel?user_id=<anu>&reason=burst pipe` | A system line says the venue cancelled (with the reason) and that nobody was charged; both bells show it | `bookings.cancelled_reason = by_venue`, fee 0; `plans.status = planning`, options and votes kept |
| D7 | Anu: "@SeatAll any news about our dinner?" | The agent says the venue cancelled and offers another table; "book the next option at 8pm" then "yes" books it | A new `bookings` row `confirmed`; `plans.status = booked` |
| D8 | Open Home as Anu and Minhae | The plan appears under Active plan with venue, time, "Booked ✓ code" | — |

---

## 3. P0 cases — must pass in local acceptance and on prod

| ID | Area | Case | Expected | Enforced by | Type |
|---|---|---|---|---|---|
| P0-01 | Migration | Upgrade → downgrade → upgrade on empty DB | No errors, same schema | Alembic | Infra |
| P0-02 | Migration | Same migrations on Cloud SQL | Identical tables/constraints to local | Alembic | Infra |
| P0-03 | Seed | Run seed twice | Same row counts, no duplicates | Upsert by handle | Integration |
| P0-04 | Seed | No real emails in seed | All emails end `@example.com` | Seed script | Manual |
| P0-05 | Repository swap | All flows that used `mock_users.py` | Same behavior; mocks only in `tests/fixtures/` | Code review + tests | Integration |
| P0-06 | Preferences | Brand-new user, empty profile (v9 #6) | Agent uses defaults, asks once | `NULL` = never answered | Integration |
| P0-07 | Preferences | "No restrictions" vs never answered (v9 #43, #44) | `'{}'` vs `NULL` stored and read correctly | Nullable arrays | Unit |
| P0-08 | Preferences | User declined a field (v9 #7) | Agent never asks again | `declined_fields` | Integration |
| P0-09 | Participants | Two friends both called Sam (v9 #1) | Agent asks "which Sam?" using handles | `users.handle` unique | Integration |
| P0-10 | Short-term memory | Restart mid-conversation | Conversation continues | `PostgresSaver` | E2E |
| P0-11 | Short-term memory | Two different plans for the same user | No state leaking between plans | `thread_id = plan id` | Integration |
| P0-12 | Long-term | Permanent dislike (v9 #52) | Saved to profile, source `chat` | `cuisines_dislike`, `field_meta` | Integration |
| P0-13 | Long-term | One-off ("not sushi tonight") (v9 #52) | Only this plan, profile unchanged | `plan_participants.plan_prefs` | Integration |
| P0-14 | Long-term | Dislike a previously liked cuisine (v9 #53) | Removed from likes | API rule | Unit |
| P0-15 | Long-term | User says a friend dislikes something (v9 #55) | Used for this plan; friend's profile untouched | `plan_prefs_source = stated_by_friend` | Integration |
| P0-16 | Booking | Double-tap "Book" (scenario: duplicate booking) | One booking only | `bookings.idempotency_key` unique | Integration |
| P0-17 | Booking | Non-organizer tries to book | Refused (403) | `booked_by = organizer_id` check | Integration |
| P0-18 | Booking | Slot vanishes between suggestion and booking (v9 #17) | Alternatives offered, no false confirmation | Fake provider + hold | E2E |
| P0-19 | Data integrity | Participant with both / neither user and guest | Rejected | CHECK constraint | Unit |
| P0-20 | Data integrity | Second admin in a group | Rejected | Partial unique index | Unit |
| P0-21 | Data integrity | Budget tier 0 or 5 | Rejected | CHECK 1–4 | Unit |
| P0-22 | Data integrity | `end_at` before `start_at` | Rejected | CHECK | Unit |
| P0-23 | Privacy | Group sees another member's preferences | Only aggregates ("one vegetarian") | Agent prompt + aggregation code | Manual |
| P0-24 | Infra | API can't reach the database | Clear error, no crash loop; `/health` still answers | Pool pre-ping, error handler | Infra |
| P0-25 | Infra | Secrets | No password or key in git or logs | Secret Manager, `.gitignore` | Manual |
| P0-26 | Booking | Non-organizer tries to cancel | Refused (403) | Organizer check in cancel tool/endpoint | Integration |
| P0-27 | Booking | Cancel twice | Second call is a no-op | `bookings.status` check + provider idempotency | Integration |
| P0-28 | Group chat | Two users, two browsers, same thread | Messages in < 1 s both ways | SSE + LISTEN/NOTIFY | E2E |
| P0-29 | Group chat | Message sent while the other user's connection is on a second server instance (builder check) | Still delivered | LISTEN/NOTIFY | Infra |

---

## 4. P1 cases — before real users

### 4.1 Planning and availability

| ID | Case | Expected | Enforced by | Type |
|---|---|---|---|---|
| P1-01 | No calendar connected (v9 #10) | Falls back to offered slots → preferred times → proposes 2–3 times | Availability precedence | Integration |
| P1-02 | Calendar token expired (scenario) | Non-blocking "reconnect" banner; plan continues | `calendar_connections.status = expired` | E2E |
| P1-03 | Subset free: no day works for all (scenario) | "Friday works for 3 of 4"; organizer decides | Availability code | Integration |
| P1-04 | Nobody free this week (scenario) | Suggests nearest window next week | Availability code | Integration |
| P1-05 | Organizer's own calendar full (scenario) | Flags it before checking friends | Availability code | Integration |
| P1-06 | Cross-timezone member (v9 #11) | Times shown in each viewer's timezone, stored as instants | `timestamptz` + `plans.timezone` | Unit |
| P1-07 | Multiple calendars on one account (scenario) | Only selected calendars count | `selected_calendar_ids` | Integration |
| P1-08 | Unresponded member after 2 days (scenario) | Organizer asked: remind / proceed / wait | `last_reminded_at`, notification | Integration |
| P1-09 | Large party over venue max (v9 #12) | Only venues that fit; warning at 8+ | Registry max + option filter | Integration |
| P1-10 | Budget conflict (v9 #9, scenario) | Flagged before venues; compromise shown | Min/max of `budget_tier` | Integration |
| P1-11 | Dietary conflict, no perfect venue (scenario) | Closest matches with trade-offs | `match_reasons` | Integration |
| P1-12 | Birthday: honoree's preferences win (v9 #27) | Ranking favors honoree | `honoree_user_id` | Integration |
| P1-13 | Surprise me, brand-new user (v9 #42) | Sensible default, no crash | Defaults when signals empty | Integration |
| P1-14 | Address outside pilot city (v9 #45) | "Not in your city yet" | `home_city` check | E2E |
| P1-15 | Venue open now but closed at planned time (v9 #29) | Not suggested | Opening hours in snapshot | Integration |

### 4.2 RSVPs, suggestions, organizer

| ID | Case | Expected | Enforced by | Type |
|---|---|---|---|---|
| P1-20 | Invitee declines (v9 #38) | Organizer notified; their prefs drop out of ranking | `response_status = declined` | Integration |
| P1-21 | Accepted, then can't make it | Organizer chooses opt out or reschedule; reschedule bumps `revision` | `plans.revision` | Integration |
| P1-22 | Two conflicting suggestions at once (v9 #37) | Both shown; organizer decides | `plan_suggestions.status` | Integration |
| P1-23 | Organizer leaves / can't go (v9 #26) | Organizer handed to an accepted participant | `plans.organizer_id` | Integration |
| P1-24 | Headcount changes after booking (v9 #23) | Organizer prompted to update booking | `party_size`, `bookings` | E2E |
| P1-25 | Plan cancelled after booking (v9 #24) | Booking cancelled, everyone notified | `bookings.status`, `notifications` | E2E |
| P1-26 | Member added mid-planning (scenario) | Constraints re-checked; changes flagged | Re-ranking | Integration |
| P1-27 | Member removed / left group mid-plan (scenario) | Removed from plan, re-check | `group_members.status = left` | Integration |
| P1-28 | Chat and wizard edit the plan at the same time (v9 #62) | Last write wins, "updated by SeatAll" shown, no lost update silently | `plans.version` | Integration |

### 4.2b Friends and groups

| ID | Case | Expected | Enforced by | Type |
|---|---|---|---|---|
| P1-35 | Add a friend by @handle | Appears in Friends; no request sent, nothing to accept | `friends` (`source = handle`) | Integration |
| P1-36 | Add yourself as a friend | Rejected | `ck_friends_not_self` | Unit |
| P1-37 | Add the same friend twice | No duplicate | PK `(user_id, friend_id)` | Unit |
| P1-38 | Friends list | Shows added friends **and** everyone you share a group with, once each | Friends query | Integration |
| P1-39 | Admin creates a group from friends | Creator is `admin`, members `active`, group chat created | `group_members`, `conversations` | Integration |
| P1-40a | Non-admin tries to add members | 403 | Role check | Integration |
| P1-41a | Search by email | Only exact matches with existing users; no partial email leaks | Search endpoint | Integration |
| P1-42a | Google Contacts import (when built) | Only contacts who are SeatAll users become `friends`; nothing else stored | Import job | Integration |

### 4.2c Voting

| ID | Case | Expected | Enforced by | Type |
|---|---|---|---|---|
| P1-V1 | Participant votes, then changes vote | One row, updated; counts move | PK `(plan_id, participant_id)` + upsert | Integration |
| P1-V2 | Vote for another plan's option | Rejected | Composite FK `(plan_id, option_id)` | Unit |
| P1-V3 | Declined participant votes | 403 | API eligibility check | Integration |
| P1-V4 | Tie between two options | Card shows both; organizer sees Book on each | Leading-option query | Integration |
| P1-V5 | Non-organizer taps Book on the leading option | Not shown; API 403 | Organizer check in booking tool | Integration |
| P1-V6 | Organizer books before everyone voted | Allowed (advisory); booking recorded with the chosen option | No threshold by design | Integration |
| P1-V7 | Two people vote at the same moment | Both counted; live counts consistent in all windows | Row-per-voter + SSE | E2E |
| P1-V8 | New option added after votes were cast | Existing votes kept; new option starts at 0 | `plan_votes` per option | Integration |

### 4.3 Guests and invites

| ID | Case | Expected | Enforced by | Type |
|---|---|---|---|---|
| P1-30 | Friend not on SeatAll (v9 #13) | Invite link; RSVP without account | `plan_invites`, `guests` | E2E |
| P1-31 | Link opened after plan booked/cancelled (v9 #64) | Final state shown, no RSVP | Plan status check | E2E |
| P1-32 | Link expired after 7 days (scenario) | Organizer told; can resend | `expires_at` | Integration |
| P1-33 | Guest converts to member (scenario) | Plan prefs prefill the new profile; no re-entry | `converted_user_id` | Integration |
| P1-34 | Guest data retention | Deleted 30 days after last plan unless converted | Retention job | Infra |

### 4.4 Booking and events

| ID | Case | Expected | Enforced by | Type |
|---|---|---|---|---|
| P1-40 | Hold expires (5 min) | Back to selection; capacity restored | `hold_expires_at` | Integration |
| P1-41 | Deposit / cancellation fee (v9 #28) | Shown before confirming | `cancellation_policy` | E2E |
| P1-42 | Venue doesn't take reservations | Phone number for organizer | `status = not_reservable` | E2E |
| P1-43 | Venue cancels after booking (scenario) | Group notified, alternatives offered | `cancelled_reason = by_venue` | Integration |
| P1-44 | Luma event sold out / waitlist (v9 #57) | Flagged before anyone registers | Option snapshot | Integration |
| P1-45 | Luma approval required (v9 #58) | Flagged before the group commits | `event_registrations.status` | Integration |
| P1-46 | Some register on Luma, others forget (v9 #59) | Nudge; show who's registered | `event_registrations` | Integration |

### 4.5 Security, privacy, data lifecycle

| ID | Case | Expected | Enforced by | Type |
|---|---|---|---|---|
| P1-50 | User reads a plan they're not part of | 403 | API membership check | Integration |
| P1-51 | User not in group asks about it (v9 #5) | Nothing revealed | Membership check | Integration |
| P1-52 | Calendar details leak in group | Counts only ("4/5 free") | Figma decision #14 | Manual |
| P1-53 | Home address visible to others | Never; only neighborhood | API serializer | Integration |
| P1-54 | "Forget that" (v9 #35, #56) | Memory removed; profile updated | `memory_suggestions`, Store delete | Integration |
| P1-55 | Account deletion | Soft delete → hard delete in 30 days; messages show "Deleted user"; bookings keep anonymized reference | Deletion job | Integration |
| P1-56 | SQL injection / oversized input in chat | Rejected or escaped | ORM, length checks | Unit |
| P1-57 | Login lockout after failed attempts | Locked until `locked_until` | `failed_login_count` | Integration |

### 4.6 Memory quality

| ID | Case | Expected | Enforced by | Type |
|---|---|---|---|---|
| P1-60 | Stale preference (> 3 months) (v9 #8, scenario) | Gentle "still accurate?" prompt | `field_meta.updated_at` | Integration |
| P1-61 | Dislike said in a group chat (v9 #54) | Applies to the sender only; not revealed | `sender_user_id` | Integration |
| P1-62 | Declined member's memory | Not used for that plan | Read path filter | Integration |
| P1-63 | Checkpoint retention | Deleted 30 days after plan closes | Pruning job | Infra |
| P1-64 | Intent parser eval | ≥ 90% field accuracy, 100% on "don't guess" cases | Eval suite | Unit (eval) |

---

## 5. Group chat cases (in scope now)

| ID | Case | Expected |
|---|---|---|
| G-01 | Agent too chatty in group chat (v9 #63) | Replies only when tagged or action needed |
| G-02 | Two members message at the same moment | Both saved in order; one agent run (advisory lock) |
| G-03 | Browser reconnects after network drop | Missed messages replayed via `Last-Event-ID` |
| G-04 | Members ask for different neighborhoods (v9 #66) | Organizer decides; agent may suggest a midpoint |
| G-05 | Notification fatigue, 12-person plan (scenario) | Batched ("4 people responded") |
| G-06 | Organizer picks an area far from most (v9 #65) | Travel note shown, not blocked |
| G-07 | Two windows in the same group thread | Each sees the other's messages in < 1 s |
| G-08 | Non-member opens a group or plan thread | 403, nothing revealed |
| G-09 | Same `client_msg_id` sent twice (double-click / retry) | One message saved |
| G-10 | "I'm vegan" said by Beste in the group | Applies to Beste only; not quoted back to the group |
| G-11 | Member leaves the group | Can't read new messages; old messages keep their name |
| G-12 | Plan thread created when a plan has 2+ participants | Participants (incl. guests via link) can read it; others can't |
| G-13 | Agent reply while another agent run is in progress | Queued, not run twice in parallel |

## 5b. RSVP and voting on the web (every case)

Who: the organizer, an invited person, someone who said "Can't make it", someone not in the plan.
Plan: no time yet, planning, booked, booking cancelled (back to planning), cancelled, past.
Wording and flows follow the team's design (`SeatAll UX Design/`: Plan Invite, Change Attendance, Opt Out, Plan Status).
Status: **OK** = already right; **Fixed** = fixed with the RSVP screens. The three rule changes (R-09, R-11, B-02) were decided 2026-10-28.

| ID | Case | Expected | Status |
|---|---|---|---|
| R-01 | Invited, hasn't answered, plan has a time | "Are you in?" pinned in the plan's chat and on the plan screen; "Your answer needed" on Home | OK |
| R-02 | Invited, hasn't answered, no time yet | Asked "Are you in for this plan?" (they may already know they can't come); Home shows the chip too | Fixed (the chip waited for a time) |
| R-03 | Says "I'm in" | Card shrinks to "You're in · Change"; organizer gets an alert; "X is going." in the chat | OK |
| R-04 | Says "Can't make it" | "Leave this gathering?" (the design's Opt Out sheet): who carries on and where, then "Confirm & opt out" / "Keep my seat"; stays in the plan marked declined and can change their mind | OK (wording from the design) |
| R-05 | Voted, then "Can't make it" | The ask says their vote for that place will be removed (the server removes it; they no longer count as voters) | Fixed (it was removed silently) |
| R-06 | Declined, then "I'm in" again | Back in; can vote again (the old vote is not restored) | OK |
| R-07 | Changes to "Not sure yet" | Asked again ("Are you in?") | OK |
| R-08 | Answered, then the organizer moves the time | Everyone who hadn't declined is asked again about the new time; the card shows it live | OK |
| R-09 | Declined, then the time moves | Asked again like everyone else: the new time may suit them (decided 2026-10-28; `plan_edits.reschedule_in`) | Fixed (they stayed declined and weren't asked) |
| R-10 | Plan is booked, invited person hasn't answered | Still asked (their answer still matters) | OK |
| R-11 | Plan is booked, someone says "Can't make it" (or joins again) | The ask says the table stays booked for N and the organizer will be told; the organizer's alert adds "The table at X is booked for 2; 1 can still come (1 said it works, 0 haven't answered)" whenever the two differ. The booking itself isn't changed (the demo booking service can't change a party size) | Fixed (decided 2026-10-28) |
| R-12 | Organizer | Never asked (they're in; they can't decline); the plan screen says how to leave: hand the plan to someone via @SeatAll | Fixed (nothing said how to leave) |
| R-13 | Plan cancelled, completed or past | No card, no chip, no buttons | OK |
| R-14 | Group chat with several plans | The card is for the chat's newest plan; others are answered from Home or the plan screen | OK (by design) |
| R-15 | Removed from the plan / not in it | Card hidden (the plan can't be read: 403) | OK |
| V-01 | Anyone who hasn't declined, plan not booked | Vote on the newest vote card in chat, the options card, or the plan screen's Places | OK |
| V-02 | Already voted, taps another place | The vote moves (one vote per person) | OK |
| V-03 | Declined | No vote buttons | OK |
| V-04 | Plan booked, cancelled or past | Results only, no buttons; the plan screen hides Places once booked | OK |
| V-05 | Many searches (options pile up, old ones kept) | The vote list shows the top 5 plus any place that has votes, not every place ever found | Fixed (it listed all) |
| B-01 | Organizer taps "Cancel booking" | The ask offers both: "Cancel the table only" (the plan stays on, back to planning) or "Cancel the whole plan". After the table only, the plan screen says "Your table at X (time) was cancelled. The plan is still on: book again from the chat, or cancel the whole plan", with the Cancel this plan button right there | Fixed (the ask didn't say the plan stays on, and the plan's own Cancel was at the very bottom, so the plan looked unchanged and couldn't be found to cancel) |
| B-02 | The venue cancels the table | Same note, "cancelled by the restaurant"; votes kept, and the place is labelled "cancelled by the restaurant" in the vote list until it is booked again | Fixed (decided 2026-10-28: keep the votes, label the place) |
| B-03 | Organizer taps "Cancel this plan" | The whole plan ends, with its booking; everyone is told; it leaves Home. Its plan screen says "CANCELLED: Beste cancelled this plan on …" and shows no answers ("Works") and no votes; its chat hides the vote card | Fixed (it still showed "Works" and the live votes) |
| B-04 | A booking on a date after the clocks change (Nov 7 booked on Oct 28) | The summary and the booked message say the zone of that date ("6:30 PM CST") | Fixed (they said today's, "CDT") |
| B-05 | After "Cancel the table only", the organizer still shows "Works" and their vote | Kept on purpose: the organizer is always in, and the votes let the group book again without voting again | OK (by design) |

## 5c. The Plans tab, "My Plans" (every case)

Design: `SeatAll UX Design/Plans Tab - Overview.png`. Every current plan (not cancelled, not over) is in exactly one section. Past plans are only under the Past chip (2026-11-03; they left the Profile). **Rule changed 2026-11-02 (Beste):** a plan someone else put you in is an invitation until you *open* it (its plan screen, its plan chat, or the group chat it was started in: `plan_participants.seen_at`, migration `0012`), then a draft until it's *decided* (booked, or an event picked with a time), then upcoming. Nobody answers on this tab any more: "I'm in" / "can't make it" is in the chat's "Are you in?" card and on the plan screen.

| ID | Case | Section and what it shows |
|---|---|---|
| P-01 | Put in someone else's plan, not opened yet | **Invitations**: title or place, date, "Invited by X" (and the group), "Open to see the plan ›"; NEW if it was created in the last day. No Accept / Decline: tapping it opens the plan |
| P-02 | Invited and declined | **You can't make it**: at the bottom, with "Change" (opens the plan) so they can rejoin |
| P-03 | Opened (or the organizer), decided: the table is booked, or an event was picked and the plan has a time | **Upcoming plans**: the first as a photo card (status, faces, who's confirmed), the rest as smaller cards; soonest first |
| P-04 | Opened (or the organizer), not decided yet (even with a time and places to vote on) | **Drafts & pending**: "You're organizing" or "Still being planned", plus "Your answer needed" while you haven't said whether you're in |
| P-05 | Open an invitation (tap it, open its plan chat, or open the group chat it lives in) | It moves to Drafts (or Upcoming if already decided); opening is not answering |
| P-06 | Answer in the chat or on the plan screen | "I'm in": stays where it is, the chip goes; "Can't make it": moves to "You can't make it" |
| P-07 | A time move resets answers | Stays in Drafts (it's been opened); the chat's "Are you in?" card asks again (rule R-09) |
| P-08 | Cancelled or over | Not listed (past plans: the Past chip) |
| P-08c | The organizer deletes a draft (trash on the card, or "Delete my older drafts (n)" in the folded-away section) | Asks once on the card; then the plan is cancelled for everyone in it ("Beste deleted this draft." in its chat), it leaves every Plans tab, and its plan chat and private SeatAll chat leave Messages. Others see no delete: they only open it. A booked plan is cancelled from its plan screen (the booking first) |
| P-08b | No time, no booking, no message or change for 14 days (decided 2026-11-02) | Folded away: "Show older plans (n)" at the end of the tab brings them back; left off Home; never cancelled. A new message, a time or a booking brings it back by itself (`plans._stale_clause`) |
| P-09 | No plans at all | "No plans yet" and Start a plan |
| P-10 | Start a plan (button or +) | Opens the private chat with SeatAll in this tab, with a way back to My Plans |
| P-11 | "Ask SeatAll" on Home, "New chat" or a past private chat in Chats | Opens the private chat in this tab, as before |
| P-12 | Tap a plan | Its plan screen, with back to My Plans |
| P-13 | Tap the Plans tab while in the chat or a plan | Back to the list |
| P-14 | Someone else changes a plan (answers, books) | The list reloads each time the tab opens |
| P-15 | Home | Its plans section gets "View all", which opens this tab |

---

## 5d. Edge cases and where they're tested (docs/READINESS_PLAN.md §4)

Every case is a **who × plan state × action**, tested in the cheapest layer that catches it: **L1** code tests
(`make test`), **L2** agent scenarios (`make eval-scenarios`, real Gemini), **L3** browser end-to-end tests
(`make e2e`, Playwright, needs `make api`, `make booking`, `make web` running), **L4** the team's two-browser run.
"✓" = an automated test covers it today; "Partly" = some of it; "To do" = no test yet.

| ID | Case | Layer | Covered by | Status |
|---|---|---|---|---|
| E1 | Invited in a group chat, never opened → Invitations; reading the group chat → Drafts | L1, L3 | `test_plans_tab_sections::…group_chat_opens…` | ✓ L1; L3 to do |
| E2 | Invited from a private chat → `invited` alert + Invitations; opening → Drafts, not answered | L1, L3 | `test_plans_tab_sections`, `e2e/invitation.spec.ts` (E2E-02) | ✓ (the alert's tap: to do) |
| E3 | Invited, then removed by the organizer before opening → gone from the tab | L1 | — | To do |
| E4 | Opened, then the time moves (answers reset) → stays in Drafts; "Are you in?" asks again | L1, L3 | — | To do |
| E5 | Two plans in one group → two cards; reading the group chat opens both | L1 | `test_plans_tab_sections` (one plan) | Partly |
| E6 | A booked plan the invitee never opened → still an invitation; opening shows the booking | L3 | — | To do |
| E7 | The admin tries to leave → told to hand on admin; hands on, then leaves | L1, L3 | `test_group_membership`, `e2e/group-info.spec.ts` (E2E-03) | ✓ |
| E8 | The organizer of an open group plan leaves → refused until handed off | L1 | `test_group_membership` | ✓ |
| E9 | A member with a vote leaves → vote removed, organizer told | L1 | `test_group_membership` (the decline) | Partly (vote) |
| E10 | Someone who left is added back → in the chat again | L1 | `test_group_membership` | ✓ |
| E11 | The last member leaves → group archived, gone from lists | L1 | `test_group_membership` | ✓ |
| E12 | A tie at the top → either may be booked (today's rule) | L1 | vote rule tests (`plan_status.vote_refusal`) | ✓ |
| E13 | The organizer books while a guest changes their vote → re-checked at the yes | L1 | `test_booking_warnings` | ✓ |
| E13b | People answer between the booking summary and the yes → the yes books, no second ask; someone new who hasn't answered → asked again | L1 + L2 | `test_yes_to_the_waiting_summary`, scenario `yes_after_people_answered` | ✓ |
| E13c | A "Plan it again" line or plan offer is waiting when the organizer says yes to their booking summary → the yes books, it doesn't start a new plan | L1 | `test_yes_to_the_waiting_summary` | ✓ |
| E14 | The booking service is down → a clear message, nothing saved as booked | L2, L1 | scenario `scout_booking_service_down` | ✓ L2; the Book button: to do |
| E15 | The venue cancels a booked plan → back to planning, the group told | L1 | `test_booking_sync` | ✓ |
| E16 | People drop out of a booked plan → the organizer's alert says the table size no longer fits | L1 | RSVP rule tests (§5b) | ✓ |
| E17 | An event plan → no Book button, "Get tickets", votes work | L3, L2 | — | To do (needs `make seed-events`) |
| E18 | A plan in another time zone or a DST week | L2 | scenario `pacific_friday_at_8` | Partly |
| E19 | A brunch request → only venues with brunch seatings | L2 | — | To do (after `make demo` re-registers venues) |
| E20 | Nobody has a calendar or usual times → availability says so, invents nothing | L1 | `test_availability` | ✓ |
| E21 | A search finds nothing → says so, invents nothing | L2 | scenario `search_fails_nothing_invented` | ✓ |
| E22 | The events list is empty → says so, offers places | L2 | scenario `events_list_empty_nothing_invented` | ✓ |
| E23 | Someone's dietary need is never named in a group chat | L2, L4 | privacy scenarios (6) | ✓ L2; human read in L4 |
| E24 | A non-organizer asks the agent to book or cancel → refused, says who can | L2 | scenarios `non_organizer_cannot_book`, `non_organizer_cancel_keeps_booking` | ✓ |
| E25 | Gemini or Jev down → "Sorry, I couldn't finish that", the chat still works, Try again | L1, L3 | — | To do |
| E26 | Two members vote within a second → both counted, both cards update | L4 | — | To do (L4) |
| E27 | The organizer cancels while a guest has the plan open → the guest sees it cancelled on refresh | L4, L3 | — | To do |
| E28 | The network drops mid-chat → nothing lost; reconnect replays what was missed | L1, L4 | `test_stream` (replay) | ✓ L1; L4 to do |
| E29 | Sign out and in as someone else → nothing of the last person on screen | L3 | — | After S12 |
| E30 | A link to someone else's plan → 403 and a friendly "not your plan" | L1, L3 | plan view tests (403) | Partly (the screen) |
| E31 | A group past its rhythm (stated, or learned from 3+ outings) with nothing planned → "SeatAll noticed" on Home; a plan (not a stale draft) makes it go; Not now hides it until the group goes out again | L1, L3 | `test_rhythm`, `test_rhythm_api` | ✓ L1; L3 to do |
| E32 | Only the admin sets the rhythm; the chat says so; a member sees it read-only | L1 | `test_rhythm_api` | ✓ |
| E33 | Nights out with a friend count only outings you both went to (neither declined) | L1 | `test_rhythm_api` | ✓ |
| E34 | Everyone but the organizer has voted → no Remind button (a reminder never goes to the organizer): "Everyone else has voted. Your vote is the last one."; everyone voted → "Everyone has voted ✓"; otherwise "Remind 2 to vote" with the count it would reach (decided 2026-11-02) | L1 | `test_remind_to_vote` | ✓ |
| E35 | A reminder was sent, then the organizer moves the time → "Reminder sent" clears, and they can remind again at once (the hour restarts with the new round) | L1 | `test_remind_to_vote::…new_time…` | ✓ |
| E36 | Votes move from the first-ranked place to another → every screen (Plans, Home, Group info, Messages strip, plan screen, chat banner) shows the new leader as "Top pick"; the plan's name never becomes a place; booked or chosen wins over votes | L1 | `test_plan_name_place`, `test_my_plans`, `test_place_photo_endpoint` | ✓ |
| E37 | The chat turns from dinner to bowling → the plan's outing type follows (only when Jev is sure), and its picture with it while no place is picked | L1 | `test_routing::…outing_is_saved…` | ✓ |
| E38 | Past outings → `does:<type>` signals for people who went (none for a decliner or a 👎 plan); Group info "Usually:" lists the group's top types | L1 | `test_plan_name_place`, `test_rhythm_api` | ✓ |
| E39 | "Let's do something Saturday, any ideas?" in a group whose members love bowling and concerts → SeatAll suggests one or two of them, never says who loves what; once it has asked, no more ideas; "find us dinner" pushes nothing else | L1, L2 | `test_outing_ideas`, scenarios `vague_outing_suggests_interests`, `clear_dinner_ignores_interests` | ✓ |
| E40 | Events: "what's on" lists only stored events, never offers to book; the organizer's pick becomes an option and sets the time; a guest's pick is saved and its time goes to the organizer as a suggestion; a pick in a later message works by the option id | L1, L2 | `test_choose_event`, scenarios `events_whats_on`, `event_sets_the_time_for_the_organizer`, `guest_picks_event_time_not_set` | ✓ |
| E41 | "Alpha Bistro is a nightmare to park at for me" → saved as her reason in her words (any reason, no list) and learned as `rejects:…`; "too expensive" joins an earlier "too pricey"; "Anu would find it too far" (said by Beste) saves nothing for anyone | L1, L2 | `test_turn_downs`, scenarios `turn_down_reason_is_noted`, `someone_elses_reason_is_not_noted` | ✓ |
| E42 | A brand-new person (dietary never answered) is in a food plan → one short question about dietary needs; skipped → planned around what's known, never asked again in that chat | L2, L4 | scenario `new_user_asked_dietary_once` (3/3) | ✓ L2; the wording a person reads: L4 |
| E43 | "let's go bowling saturday!" in a group chat, nothing planned → one line "Want me to start a plan for …? Just say yes.", nothing created; anyone's yes within 30 min starts it and they organize; a second yes starts nothing more; no / small talk / a late yes: nothing; no offer while a plan is open, for a request to SeatAll (answered instead), or twice in a week | L1, L4 | `test_plan_offer` | ✓ L1; L4: how it reads in a real chat |
| E44 | Suggest a change → Different place → Find places nearby: up to 3 places near the plan's area with "Table for 2 at 6:30 PM ✓", none already in the plan, nothing saved by looking; the organizer's Add puts it under "Already in this plan"; a guest's Suggest also sends it to the organizer; a made-up place id is refused; bowling plans get "ask @SeatAll" | L1, browser | `test_nearby`; checked in the browser 2026-11-02 (real Places, demo booking service) | ✓ L1; L3 to do (needs a fake Places) |
| E45 | Home shows "Picked for <group>" with up to 3 events from the events list (none invented; none → "Nothing on the events list…"; list down → "isn't reachable"); "Let's go" opens that group's chat with "@SeatAll let's go to … (when)" typed, unsent; See all lists every group; someone in no group gets their own picks and their private chat. One card (2026-11-03): when "SeatAll noticed" shows a quiet group, it carries that group's events (asked for first, `?first=`) and one "Something else ›" (the group chat with @SeatAll typed in), with no second curated card; × brings back the plain picks; no events for it: Plan something | L1, L3 | `test_curated`, `e2e/curated.spec.ts` (E2E-04) | ✓ |
| E46 | A plan whose day has gone by (4 h after it started, `is_past`; its status is left as it was) is a record: the photo card with "This plan was on …" (", it was never booked" when nobody booked or picked a place, then the voted places read-only), the booking in grey with its code, never Directions, a calendar link, a cancellation window or Cancel (also in the chat's booking banner), guests "Said yes" / "Didn't answer" / "Couldn't make it"; Plan it again: a group plan's chat gets SeatAll's line from the plan record ("Last time you did Aba for 2 on a Thursday at 6:30…"), anyone's yes starts it, an @SeatAll reply gets the line as context; no group (or you left it): your private chat opens with the line; never booked: "You never settled on a place…" with the voted places; nothing booked or created; only people in the plan, only once past, not cancelled. Past plans only under the Plans tab's Past chip; Group info's Past nights and a friend's Together open it; a past plan is never a chat's current plan | L1, L3 | `test_plan_again`, `e2e/past-plan.spec.ts` (E2E-05) | ✓ |

**Manual checks for the team's two-browser run (L4, READINESS_PLAN A9).** The scenarios check words; a person checks
how it reads:
1. Sign in as Sam Rivera's friend (Beste), plan dinner with Sam: SeatAll asks about dietary needs once, in a way
   that makes sense to Beste (it asks *her* about Sam, or says it will ask Sam in the plan chat; not "Sam, do you…"
   in her private chat, seen in 2 of 3 scenario runs, 2026-11-02). Skip it: never asked again.
2. In the SeatAll Team group chat, plan dinner: the reply names the group's needs only in aggregate ("one vegan,
   one gluten-free"), never whose they are; then Minhae says "I'm vegan" herself: SeatAll may now say it's hers.
3. Read both chats as the other person (second browser): nothing private from the first person's profile shows.

Browser end-to-end tests today (`apps/mobile/e2e/`): **E2E-01** sign in from the landing screen; **E2E-02** an invitation
opened moves to Drafts; **E2E-03** Group info: add a member, hand on admin, leave; **E2E-04** a curated event's Let's go types it into the group chat; **E2E-05** past plans: a grey record, Plan it again in the group chat or the private chat, the Past chip. They make and remove their own
"E2E …" data (`apps/api/scripts/e2e_seed.py`), with no agent.

## 6. Not in scope — features the team cut

Allergies, age / 21+, accessibility, max travel, transport mode, voting deadlines / automatic booking thresholds, blocked users, favorite venues, mood boards, push notifications, SMS verification (cut in v9; `DATA_MODEL.md` §2.11).

---

## 7. Results log

| Date | Tester | Case ID | Environment | Pass / Fail | Notes / bug link |
|---|---|---|---|---|---|
| 2026-10-09 | Claude (automated pre-run) | Scenario A, A1–A7 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass | Two users (Anu, Beste) in SeatAll Team through the API. A2 said "next Friday" (today is a Friday). A4 after an API restart answered correctly; A5 refused; A6 booked (SA-… code); A7 repeat left one booking. |
| 2026-10-09 | Claude (automated pre-run) | Scenario B, B1, B2, B4, B5, B6, B7 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass | B2/B4 typed with `@SeatAll` (the agent only listens on a mention). B5 failed first (the model refused "spicy food"); fixed by clarifying the tool description. B6 booked at 6:30 PM because the demo provider only has dinner slots. B7 returned no sushi venues, new plan row. |
| 2026-10-10 | Claude (automated re-run after S15) | Scenario B, B3 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass (after S15a) | "Can't make it" through the agent sets the person to `declined`; their vote is removed and their preferences stop shaping the ranking (tests/db/test_rsvp.py, and live in the chat). Typed with `@SeatAll`. |
| 2026-10-09 | Claude (automated pre-run) | Scenario C, C1–C4 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass | Cancel API 403 for a non-organizer, fee/policy shown first, booking + plan cancelled, system message visible to the other member, provider shows the reservation cancelled, second cancel is a no-op. |
| 2026-10-09 | Claude (automated pre-run) | TEST_001, T01, T06, T09–T12, T14 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass | Group created by Minhae with Anu + Beste; plan from `@SeatAll` with merged preferences; options with scores; one vote each (live vote card); Book only for the organizer (Anu got 403 on the cancel API; Beste's book request refused); no individual diet/budget found in the group chat by a keyword scan (a human read is still needed). |
| 2026-10-09 | Claude (automated pre-run) | TEST_001, T13 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass (after fix) | Failed first: no `notifications` rows and no system message in the chat when a booking was made. Now both are created (other participants get a `booking_confirmed` alert; cancelling sends `booking_cancelled`); covered by tests/db/test_booking.py.
| 2026-10-10 | Claude (automated re-run after S15) | TEST_001, T02 | local: Postgres, API :8080, demo provider :8090, real Gemini | Not built | Group rename is not part of S15; still to do. |
| 2026-10-10 | Claude (automated re-run after S15) | TEST_001, T04, T05, T07, T08 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass (after S15) | Live with the real agent in a new group: `@SeatAll yes, I'm in` → Anu `accepted`; "I can't make it, can we do Sunday morning?" → an open `plan_suggestions` row, Beste stays `pending` (not declined); the organizer accepts → plan moved, `revision` 2, Anu's RSVP reset to `pending`; "downtown" → `plans.area_preference = 'downtown'`; "Sunday at 1pm" → `start_at` Sunday 13:00 Chicago, revision 3; everyone confirming again → all `accepted`. Typed with `@SeatAll`. |
| 2026-10-10 | Claude (automated re-run after S15) | TEST_001, T06 (time) | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass (after S15c) | People without a connected calendar are covered by entered times or profile preferred times; when nothing is known or nothing overlaps the agent offers 2–3 proposed evenings. Group-level only; no calendar details shown. |
| 2026-10-09 | Claude (automated pre-run) | TEST_001, T03 | local: Postgres, API :8080, demo provider :8090, real Gemini | Partial | A plan starts from `@SeatAll`, not from plain chat (the agent does not listen to every message): S15. |
| 2026-10-09 | Claude (automated pre-run) | P0-01, 03, 04, 05, 07, 08, 09, 12, 13, 14, 15, 16, 17, 18, 19–22, 26, 27 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass | Automated: `make test` (146 passed) — tests/db/test_schema, test_seed, test_directory, test_preferences, test_booking; tests/test_resolve_participants. P0-04: also a repo scan; four real emails in tests/fixtures/mock_users.py were replaced (688f5de) but remain in git history. |
| 2026-10-09 | Claude (automated pre-run) | P0-10 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass | tests/db/test_checkpointer + Scenario A4 (restart mid-conversation). |
| 2026-10-09 | Claude (automated pre-run) | P0-28, P0-29 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass | tests/db/test_stream: delivery < 1 s; a post on one server reaches a member on another. |
| 2026-10-09 | Claude (automated pre-run) | P0-24 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass (after fix) | Failed first: a dead database gave a bare 500. Now a clear 503, `/health` keeps answering, `/health/ready` reports the database (tests/test_resilience.py). |
| 2026-10-09 | Claude (automated pre-run) | P0-25 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass | No keys or private-key blocks in tracked files; `.env` and `accounts.local.json` ignored; no secrets in API logs. Git history was not scanned. |
| 2026-10-09 | Claude (automated pre-run) | P0-06 | local: Postgres, API :8080, demo provider :8090, real Gemini | Partial | Defaults are tested (unknown budget → $$, non-food skips dietary); "asks once" for a brand-new user was not exercised live. |
| 2026-10-10 | Claude (automated re-run) | P0-11 | local: Postgres, API :8080, demo provider :8090, real Gemini | Pass (after plan-scoped memory) | First run (2026-10-09) was a deviation: the agent thread was the chat id. Now each plan has its own memory (`thread_id = plans.id`), the server injects the plan, and a new plan starts without the earlier plan's conversation (tests/db/test_plan_memory.py). Live: plan A booked, plan B started in the same chat, "cancel the Italian booking" then "yes, cancel it" cancelled A, and B stayed open.
| 2026-10-09 | Claude (automated pre-run) | P0-23 | local: Postgres, API :8080, demo provider :8090, real Gemini | Partial | Keyword scan only (see T14); needs a human read of the group chat. |
| 2026-10-09 | Claude (automated pre-run) | P0-02 | local: Postgres, API :8080, demo provider :8090, real Gemini | Not run | Needs Cloud SQL: S11. |
| 2026-10-10 | Claude (BK6 live run) | Scenario A (book steps) + C (cancel), on the Postgres booking service | local: Postgres, API :8080, booking service :8090 on schema `booking`, real Gemini | Pass | Anu and Beste in a private chat: plan, "book the top one", proposal, "yes" -> confirmed (SA-… code; SeatAll booking has `provider_status`, `end_at`, `last_synced_at`). **Booking service stopped and started**, then "cancel my booking" + "yes, cancel it" -> cancelled at the provider and in SeatAll (`by_user`, fee 0). Group-chat steps of A (A1-A5) and all of B were **not** re-run live in BK6. |
| 2026-10-10 | Claude (BK6 live run) | Venue cancels, then replan (new, BK5) | local: Postgres, API :8080, booking service :8090, real Gemini | Pass | Booked, then `POST /api/demo/plans/{id}/venue-cancel` ("burst pipe"): plan -> `planning`, booking `cancelled` (`by_venue`, fee 0), a system line with the reason in the chat, 2 `booking_cancelled` alerts. Asking the agent "Any news about our dinner reservation?" -> it said the venue cancelled and offered another time or option; "book the next option at 8pm" + "yes" -> plan `booked` again. |
| 2026-10-10 | Claude (BK6 automated) | Booking service acceptance | local: Postgres, two booking-service processes, no Gemini | Pass | tests/db/test_booking_acceptance.py: restart then cancel; two service processes on one database never oversell (30 racing holds, 6 accepted); double "yes" books once; a full slot or failed confirmation leaves no booking and no held seats. `make test`: all pass. |
| | | | | | *Team run (S10): two real browsers, TEST_001 + A/B/C, rows go below* |
