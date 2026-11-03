# UX v2: the design handoff on our app (plan)

Source: the team's design handoff (`design_handoff_seatall_mobile/`, git-ignored: it holds portraits; open
`SeatAll App.dc.html` in a browser for exact layout and copy, `Design Rationale.dc.html` for the why). It builds on
PR #41 (UX refresh), on branch `feature/ux-v2`, as its own PR after #41.

## Decisions (Beste, 2026-11-01)

| # | Question | Decision |
|---|---|---|
| D1 | Where | New branch `feature/ux-v2` on top of `feature/ux-refresh`, one step per commit, its own PR after #41 |
| D2 | Book rule | **Keep today's rule** (at least one vote and the top choice, 2026-10-26). The vote cells show progress. The design's majority rule goes to Anu and the team as its own backend step (B-V8) |
| D3 | Things with no backend | Shown as **"coming soon"**: present in the layout, disabled and labelled, never pretending to work |
| D4 | Onboarding | **Follow v2**: required step 1 (full name, @username; photo is "coming soon"), the "what you love to do" tiles, the weekly grid. Needs B-V1 to B-V3 first |

Rules that stay: the agent, Jev, booking (preview, then an explicit yes), RSVP and vote rules, the three preference
states, no dietary need tied to a name, nothing sent to the agent without the person pressing send.

## Coming soon (D3)

Shown disabled with a "Coming soon" label, nothing behind them: landing member count, Continue with Google /
phone sign-in, curated events and the
"Who's joining → Review & invite" flow, "What friends are up to", the rhythm pill, online dots, the day-of card,
people's photos (initials avatars stay), 1:1 Message from a friend's profile (until B-V5), notification toggles,
Delete account, "Invite" someone not on SeatAll.

## Backend steps (each its own commit; Anu reviews schema and memory changes)

