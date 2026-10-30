# The design vs. the web app today

What the team's design (`SeatAll UX Design/`, 45 screens) shows, what the web app has on 2026-10-28 (after PR #39), and what it takes to close each gap. Written so we can decide what to build, in what order, and what not to build.

How to read the "Needs" column:
- **Web**: only screens; the API already has what's needed.
- **API**: a new or changed endpoint, no database change.
- **Schema**: a database change. Anu decides.
- **Decision**: the design goes against something the team already decided, so it needs a choice first.

## 1. The biggest gaps

1. **The Plans tab.** In the design it's "My Plans": invitations with Accept / Decline, upcoming plans, then drafts. In the app it opens the private chat with SeatAll, and there's no list of plans except the top 3 on Home.
2. **Suggest a change.** The design's invite and plan screens lead to "Suggest a change", then "a different time" (a calendar with "4/5 free" times) or "a different place". The API can already save, list, accept and dismiss suggestions. The web has no screen for any of it.
3. **Ready to book.** For the organizer: who's confirmed and who's pending, then "Book for 3 people" or "Wait for others". Today that's the Book button on a venue card in the chat.
4. **Onboarding.** Four steps in the design: your profile, dietary needs and cuisines, what you like to do and your budget, and your Chicago neighborhoods. The app has no onboarding: a user picker stands in (login is S12), and preferences come only from chat.
5. **Photos and venue detail.** Every venue in the design has a photo, a rating count, a price per person and a detail page. The app shows a placeholder tile, because the place search doesn't ask Google for photos.

## 2. Screen by screen

### Getting in

| Design screen | Today | Gap | Needs |
|---|---|---|---|
| Landing Screen (Continue with Google / email, sign in) | A list of test people to pick from | Real sign-in | API + Decision: S12 login (planned: email + password and Google, cookie sessions) |
| Onboarding 1: profile (photo, name, @username, connect calendar) | None | The whole screen. Profile photos have no storage | API (save the profile); Schema for photos |
| Onboarding 2: dietary needs, cuisines, cuisines to avoid, severe allergies | None (set in chat, or through "Save to profile?") | The screen, and an endpoint to save preferences | API (the preference fields already exist and are tri-state: we must keep "never answered" apart from "none") |
| Onboarding 3: what you love to do (concerts, sports, theater…), spending style $–$$$$ | None | Same | API; check that activities have a field (budget does) |
| Onboarding 4: Chicago neighborhoods | None (`home_area` exists, one value) | Picking several areas | API; Schema if more than one area per person |
| Add / Verify phone number (sheet before booking) | The Book panel asks for a phone when it's missing | A separate sheet and a verify step | Web for the sheet; Decision for verifying by SMS (no SMS provider today) |

### Home

| Design | Today | Gap | Needs |
|---|---|---|---|
| "Ready for a gathering? Start a plan" | "Ask SeatAll anything" box and 4 quick chips | Wording and layout | Web |
| SeatAll curated discovery (an event card, "98% affinity", "4 friends interested") | None | Event discovery | Decision: events (SeatGeek, Luma) were agreed as show-and-link, no booking; "friends interested" needs data we don't have |
| Quick suggestions (Dinner this week? Weekend coffee?) | 4 chips | Similar; photos | Web |
| In-progress plans with avatars and a status pill | "Your plans" (3) with the "Your answer needed" chip | Avatars, "View all" leading to the Plans tab | Web |
| Recent activity ("Sarah joined 'Brunch Bash'") | None | A feed | API (`activity_events` already records these) |

### Plans

