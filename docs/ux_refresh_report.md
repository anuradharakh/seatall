# UX refresh report: the prototype's look on our real app

Written 2026-10-29. The analysis came first; the decisions in §0 were made by Beste the same day.

What each name refers to:
- **Ours** is `apps/mobile/`: Expo SDK 49, React 18.2, RN 0.72, react-native-web. Navigation is `useState` in `App.tsx`.
- **The prototype** is a generated design build, kept outside git (it holds `.env` files and test logins). Paths below are relative to its folder. It has two parts:
  - `frontend/`: Expo SDK 58, React 19.3, RN 0.88, Expo Router, react-query, Feather. It has 31 routes in `app/` and its shared code in `src/` (`theme.ts`, `components/{ui,cards,sheets,error-boundary}.tsx`, `api.ts`, `auth.tsx`, `plan.ts`, `images.ts`, `prefs.ts`).
  - `backend/`: its own FastAPI + MongoDB backend, with JWT auth, mocked venues and booking, and its own Claude agent.
- **The design comparison:** `docs/DESIGN_GAP_ANALYSIS.md` compares the Figma design with our app. The prototype is a build of that same design.

## 0. Decisions (Beste, 2026-10-29)

| # | Question | Decision |
|---|---|---|
| Q0 | Port the prototype's kit into SDK 49, or upgrade | **Upgrade** `apps/mobile` to SDK 58 / React 19 / RN 0.88 and Expo Router |
| Q1 | Mood boards | **Build** (new backend: `moods` table + endpoints; finding places goes through our agent and Jev). Built in B5, see §7 |
| Q2 | Preferences write endpoint for onboarding and Profile editing | **Build** (keeps tri-state and `field_meta.source`). B4a built: `GET/PUT /api/me/preferences` and the Profile tiles for all seven fields (dietary, cuisines liked / avoided, vibe, budget, home area, usual times), each with None and Prefer not to say; home area is one private neighborhood (decided 2026-10-29). The prototype's "Nut Allergy" isn't one of our dietary values (a DB CHECK), so it's left out until Anu adds it. B4b built: `/onboarding`, four steps (food; budget and vibe; home area and usual times, private; a summary with the calendar). Each step saves only what you touched (`source = onboarding`); Skip leaves fields never answered, "None" is its own chip, and "Prefer not to say" stays on the Profile. Offered by a Home card to someone with all seven fields open (Not now is remembered in that browser) and by "Answer a few questions" on the Profile while any is open. The prototype's phone and contacts rows are left out (no phone check, S16c not built) |
| Q3 | "Suggest a different place" | **Current voting options only** (today's API) |
| Q4 | Venue photos | **Google Places photos**, billed to the existing GCP project key, through a server proxy with caching. Built in B3 **by place id** (decided 2026-10-29): `GET /api/places/photo?place_id=` looks up the place's first photo and redirects to it; nothing new is stored and the agent's search is unchanged. Two billed calls per photo the first time a browser shows it (about $0.024), kept a day by the browser; images load only when on screen |
| Q5 | "4/5 free" in the time picker | **Real counts**: `GET /api/plans/{id}/free-times` over our availability service (built in B2: counts only, people in the plan only, no schema change) |
| Q6 | Unread counts | **Yes**, WhatsApp style (new per-member read marker). Built in B1: table `conversation_reads` (migration `0008`), `unread` on each `/api/me/conversations` item, `POST /api/conversations/{id}/read`; existing chats start read, and SeatAll's late replies count in the private chats (decided 2026-10-29) |
| Q7 | App structure | Answered by Q0: Expo Router replaces the `App.tsx` navigation; design clutter git-ignored |
| Q8 | Tab set | **The prototype's**: Home / Plans / Moods / Friends / Profile. Messages becomes a header icon with an unread badge; our bell stays |
| Q9 | Preferences | **Our model stays** (tri-state, `declined_fields`, `field_meta`), shown as prototype-style tiles on Profile |

Rules: backend logic, the agents, Jev, booking and the existing API contracts don't change. New endpoints are added only for Q1, Q2, Q4, Q5 and Q6. Our screen logic is moved, not rewritten. Wherever the prototype's logic looks better, it's raised for discussion (§6).

## 1. Comparison

### 1.1 Architecture

| Topic | Ours | Prototype | Better |
|---|---|---|---|
| Navigation | `useState` flags in `App.tsx`; no URLs, no back stack, no deep links | Expo Router file routes, modals | Prototype |
| Data fetching | Hand-rolled `fetch` (`src/services/chatApi.ts`), `useState` per screen | react-query (cache, invalidation, pull-to-refresh) | Prototype |
| Live updates | SSE `/api/me/stream` + Postgres LISTEN/NOTIFY (`liveStream.ts`) | Polling: messages every 5 s, chat 6 s, plan 8 s | **Ours** |
| Agent call | Async, the reply arrives over SSE; 1:1 `/chat/stream` shows a live trace | Synchronous `POST /chats/{id}/messages`, about 12 s | **Ours** |
| Styling | `StyleSheet` + `COLORS`/`FONT`, few primitives, much inline styling | `makeStyles` + `useTheme` + spacing/radius tokens + a full UI kit | Prototype |
| Colours / fonts | `constants/colors.ts`, Onest + Instrument Serif | **The same hex values** (including our `paperDeep`, `inkSoft`, avatar tones) under other names | Same |
| Icons | ~16 hand-drawn SVGs (`Icons.tsx`) | Feather | Prototype |
| Images | `PhotoPlaceholder` | `expo-image` + gradients; a stock Unsplash fallback for every venue | Prototype visually; real photos need Q4 |
| Errors | Inline error text | App-level `ErrorBoundary` + toasts, but no error state on Home, Plans or Plan | Mixed |
| Auth | User picker, `user_id` in the query (S12) | JWT in SecureStore against its own backend | The prototype's screens only |

### 1.2 Screen by screen

| Prototype | Ours | Prototype better | Ours better |
|---|---|---|---|
| `app/index`, `login`, `register` | `UserSelectScreen` | Hero, sign-in | Works with no auth |
| `app/onboarding` + `src/prefs.ts` | none | Whole flow | Our preference model is richer (tri-state) |
| `(tabs)/index` Home | `HomeScreen` | CTA card, curated hero, activity, skeletons | "Your answer needed", booked code, error state |
| `(tabs)/plans` + `PlanCard` | `MyPlansScreen` | Photo cards, avatar stack | NEW badge, decline confirmation, "can't make it", errors |
| `messages` | `MessagesScreen` | Concierge row, unread badges | Kind chip |
| `chat/[id]` + `OptionCard` | `GroupChatScreen`, `ChatScreen` | Bubbles, plan banner, photo option cards | SSE, thinking trace, failed-send restore, pinned RSVP, vote card, organizer-only Book, Remind to vote, why/cheaper/closer chips |
| `plan/[id]` | `PlanDetailScreen` + `RsvpPanel` / `VotePanel` / `BookPanel` | Invite vs detail views, suggestion cards, sheets | Every status, venue-cancelled booking, `expected_version`, read-only past plans |
| `plan/change`, `time`, `place` | none (API exists) | The missing screens | Its `slotFree` availability is fake |
| `plan/ready` | Book on the card | Confirmed / pending lists | — |
| `plan/hold` | `BookPanel` | Policy timeline, agree tick | Preview → confirm, missing fields, other times. Its timer and card are fake |
| `plan/slot`, `plan/callin` | Venue-cancel replan, walk-in label | Layout | Ours is real; its "held", phone number and queue are fake |
| `venue/[id]` | none | Layout | Its "harmony" would name one person's diet (privacy rule) |
| `event/*` | none | — | Events are show-and-link; it books a hardcoded `nextSaturday()` |
| `(tabs)/moods`, `mood/*` | none | Layout | Its "generate" is a keyword search → rebuild on our agent (Q1) |
| `(tabs)/friends`, `friends/add`, `group/new` | `FriendsScreen` | Promo cards, 3-step group creation | Add by handle or email; its contacts sync is fake |
| `(tabs)/profile` + `sheets.tsx` | `ProfileScreen` | Preference tiles, editing sheets | Suggestions, the four calendar states. Its logout loops |

### 1.3 Prototype calls vs our endpoints

| Prototype | Ours | Note |
|---|---|---|
| `GET /home` | `GET /api/me/plans` | Activity feed: none yet |
| `GET /plans` (grouped) | `GET /api/me/plans?all=true` (flat) | Group on the client |
| `GET /plans/{id}` | `GET /api/plans/{id}` | Different shapes (statuses, RSVP values, votes) |
| `POST /plans/{id}/vote` | `POST /api/plans/{id}/votes` | |
| `/rsvp {yes\|no\|maybe}` | `/rsvp {accepted\|declined\|pending}` | Map the values |
| `/suggest {type, value}` | `/suggestions {kind, proposed_start_at, proposed_option_id, note}` | Place = an existing option (Q3) |
| `/suggestions/{sid} {accept}` | `/suggestions/{sid}/accept\|dismiss` + `expected_version` | |
| `/book {}` | `/book {option_id, confirm, …}` | Preview → confirm |
| `/cancel` = cancel the **plan** | `/cancel` = cancel the **booking**; `/cancel-plan` = cancel the plan | ⚠ Same path, different meaning |
| `/remind` | `/remind-votes` | Once an hour |
| `/chats*` | `/api/me/conversations`, `/api/conversations/{id}/messages`, `/chat/stream` | Unread counts: Q6 |
| `/friends`, `/groups`, `/users/search` | `/api/me/friends`, `/api/me/groups`, `/api/groups`, `/api/users/search` | |
| `/calendar/*` | `/users/{id}/calendar/*`, `/calendar/google/connect`, `/api/me/calendars` | |
| `PUT /me`, `/me/phone*`, `DELETE /me` | none | Q2; no phone verification, no account deletion |
| `/venues/*`, `/moods`, `/mood/generate`, `/auth/*` | none | Q4, Q1, S12 |

### 1.4 Dependencies
- After the Q0 upgrade, the prototype's libraries can be used as they are: `@react-native-vector-icons/feather`, `expo-image`, `expo-linear-gradient`, react-query.
- Keep our `@expo-google-fonts/*` and map the prototype's `fonts.*` names onto ours.
- No Tailwind or CSS conflict.

## 2. Missing scenarios in the prototype

**Broken or unfinished:**
- Logout and delete loop forever (`(tabs)/_layout.tsx`, `(tabs)/profile.tsx`).
- `plan/callin` is a dead end.
- Save-for-later and the bookmark are toasts only; "Change card" says payments come later.
- The mood is dropped when you go on to plan a gathering.
- Step counters disagree between screens.
- `event/review` creates duplicate chats.
- There is no auth gate on deep links.
- Notification toggles are saved but never used.

**Missing states:**
- No error state on Home, Plans or Plan.
- A failed send shows only a toast.
- No "thinking" indicator during the 12 s synchronous call.
- No calendar reconnect banner.
- No notifications bell at all.

**Cases we handle that the prototype drops** (all must survive the redesign):
- Booking:
  - Preview → confirm before anything is booked.
  - Inputs for a missing phone, party size, date or time.
  - Alternative-time chips.
  - The vote rule (at least one vote, top choice).
- Plan states:
  - The `ready_to_book` and `done` statuses.
  - Read-only past plans.
  - A restaurant-side cancellation sends the plan back to planning.
  - A cancelled plan shows who cancelled it and when.
  - A time move asks everyone again.
  - On a booked plan, the table size no longer matching who can come.
- Actions and permissions:
  - `expected_version` / 409 on plan actions.
  - Organizer hand-off through @SeatAll.
  - Remind-to-vote rate limit.
  - Declined people can't vote.
- Chat:
  - SSE replay and de-duplication.
  - Resuming the 1:1 chat.
  - "Continue in the shared chat".
- Calendar: not configured / needs reconnect / choosing calendars.

**Backend features no UI uses yet:**
- Plan suggestions (the prototype has the UI).
- Reschedule, hand-off, `PATCH` plan, manual availability, mark complete.
- Memory notes and signals.
- The "pricier" budget step.

## 3. Integration plan

**A. Safe to integrate (UI only):**
- `src/theme.ts`, with the names aliased to our colours.
- `src/components/ui.tsx`: Button, Card, Chip, Badge, Avatar(Stack), Header, SectionLabel, EmptyState, Skeleton, Sheet, Toast.
- `error-boundary.tsx`, Feather icons.
- Restyling Home, Plans, Messages, chat bubbles, Friends, Landing.

**B. Needs an adapter (wired to our data):**
- `PlanCard` on `PlanSummary`.
- `OptionCard` on our plan view: real `match`, Book only on `book_option_ids`, no stock photo.
- Plan invite and detail views wrapping our panels.
- Ready to book and Review & book on `BookPanel`'s preview → confirm.
- Suggest a change on `/suggestions`, with free times from Q5.
- `CalendarSheet` on `calendarApi.ts`.
- 3-step Create group and Add friend.
- Profile tiles and onboarding (Q2).
- Moods (Q1).
- Unread badges (Q6).
- Photos (Q4).
- Login and register (S12).
- "How you get in", from each outing's `how_to_book` in `app/registry/outings.yaml` (table / walk-in / ticket / time slot / at home). This makes the plan screens work for all 32 outing types, not only restaurants.

**C. Don't integrate:**
- The prototype's backend, `src/api.ts` and `src/auth.tsx` as written.
- The fake helpers in `src/plan.ts`: `slotFree`, `PRICE_PP`, `nextSaturday`.
- Polling.
- Hold timers, card holds and pre-authorization.
- The fake call-in screen.
- The event booking flow.
- Named diets in the group "harmony" breakdown.
- The 123456 phone verification, fake contacts sync, notification toggles and delete account.

## 4. Step order
The plan is in `~/.claude/plans/…` and is mirrored here. Each step is one commit, approved first.

| Step | Work |
|---|---|
| 0 | Close out My Plans, branch `feature/ux-refresh`, git-ignore clutter, this report |
| 1 | SDK 58 upgrade, behaviour unchanged |
| 2 | Theme + UI kit |
| 3 | Expo Router shell with the new tabs, mounting our existing screens |
| 4–9 | Restyle Home, Plans, Messages, Chat, Plan screen, Ready / Review & book |
| B2 | Free times |
| 10 | Suggest a change |
| B1 | Unread counts, then the Messages badge |
| B3 | Photos |
| B4 | Preferences write, then onboarding + Profile |
| 11 | Friends / group / Landing / Profile restyle. 11a built: the Friends tab, Find friends (exact @handle or email, one-sided) and the 3-step Create group (friends only, you're the admin; "Plan your first gathering" opens the chat with the message ready, not sent); tapping a friend opens your private chat with a plan for the two of you ready. Left out on purpose: the prototype's dietary badges on friends (never tie a dietary need to a name), "plans together" counts (no API), Sync contacts (S16c). 11b built: the landing screen (our user picker until S12, no stock photo and no member count, both untrue) and the Profile (header, Save to profile? suggestions, preference tiles, Google Calendar under Integrations, past plans, Switch account / Log out), on the same calls. Left out: the prototype's notification switches (§6 item 4), phone verification and the availability week (no per-person availability yet) |
| B5 | Mood boards |

S12 login stays its own step.

## 5. Risks
- **R1.** Restyling the big stateful screens (`ChatScreen` 698 lines, `GroupChatScreen` 386) can drop edge cases. Restyle around the logic, and run QA §5b every step.
- **R2.** The two meanings of `/cancel` (§1.3).
- **R3.** The prototype's copy promises things we don't do ("table held", "we'll text you", "reservation count updated"). All copy must be checked against real behaviour.
- **R4.** Stock fallback photos look like real ones.
- **R5.** The SDK 49 → 58 jump: libraries and React 19 types. Do it first, alone, with behaviour unchanged.
- **R6.** Places photos are billed per request, so they must be cached. B3: the browser keeps a photo for a day and "no photo" for an hour; images load only when near the screen; ids shorter than a Google place id (the demo places) never reach Google. Not covered: a shared server cache, and a limit on how often one person can ask (both after S12 login).

## 6. Where the prototype's logic is better (to discuss)
1. Real sign-in and onboarding. Ours is S12, planned with cookie sessions rather than JWT.
2. Editing preferences in the Profile → Q2.
3. Per-chat unread tracking → Q6.
4. Per-user notification settings. We have none.
5. The organizer's accept / decline of suggestions. Checked in step 10: ours already lets only the organizer decide (`plan_edits.locked_plan`), as the prototype does. Built in step 10 with these decisions (Beste, 2026-10-29):
   - The organizer gets **Change the time** (the same picker, a confirm, then `POST /reschedule`) instead of Suggest a change; there is no place picker for them, because they choose by booking.
   - On a **booked** plan, guests can still suggest. The organizer's Accept for a time or place is replaced by "Cancel the booking first to accept this"; Decline works, and a note can still be accepted. Change the time is hidden.
   - **Backend gap, not fixed here:** `plan_suggestions.resolve` accepts a place on a booked plan, which changes `selected_option_id` while the table at the old place stays booked. The web never offers it; the agent's `decide_suggestion` path should refuse it too (for Anu).

Ours stays where it's better:
- SSE instead of polling.
- The async agent with a live trace.
- Booking preview → confirm instead of a silent snap to the nearest seating.
- A time move asks everyone again instead of silently releasing the booking.
- The Jev speak gate.
- Real availability.

## 7. B5 mood boards: design note (for approval before code)

**What the prototype does.** You pick at least 3 stock photos from Unsplash, each tagged with one vibe, and can
add a few words of context. Its server turns the vibes into a keyword query and searches venues itself
("cozy intimate dinner wine"). Saving keeps a title, the photo URLs, the vibes and the context.

**What we keep.** The flow and the look: the Moods tab, "Setting the mood" (pick pictures, then add context),
"Your mood" (a collage, an editable title) and saved moods you can reopen or delete.

**What changes, so it fits our system.**
- **No keyword search.** "Find places for this mood" opens your private SeatAll chat with the request ready
  ("Find somewhere cozy and romantic for dinner: candlelit, hidden gem"), and nothing is sent until you press
  send. The agent, Jev routing and our ranking do the finding, as for any other request.
- **Vibes in our words.** Each picture carries one of our vibe words (cozy, casual, lively, quiet, upscale,
  romantic, trendy, intimate, outdoor, artsy, nightlife, family_friendly), the same list as the Profile, so a
  mood, your profile and a plan speak the same vocabulary. The prototype's "brunch" is an occasion, not a vibe.
  It becomes the request's wording ("for brunch"), not a vibe.
- **With a plan.** "Use for a plan" sets an open plan's vibes through the existing `PATCH /api/plans/{id}`
  (organizer only, up to 5 vibes), so the agent's plan block shows them. Optional: "Add these vibes to my
  profile" through B4's `PUT /api/me/preferences`.
- **Storage.** A new `moods` table (migration `0009`, Anu to review): id, user_id, title (≤ 60), vibes (text[],
  our words, ≤ 5), picture keys (text[], ids of the built-in pictures, not URLs), context (≤ 200), created_at.
  Only its owner reads or changes it: `GET/POST/DELETE /api/me/moods`.

**Open questions.**
1. Pictures: inspiration photos bundled with the app (downloaded under the Unsplash licence, credited, labelled
   as inspiration, not a venue), or illustrated tiles (colour and icon, no photos)? Google Places photos would
   show real venues and cost money per picture, so they're not offered.
2. "Find places for this mood": request ready in the private chat (you press send), or sent right away?
3. Include "Use for a plan" and "Add to my profile" in B5, or leave them for later?

**Decided (Beste, 2026-10-30).** (1) Ten inspiration photos bundled with the app (`apps/mobile/assets/moods/`,
Unsplash licence, `CREDITS.md`), each re-tagged from what it actually shows (several of the prototype's tags didn't
match their pictures), and labelled as inspiration. (2) The request is typed into the private chat and you press
send. (3) "Add these vibes to my profile" is in; "Use for a plan" is left for later (not decided).

**Redesign (Minhae and Anu, from 2026-11-06).** Beste's B5 screens are restyled to the new Figma frames, one step at
a time; the team agreed the mood board may be overridden. M1, the Moods tab (frame 1): "Inspiration Gallery" with its
subtitle, a dashed "Create new mood", "Your Moods" with "N Boards", and each saved mood as a full-width card (first
picture, title, chips: image count and first vibe). Quick add is gone. Still to do: M2 pick and context screens, M3
result screen, M4 a saved mood to a group chat; the frames drop the Moods tab from the bottom bar (not done, open).
Decided 2026-11-06: mood boards are for places (restaurants and venues), not events. "Find events with this mood" and
`moodEventRequest` are removed from the app; the agent prompt still mentions a mood board's event request
(`strategy/things_to_do.md`, `tools.md`) and is cleaned in a separate commit.
Pictures: 41 more Unsplash photos added (51 in all, each tagged with a vibe; credits in `assets/moods/CREDITS.md`),
so a board can hold 5-12 pictures. Still thinnest on artsy (3) and cozy (4).
M2, the pick and context screens (frames 2 and 3): "Setting the mood" with a staggered picture grid and "Generate Mood
(n/5)"; a board needs 5 to 12 pictures (decided 2026-11-06; 12 is the server's limit, the minimum is only in the app).
"Add Context" is one multiline box with Continue and Skip; the vibe chips are gone (the vibes come from the pictures).
There is no Skip on the pick screen, since a mood needs its pictures.
M3, the result screen (frame 4): "Your Mood" with a collage of the first four pictures and a Mood Profile card (the title,
editable on a new mood). A new mood has one action, "Save to my moods" (it then opens the Moods tab), with a line saying
you can find places once it is saved; no "Find places", no Done link, no vibe tags. A saved mood has "Find places with this
mood" (types the request into the private chat) and Delete; "Add these vibes to my profile" is removed (2026-11-06). The result is pushed on top of
the pick screen, so Back returns to the picks with them kept.
Editing a saved mood (2026-11-06): the pencil on the title renames it (saved when you leave the field); "Edit pictures"
opens the pick screen with the mood's pictures ticked ("Save changes (n/5)"), recomputes the vibes from them and keeps the
words. New `PUT /api/me/moods/{id}`, the same checks as a new mood, owner only (404 for anyone else); no schema change.
M4, a saved mood to a chat (2026-11-06): "Find places with this mood" first asks "Who's coming?" (`mood/who`, `MoodWho.tsx`):
Just me (the private SeatAll chat), one of your groups, or New group with friends (the Create group flow; its "Plan something"
types the request in). A group's chat opens with `@SeatAll Find somewhere ...` typed in, never sent. The mood stays private:
only the request text goes into a chat. Client only, no server change.
