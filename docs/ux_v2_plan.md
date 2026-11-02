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
phone sign-in, SMS verify code, contacts sync (Find friends step, Sync Contacts card), curated events and the
"Who's joining → Review & invite" flow, "What friends are up to", the rhythm pill, online dots, the day-of card,
people's photos (initials avatars stay), 1:1 Message from a friend's profile (until B-V5), notification toggles,
Delete account, "Invite" someone not on SeatAll.

## Backend steps (each its own commit; Anu reviews schema and memory changes)

| Step | What | Why | Schema |
|---|---|---|---|
| B-V1 | `PUT /api/me` for full name and @username (format, unique, case-insensitive). **Built**: the first name shown follows the full name's first word; a taken @username is 409; `seatall`, `everyone`, `admin` and a few others are reserved ("@SeatAll" calls the agent); `GET /api/me` gains `full_name` | Onboarding step 1, Profile edit | none (users columns exist) |
| B-V2 | `activity_interests` in `GET/PUT /api/me/preferences`, values from `outings.yaml` activities. **Built**: ids checked against the sheet, `choices.activities` lists them; the 21 tiles map to ids in V3. The agent doesn't read it yet (a later agent step) | "What do you love to do?" tiles | none (column exists, unused) |
| B-V3 | The weekly grid (Mon–Sun × morning / afternoon / evening) | Onboarding step 4, Profile week strip | **decision for Anu**: finer than `preferred_times` (6 values). Options: day-level values in `preferred_times` (CHECK and `plan_availability._from_preferred` change) or a new column |
| B-V4 | `trigger_kind` on chat messages a nudge posted (join `agent_triggers.message_id`) | Dashed "spoke up · everyone voted" bubbles | none |
| B-V5 | 1:1 chats between people (a new conversation kind) | Friend profile Message, Messages "Direct" filter | new kind + CHECK, Anu |
| B-V6 | Groups: create from a friend selection, add a member (any member), leave | Start a plan "Pick friends", Group info | none (`group_members.status` exists) |
| B-V7 | Mute SeatAll nudges per person per group; `group_quiet` trigger for Home's "SeatAll noticed" | Group info toggle, Home card | new column, new trigger kind, Anu |
| B-V8 | The majority Book rule (D2: for the team, not built until decided) | Design round 2 | none |

## Screens (build order; one commit each, checked in the browser)

| Step | Screen | On existing APIs | Needs |
|---|---|---|---|
| V0 | Theme tokens from the handoff (`theme.ts`, `colors.ts`), this plan | — | — |
| V1 | Landing | the warm background drawn (no photo); Sign in opens the test-person sheet until S12; Google, the member count and Find friends coming soon | — |
| V2 | Find friends (dark, optional) | only the first state, before sign-in (`/find-friends`); Find my friends coming soon, no fake contact search or friend count | — |
| V3 | Onboarding (4 steps, Skip after step 1) | prefs endpoint, calendar | B-V1, B-V2, B-V3 |
| V4 | Home | plans, quick ideas, Coming up; noticed card / discovery / friends feed coming soon until B-V7 | — |
| V5 | Start a plan sheet | Just me, your groups; Pick friends after B-V6 | B-V6 for Pick friends |
| V6 | Curated event → joining → review | coming soon screens only | — |
| V7 | Group chat | one live options card (client), thinking steps, error + Try again | B-V4 for dashed nudges |
| V8 | Plan details | today's rule (D2), vote cells, guests, suggest, booked card, venue-cancelled | — |
| V9 | Booking sheet | phone, policy timeline from the preview's `cancellation_policy`, walk-in variant (`not_reservable`), failed; verify code coming soon | — |
| V10 | Suggest alternative | month calendar on `/free-times` (14 days shown, the rest greyed), place radios | — |
| V11 | Plans tab | as today, v2 look | — |
| V12 | Messages | search and filters on the client; Direct after B-V5 | — |
| V13 | Friends | groups bento, friend cards, select mode → group chat after B-V6 | B-V6 |
| V14 | Friend profile | shared groups; stats and "Together" coming soon | B-V5 for Message |
| V15 | Create group | as today, v2 look | — |
| V16 | Group info | members, open plan, Open chat; Add / Leave after B-V6, mute after B-V7 | B-V6, B-V7 |
| V17 | Moods | as today, v2 look | — |
| V18 | Profile | tiles, week strip (B-V3), moods, "What SeatAll remembers" (`/api/memory/notes`), Integrations | B-V3 |

Order: V0 → V1 → V2 → B-V1 → B-V2 → B-V3 → V3 → V4 → V5 → V7 → V8 → V9 → V10 → V11 → V12 → V13 → V15 → V17 →
V18 → B-V4 → B-V6 → V14 → V16 → V6. B-V5, B-V7 and B-V8 wait for Anu or the team.
