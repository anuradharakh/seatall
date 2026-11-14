# Testing the events: a checklist for teammates

What to run and what to look for, in about 30 minutes. Tick a box when it works; write down anything that doesn't (template at the end).
Everything runs on your own laptop and your own local database: nothing here touches GCP or sends real messages.

## 0. Before you start

- [ ] On branch `events` (or `master` once it is merged): `git pull`
- [ ] `gcloud auth application-default login` done (Gemini, the mood match and the free sources' keys need it)
- [ ] Docker's `seatall-postgres` is running. If `make db-up` says the container name is already in use, don't remove the container: the database is already up, skip `make db-up` (a renamed folder changes the Compose project name; the fix is `COMPOSE_PROJECT_NAME=<the old project name>` in a git-ignored `.env` at the repo root)
- [ ] `make migrate` (creates the `events` schema, the read-only `events_reader` role and the main app's tables)
- [ ] `make test-events` passes (about 270 tests, offline)
- [ ] Your database has events. Each laptop has its own: fill yours with the free sources, then embed them:

```bash
make ingest SOURCE=seatgeek
make ingest SOURCE=choose_chicago      # takes a few minutes: it pauses 20 s between requests, on purpose
make embed                              # gives each event a vector for the mood match
```

- [ ] See them: `make psql-events`, then `SELECT title, sources, is_free FROM seatall_events ORDER BY start_at LIMIT 20;`

Not needed unless you own that source (don't run them without asking): `make ingest SOURCE=grok` costs about $1.13 a call; Luma needs a browser sign-in as the SeatAll Luma account; Muse needs a public URL.

## 1. Start the app

- [ ] A stale API on :8080 serves old code. Stop it (`pkill -f "uvicorn main:app"`), then `make api`
- [ ] `make web` in a second terminal; open http://localhost:19006 and sign in with a teammate's email and the shared password (`SEATALL_PASSWORD` in `apps/api/.env`, set by `make seed`) (Node 20 prints a warning about Expo wanting Node 22; it still runs)

## 2. In the private SeatAll chat (as the person you picked)

| Say | Look for |
|---|---|
| "What free events are on this week?" | Event **cards** under a short reply (one line per event, no pasted links). Each card: a warm colored tile, a date badge, a green **Free** pill, venue, who listed it ("via Choose Chicago"), a button that says **Register or details** on a free event, **Get tickets** on a paid one, **Tickets or register** when the price isn't known |
| "Any live music or comedy this week?" | Music and comedy cards; tile colors differ by kind |
| "Something cozy and low-key on Saturday" | Results that fit the feel (this uses the mood match); nothing dated before tomorrow |
| Tap the link button (**Register or details** / **Get tickets**) | Opens the event's own page. Does it match the card? Report a wrong or broken link |
| "Only the free ones" (the quick reply under the cards) | A narrower list |

- [ ] Cards show **availability unknown** when nobody's times are known. That is correct, not a bug
- [ ] An exhibit that is already open shows a **THRU NOV 29** badge and "Open now" (not the day it opened, which would look like a date in the past)
- [ ] No event dated today or earlier; none far outside Chicago

## 3. In a group chat (the plan and the vote)

- [ ] In a group chat or a plan chat with two or more people, ask `@SeatAll free events this week`
- [ ] The cards have a vote count, a **Vote** button and **Get tickets**; voting moves your vote and the count
- [ ] Say "We'd like to go to <one of the events>". The reply says it is saved; open the plan:
  - [ ] the event shows with when, venue, price and "Get tickets or sign up"
  - [ ] if you are the organizer and the plan had no time, the plan's time is the event's start
  - [ ] there is **no Book button** for it; asking SeatAll to book it is refused and points to the link
- [ ] Mixed plan: also search a restaurant in the same plan. Book appears only on the restaurant

## 4. The % match (needs people with times)

The match is how many of the plan's people are free for the whole event. It uses, in this order: a connected Google calendar, free times someone entered for the plan, then usual times from their profile (those count half).

- [ ] With a connected calendar: add something busy at an event's time. The card's match drops and the line reads like "1 of 2 free"
- [ ] The card never says who is busy: counts only (check the card **and** SeatAll's reply)
- [ ] Events are listed best fit first
- [ ] An event with no listed time ("time not listed") or an exhibit that runs for weeks is scored on its best usual start; it should not score 0 just for being "all day"

## 5. Moods

- [ ] Moods tab, open or create a mood, press **Find events with this mood**: the chat gets "Find events that feel …"; send it, and the results fit the feel

## 6. Try to break it

- [ ] An event with no price, no venue, a very long title
- [ ] Ask for something that doesn't exist ("opera on the moon"): a plain "nothing matched", no invented events
- [ ] Ask in a way that needs a date ("this Saturday evening"): the dates are right
- [ ] Ask SeatAll "where is that listing from?": it names the real source (the card's "via …"), not a guess
- [ ] Stop the database or run without `make migrate`: the agent should say events aren't available and carry on with restaurants, not crash

## For the people who own a source

- **Luma (Alberto):** `python -m scripts.luma_authorize` as the SeatAll Luma account, then `make ingest SOURCE=luma`. Report counts fetched, kept and dropped; whether the queries are the right ones (an event found by `tech` is dropped; `wellness` names no category; `python -m app.category_report` scores the rules on the labelled events); hidden addresses stay hidden; duplicates of events other sources have
- **Muse (Alberto):** `make webhook`, expose it (ngrok), `python -m scripts.muse_show_urls <public url>` (URLs are shown once; hashes are stored), paste into Muse, send real posts. Then send us the raw bodies from `SELECT received_at, format, raw_body FROM muse_deliveries ORDER BY received_at DESC;` so the parser can match Muse's real format
- **Booking (Alberto):** with an event option in a plan, run the venue-cancel demo (`POST /api/demo/plans/{id}/venue-cancel`, needs `SEATALL_DEMO_TOOLS`) and check the event option is ignored
- **Grok / X (Anu):** `make ingest SOURCE=grok` only after agreeing the spend; it should add free-food, get-together and pop-up events (category `social`)

## Known limits (not bugs, don't report)

- Events are text-and-cards only: no photos (the sources' images are not licensed for us yet)
- Food and drink events are missing until the Grok or Luma run: there are no dietary or allergy details in any source
- Choose Chicago and SeatGeek permissions are still open, so keep the data on your laptop
- Usual times are a preference, not availability: a 0% match can mean "outside their usual times"

## Reporting a problem

Copy this into the issue or the chat:

```
What I did (the exact message or the buttons):
What I expected:
What happened (screenshot if you can):
Who I was logged in as, and the chat (private / group name):
Anything in the API terminal (error lines, no secrets):
```