| Step | What | Why | Schema |
|---|---|---|---|
| B-V1 | `PUT /api/me` for full name and @username (format, unique, case-insensitive). **Built**: the first name shown follows the full name's first word; a taken @username is 409; `seatall`, `everyone`, `admin` and a few others are reserved ("@SeatAll" calls the agent); `GET /api/me` gains `full_name` | Onboarding step 1, Profile edit | none (users columns exist) |
| B-V2 | `activity_interests` in `GET/PUT /api/me/preferences`, values from `outings.yaml` activities. **Built**: ids checked against the sheet, `choices.activities` lists them; the 21 tiles map to ids in V3. The agent doesn't read it yet (a later agent step) | "What do you love to do?" tiles | none (column exists, unused) |
| B-V3 | The weekly grid (Mon–Sun × morning / afternoon / evening). **Built** (Beste, 2026-11-01): `preferred_times` holds only per-day values, `monday_morning` … `sunday_evening`; migration `0011` (renumbered after master's `0010_event_options`) turned old answers into their days | Onboarding step 4, Profile week strip | migration `0011` (CHECK + data), Anu to review |
| B-V4 | **Built**: `trigger_kind` on every chat message (history, live event, replay, hub): the `agent_triggers.kind` whose `message_id` is that message, else null. The nudge is linked in the same transaction as the message (`save_message(trigger_id=)`), so the live event already carries it | Dashed "spoke up · …" bubbles in the group chat | none |
| B-V5 | 1:1 chats between people (a new conversation kind) | Friend profile Message, Messages "Direct" filter | new kind + CHECK, Anu |
| B-V6 | **Built**: add a member (any member, a friend of theirs), hand on admin, leave (refused for the admin while others remain and for an open plan's organizer; declines the group's open plans; the last one out archives it); system lines in the group chat; `is_admin` read from the role. Rules decided 2026-11-02, in `docs/DATA_MODEL.md` §group_members. "Pick friends" plans with them in the private chat (no new group); a group from a selection was already V13 | Start a plan "Pick friends", Group info | none (`group_members.status` exists) |
| B-V7 | Mute SeatAll nudges per person per group; `group_quiet` trigger for Home's "SeatAll noticed" | Group info toggle, Home card | new column, new trigger kind, Anu |
| B-V8 | The majority Book rule (D2: for the team, not built until decided) | Design round 2 | none |

## Screens (build order; one commit each, checked in the browser)

| Step | Screen | On existing APIs | Needs |
|---|---|---|---|
| V0 | Theme tokens from the handoff (`theme.ts`, `colors.ts`), this plan | — | — |
| V1 | Landing | the warm background drawn (no photo); Sign in opens the test-person sheet until S12; Google, the member count and Find friends coming soon | — |
| V2 | Find friends (dark, optional) | **Dropped** (docs/READINESS_PLAN.md C3, 2026-11-02): the screen and the landing's "See which friends are here" are gone; contacts sync needs a Google People permission not worth it now. Friends are added by @username or email | — |
| V3 | Onboarding (4 steps, Skip after step 1). **Built**: required name and @username (PUT /api/me), photo coming soon, calendar card; 14 cuisine and 21 activity photo tiles (bundled, `assets/onboarding/`, Unsplash licence); spending labels now Casual / Moderate / Special / Premium everywhere; the week grid; each step saves what you touched, untouched stays never answered; no app header on this screen | prefs endpoint, calendar | B-V1, B-V2, B-V3 |
| V4 | Home | **Built**: photo hero + Start a plan (private chat until V5), Quick ideas (typed, never sent), Coming up (your next plan, its Google photo when it has one); SeatAll noticed, curated discovery and friends' activity coming soon, nothing invented; the v2 header (S mark, round buttons, a dot on the bell). The old prompt box and "Recently planned with" are gone (not in the design) | — |
| V5 | Start a plan sheet | **Built**: one sheet for every Start a plan (Home, Plans tab); your groups open their chat, Just me opens the private chat (new greeting "Who's it with, when, and what's the mood?"); Pick friends lists your friends and opens the private chat with "Let's plan something with @a and @b" ready to send (B-V6). Rows show members, not "last out" (not tracked) | — |
| V6 | Curated event → joining → review | **Built** as one coming-soon screen (`app/curated.tsx`, from Home's curated card "See how it will work ›"): a photo hero "Curated for {name}", how it will work in three steps (picked for you, say who's coming, draft the plan and book at the venue: events are discovery only, no Book), and "Ask SeatAll now" (the private chat with a request typed, unsent). Asking for events already works in chat (master's events service, `search_events` / `choose_event`); what is coming soon is the curated feed itself, SeatAll picking events unasked. No made-up event is shown | a curated feed |
| V7 | Group chat | **Built**: plan bar with the place; pinned "Are you in?" with Suggest a change (guests); "SeatAll asked you" strip (same test as the server's answers-SeatAll rule); thinking bubble with "Nothing is booked or saved until it says so" (the group chat gets no tool steps); Try again / Ask differently on a failed turn; one live options card per plan, Why line from the ranking reasons, one anonymous cell per voter. Not done: the card's table line (the table check isn't sent to the app), the title opens Group info (V16). SeatAll's own nudges are dashed with "spoke up · why" (B-V4) | — |
| V8 | Plan details | **Built**: Plan Status head (kicker, serif title, confirmed pill) or the organizer's Ready to book head under today's rule ("1 of 3 voted", Ready to book / It's a tie / Almost there; never "Proposal confirmed"); Time/Place card with the venue photo; the v2 "Booking confirmed" card (also in chat: code, party, Add to calendar, Directions, cancel window, Cancel booking…); day-of card coming soon; venue-cancelled banner with See alternatives; places as a photo carousel; guest cards with ✓ / ◷ / ×; Book for the party size + Wait for others · remind; guests' Suggest new time / place; Change the time, Hand off plan (a sheet of people who said yes; `POST /organizer`) and Cancel plan as text links. Not done: Invite more (the chat can't take typed text from a plan yet) | — |
| V9 | Booking sheet | **Built**: one bottom sheet for chat and plan screen: checking, phone ("Secure your reservation", +1, verify by text coming soon), the cancellation timeline (the preview now also returns `cancellation_policy` as data, decided 2026-11-01), the exact sentence being confirmed, reservation under, "No charge today", Heads up, Accept policy & book table, Table booked, walk-in (`not_a_restaurant`, Maps for the number: no host phone in our data), failed with Try again, other times. Still preview first, book only on the click | — |
| V10 | Suggest alternative | **Built**: one screen with Different time / Different place (the organizer's Change the time shows the time half only, with a confirm); a month calendar where only the next two weeks can be picked (green dot = a time fits everyone known), time tiles with counts; the plan's other places with photos and radios (no search: Q3); nearby places coming soon; a note for the organizer; "Suggest to {organizer}" | — |
| V11 | Plans tab | **Built**: "My Plans" with + Start a plan (the "Who's this plan with?" sheet); Invitations (photo thumb, "New" for a day, Invited by, Accept / Decline with the same opt-out confirm), Upcoming plans (the first as a photo card with status, faces and who's confirmed, the rest as icon cards), Drafts & pending (dashed), You can't make it, the v2 empty state. A peach icon tile where a place has no photo. The filter chips are gone (not in v2). Re-reads on every visit | — |
| V12 | Messages | **Built**: search (names, people, places, the last message), All / Groups / Direct / With a plan (Direct = the private SeatAll chats until 1:1 chats exist, B-V5), "Recent conversations · n with a live plan", rows with a face pair (+n), "n guests" or Planner, time, last message, the unread count on the faces, and a plan strip (Booked / Ready to book / Active plan / Draft; the name left out when the row already has it). Faces and plans come from the groups and plans lists the app already reads, so no API change. The New chat button opens "Who's this plan with?" | — |
| V13 | Friends | **Built**: dismissible Sync Contacts (coming soon) and Connect Calendar (only when not connected) cards, remembered per person in the browser; the Groups bento (Create group tile, face-stack cards, See All past three); friend cards with a Plan pill (opens the private chat with a plan for the two of you ready to send, until V14); Select → "Start a group chat" opens Create group with those friends already picked (no B-V6 needed: an admin already makes groups from friends and group mates); the Add friend button. The rhythm pill and online dot are left out (no data) | — |
| V14 | Friend profile | **Built** (`app/friends/[id].tsx`): a warm cover with their photo or initial, name and @username; Start a plan (the private chat with "Let's plan something with @them" ready to send); a groups-in-common count; the groups you share with how many open plans each has (open its chat). Message, "nights out", "rhythm" and the Together strip are coming soon (no per-person shared history, no 1:1 chats). No preferences shown. The Friends tab now opens it on a tap; the Plan pill still goes straight to the chat | B-V5 for Message |
| V15 | Create group | **Built**: "Create Group" with Step n of 3 and the bar; Name your group (centred field, the v2 suggestions); Who's in {name}? (search, picked faces with ×, Existing SeatAll friends with round checks, "Can't find someone?" → Add friend, and the list re-reads on coming back); Group Created! (name, members, "You're the admin"), Plan something (the group chat with a request ready, not sent) / Maybe later. The design's "Invite them to join SeatAll" became Add friend: there is no invite to send | — |
| V16 | Group info | **Built** (`app/group/[id].tsx`, from the chat title's "info ›"): a cover with faces (a past night's venue photo when there is one), "n members · X is admin", Open chat (one button since 2026-11-02: every plan of a group lives in its chat, so "Start a plan" went to the same place), members / open plans / nights out counts, the open plan card, past nights, the members grid (admin star) ending in the round + Add tile (a sheet of your friends not in it; the extra "+ Add" link was removed 2026-11-02), the admin's member sheet (View profile, Make admin), Leave group (the admin sees why it's blocked; others see what leaving changes). SeatAll nudges mute is coming soon (B-V7). No group photo or "since" date (not stored) | B-V7 for mute |
| V17 | Moods | **Built**: Mood boards (Create new mood photo card, Your moods as a two-column grid with "n images" and the saved date, Quick add: Date night / Big group / Outdoor / Live music / Cozy open Create mood with a matching picture already picked); Create mood (masonry with ticks and each picture's vibe, at least 3); Add context (vibe chips Quiet / Lively / Romantic / Casual / Upscale / Outdoor, in our words, plus a note); the result (2×2 mosaic, Mood profile, editable title, tags, "Here's what I'll ask for", Find places / Save / Add these vibes to my profile / Delete). The design's sample boards are not shown, only saved ones | — |
| V18 | Profile | **Built**: the head (avatar with an edit badge, name, @username · Chicago, Edit profile → onboarding); Your preferences as v2 tiles (an Activities tile reads `activity_interests` and opens onboarding); Your availability = "Your usual week", the 21 per-day times (B-V3) as morning / afternoon / evening cells, Edit opens the same sheet; Your moods (saved ones side by side, View all); What SeatAll remembers (the "Save to profile?" suggestions as dashed cards, the notes from `/api/me/notes` with forget); Integrations (Google Calendar: Connect / Manage with the calendar choice and Disconnect); Notifications and Delete account coming soon (no backend); past plans; Switch account and Log out. The design's dated week with arrows needs free/busy per date, so the strip shows the usual week | — |

Order: V0 → V1 → V2 → B-V1 → B-V2 → B-V3 → V3 → V4 → V5 → V7 → V8 → V9 → V10 → V11 → V12 → V13 → V15 → V17 →
V18 → B-V4 → B-V6 → V14 → V16 → V6. B-V5, B-V7 and B-V8 wait for Anu or the team.

## B-V3: where the weekly grid lives

**Decided (Beste, 2026-11-01): replace the 6 values with 21 per-day values** in `preferred_times` (a stricter form of option A: old values are converted, not kept). Anu to review the migration.

The design's grid is 7 days × morning / afternoon / evening (21 cells, with "Weekday evenings", "Weekends" and
"Clear" shortcuts). Today `user_preferences.preferred_times` holds 6 values (weekday / weekend × part of day), checked
by a CHECK constraint. It is read in five places: the CHECK, `plan_availability._from_preferred` (turns it into free
windows for the time picker and the agent's availability check), `directory` (the agent's view), `resolution` and
`tools` (count and label it as "usual times"), and `privacy.PRIVATE_KEYS` (never said to others).

| Option | What changes | For | Against |
|---|---|---|---|
| **A. Day-level values in `preferred_times`** (recommended) | Migration `0010`: the CHECK also allows `mon_morning` … `sun_evening` (21 more values); `_from_preferred` reads a day as well as weekday / weekend. The grid saves day values; old values keep working and show as their rows (weekday_evening = Mon–Fri evenings) | One field, one meaning: every reader (agent, privacy, time picker) keeps working with no other change; seeds and chat stay valid | The field mixes two granularities; the grid has to show old values as rows |
| B. A new column (`usual_slots`, 21 values) | Migration `0010` adds it; availability, directory and `PRIVATE_KEYS` read it too | The grid's own field, nothing mixed | Two fields for the same idea; a missed reader could leak private times or ignore them |
| C. No schema change | The grid saves the closest of the 6 values (Mon–Fri evenings ticked → weekday_evening) | Nothing to migrate | Loses detail: tick only Tuesday evening and it comes back as every weekday evening |