| Design | Today | Gap | Needs |
|---|---|---|---|
| Plans Tab: invitations (Accept / Decline), upcoming, drafts | The tab is the private SeatAll chat | The whole list; the private chat moves under "Start a plan" | Web (`/api/me/plans` has `my_rsvp`; past plans exist on Profile) |
| Plan Invite: "You're invited!" with Works for me / Suggest change / Can't make it | The "Are you in?" card in chat and on the plan screen (PR #39) | A full invite screen, and Suggest change | Web |
| Plan Status / Group View: time, place with photo, guests, suggestion cards ("Mike suggested Friday 8:00 PM"), Suggest new time / place | The plan screen: time, place, booking, RSVP, places and votes, guests | Suggestion cards and buttons, photo, "Confirmed 2h ago", avatars, Invite more | Web for suggestions; API for "answered 2h ago" (stored, not sent) and Invite more |
| Suggest a change: time or place, plus smart alternatives ("Saturday 7:30, 4/5 friends available") | None | The screen | Web + API: the times come from the availability service, which has no endpoint giving the group's free times |
| Suggest a different time: month calendar, times marked "All free" / "4/5 avail" | None | The screen | Same |
| Suggest a different place: search plus recommended alternatives (similar vibe, closer, better for groups) | None | The screen | API (a place search for the web, today only the agent searches) |
| Change Attendance: "Can't make this plan?" Opt out / Reschedule / Keep my spot | "Leave this gathering?" goes straight to opting out (PR #39) | The choice step with Reschedule | Web, once Suggest a change exists |
| Opt Out: Confirm Withdrawal, with an optional note ("Something came up, sorry!") | Built without the note | The note | Web (post the note as a chat line) |
| Reschedule: "Start over from the beginning?" with what changes | The organizer's Cancel booking asks table-only or whole plan; moving a booked plan isn't allowed | A reschedule warning for a booked plan | API + Decision: today a booked plan can't be moved; cancel the table first |
| Ready to Book: confirmed (3), still pending (2), Book for 3 / Wait for others | Book on the venue card, with a Heads up about who hasn't answered | The screen | Web |
| Plan: Slot Filled Up & Reschedule: alternative times "auto-held", "4/5 group free", Update plan to 8:45 PM | When the venue cancels: a chat line, the plan back to planning, the agent offers another table (PR #39 adds the label) | The screen | Web + API; Decision on holds (see section 3) |

### Booking

| Design | Today | Gap | Needs |
|---|---|---|---|
| Review Cancellation Policy: free-cancellation timeline, late fee, house rules, I agree | The Book panel shows the fee and the free-until time; the plan screen shows the policy | The timeline layout and the agree tick | Web |
| …a card guarantee, a $100 pre-authorization hold, a 15-minute hold timer | None | Payments and holds | Decision: the booking is a demo (agreed scope); no payments |
| Walk-in & Call-in Only: call the venue, queue forecast | Every restaurant goes through the demo booking service | Venues without online booking | Decision: today all restaurants are bookable in the demo; a "call them" path would need a per-venue flag |

### Chats

| Design | Today | Gap | Needs |
|---|---|---|---|
| Messages & Groups Hub: search, guest count, place, unread badge, "3 events with unconfirmed seat selections, Review" | A list of chats with the last message | Search, the extra details, unread counts, the review banner | Web; API for unread counts |
| Group Chat with @SeatAll: venue cards with photo, "98% match", features (vegan menu, patio, ~$52/person), Vote (2), Hold table; quick replies ("Suggest 8:00 PM instead"); reactions | Venue cards with match %, rating, price, address, Vote / Book; the "Are you in?" card; the vote card | Photos, per-person price, feature tags, vote count on the button, quick replies, reactions | Web for layout and quick replies; API for photos and per-person price; Schema for reactions |
| …a header saying "Syncing party taste profiles · 4 profiles merged" | None | Wording | Web |

### Friends and groups

| Design | Today | Gap | Needs |
|---|---|---|---|
| Friends Tab: Sync contacts, Connect calendar, groups grid, friends with @handle | Groups and friends, add by handle, new group | The cards and the layout | Web |
| …each friend's "rhythm" (every week / month / 3 months) | None | Storing it and nudging | Schema + Decision (new feature) |
| Create Group: name with suggestions, then members with search and rhythm, then "Group Created! Plan something with this group?" | One "New group" form | The 3 steps | Web (rhythm: Schema) |
| Sync Contacts modal | None | Contacts import (S16c, not built) | API + Decision |
| Connect Calendar modal | Profile connects; a reconnect banner | The modal and where it appears | Web |

### Profile

| Design | Today | Gap | Needs |
|---|---|---|---|
| Profile: photo, Edit profile, preference cards with Edit, availability week, moods, integrations, notification toggles, log out, delete account | Preferences (read-only), "Save to profile?" suggestions, Google Calendar, past plans, switch account | Editing preferences, availability, notification settings, delete account | API (edit preferences); Schema (notification settings); Decision (delete account) |
| Edit Availability: days, morning / afternoon / evening, specific times | Times can be entered for one plan (API), not for yourself | The sheet and an endpoint for your usual times | API |

### Not in the app at all

| Design | Needs |
|---|---|
| Mood Boards, Create Mood, Mood Generated ("Find venues with this mood") | Decision: a whole feature (images, generation, matching venues to a mood). Not in the rollout plan |
| Event Recommendation, Choose Companion, Review Plan ("Anatolian Nights", invite Caner, 30-minute hold) | Decision: event discovery is show-and-link only; holds don't exist |
| Restaurant Detail with a "Group Harmony Breakdown" | Decision: see below, it names one person's diet |
| Frame 12 "Accepting plans", Frame 16 "SeatAll Suggesting plans" | Section titles in Figma, not screens |

## 3. Where the design goes against an agreed decision

These must be decided before anyone builds them as drawn.

1. **Privacy.** Restaurant Detail lists each person by name with their need ("Elena Rostova: Vegan Diet"), and the group chat mock has a member saying it. The agent's rule (`rules.md`) is to never name one person's dietary needs, only the group's. The detail page would need to say "1 vegan" without the name.
2. **Payments and holds.** Card guarantee, a $100 pre-authorization, 15- and 30-minute table holds, "Accept & Hold Table (1 tap)". Booking is the demo service only, with no payments (agreed scope).
3. **Changing the table size.** Opt Out says "We'll update the table reservation count". The demo booking service can't, so PR #39 tells the organizer instead.
4. **Event booking.** Concerts and theater are shown with a link, never booked. The discovery and companion screens assume SeatAll holds a table for an event.
5. **Tab names.** The screens don't agree with each other (Home / Plans / Friends / Profile; Explore / Plans / Inbox / Profile; Parties / Chats / Seating / Profile). The app has Home / Plans / Chats / Friends / Profile. Pick one set.

## 4. A suggested order

Each step is one PR, with the case list written first (`docs/QA_TEST_PLAN.md`).

1. ~~**The Plans tab** as "My Plans"~~: built (branch `feature/my-plans-tab`): invitations, upcoming, drafts, can't make it; the private chat behind "Start a plan". Past plans stay on the Profile.
2. **Suggest a change**: the hub, a different time, a different place, the suggestion cards on the plan screen, and the "Can't make this plan?" choice. Web, plus one API endpoint for the group's free times and one for place search.
3. **Ready to book** for the organizer, and the cancellation-policy timeline. Web only.
4. **Venue photos and the detail page** (without the per-person diet list). API (Google Places photos; each photo is a billed request) plus web.
5. **Onboarding and editing preferences** in the profile. API (save preferences, keeping "never answered" apart from "none"); Schema only if one person can have several neighborhoods.
6. **The Create group steps, the Friends layout, the Messages details.** Web, plus unread counts.
7. **Login (S12)** for the Landing screen.
8. **Needs Anu or the team first:** friend rhythms, notification settings, reactions, profile photos, contacts sync, mood boards, events, payments and holds.
