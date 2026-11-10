<h1 align="center">SeatAll</h1>

<p align="center"><b>You bring the vibes. SeatAll plans the night.</b></p>

<p align="center">
  An AI planner that lives in your group chat: it finds places with a table open, runs the vote,<br>
  and books only after a clear yes.
</p>

<p align="center">
  <a href="https://www.python.org/"><img alt="Python" src="https://img.shields.io/badge/python-3.12-3776AB"></a>
  <a href="https://langchain-ai.github.io/langgraph/"><img alt="LangGraph" src="https://img.shields.io/badge/agent-LangGraph%20ReAct-1C3C3C"></a>
  <a href="https://cloud.google.com/vertex-ai"><img alt="Gemini" src="https://img.shields.io/badge/LLM-Gemini%202.5%20Flash-4285F4"></a>
  <a href="#jev-the-quick-decisions"><img alt="Jev" src="https://img.shields.io/badge/classifier-Jev%201.13.0-6E56CF"></a>
  <a href="https://github.com/pgvector/pgvector"><img alt="Postgres" src="https://img.shields.io/badge/db-Postgres%2016%20%2B%20pgvector-336791"></a>
  <a href="https://expo.dev/"><img alt="Expo" src="https://img.shields.io/badge/web-Expo%20SDK%2058-000020"></a>
</p>

<p align="center"><img src="docs/images/group-voting.gif" width="760" alt="SeatAll group chat in the browser: three restaurant cards with match scores; two people vote, the most popular place is highlighted and the organizer gets a Book button"></p>

<p align="center"><sub>Venue photos load live from Google Places and belong to their owners.</sub></p>

<table align="center">
  <tr>
    <td align="center"><b>89 ms</b><br><sub>median routing call</sub></td>
    <td align="center"><b>63 / 63</b><br><sub>agent scenarios pass</sub></td>
    <td align="center"><b>0</b><br><sub>false "yes" before a booking</sub></td>
    <td align="center"><b>5</b><br><sub>event sources, one table</sub></td>
  </tr>
</table>

<p align="center">
  <a href="#why-we-built-it">Why</a> ·
  <a href="#what-it-does">What it does</a> ·
  <a href="#run-it">Run it</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#jev-the-quick-decisions">Jev</a> ·
  <a href="#events-and-mood-boards">Events and moods</a> ·
  <a href="#what-was-hard">What was hard</a> ·
  <a href="#results">Results</a> ·
  <a href="#faq">FAQ</a>
</p>

---

## Why we built it

Planning dinner for six people usually takes a long group chat. Who's free on Saturday? Who doesn't eat meat? Somebody suggests a place, somebody else says it's too far, and in the end one person has to call and book. The thinking is shared; the chore lands on one person.

We wanted an assistant that sits in that chat and does the legwork, but stays honest about it. It should never book something nobody agreed to, never expose one friend's private details to the others, and never claim a table exists when the restaurant hasn't said so.

## What it does

Say what you're after, as loose as *"somewhere cozy for a date night"* or as exact as *"Italian next Saturday at 7, and one of us is vegetarian"*. Tag `@SeatAll`, or don't: a small classifier can tell when a message is meant for it.

| | |
|---|---|
| **Plans for the whole group** | Works out who's coming, remembers what each person can't eat, checks free/busy calendars, and ranks real restaurants (Google Places) for everyone, with the reason under each card |
| **Checks the table first** | The top candidates are checked for an open table *before* they're shown, so a vote is never wasted on a full room |
| **Lets the group decide** | One vote each, changeable. The most-voted place is highlighted. "Can't make it, can we do Sunday?" counts as a suggestion, not a no |
| **Books with a guard** | Only the plan's organizer sees **Book**. It shows exactly what will be booked and any cancellation fee, and nothing happens until they say yes. If the restaurant cancels later, SeatAll tells the group and offers another table |
| **Finds things to do** | Concerts, comedy, festivals and free events from five sources, with a match score from the group's availability |
| **Starts from a feeling** | Pick a few photos on a mood board and SeatAll writes the request for you |
| **Remembers** | "I hate sushi" goes on your profile; it learns habits like "this group goes out on Fridays" |

<p align="center">
  <img src="docs/images/screenshot-events.png" width="200" alt="Events with a match score">
  <img src="docs/images/screenshot-mood-board.png" width="200" alt="A mood board">
  <img src="docs/images/screenshot-booking-confirm.png" width="200" alt="The booking confirmation">
</p>

An example, as it plays out:

```text
Maya:     @SeatAll dinner for the three of us next Saturday at 7, Italian near River North
SeatAll:  [three cards: places with a table near 7 PM, each with a match score and a Vote button]
Sam:      [taps I'm in, votes for the first place]
Priya:    Can't make Saturday, can we do Sunday?        ← becomes a suggestion for the organizer
Maya:     @SeatAll book the top pick
SeatAll:  I'll book <venue>, Sat 7:00 PM, 3 people. One person hasn't answered. Reply yes to confirm.
Maya:     perfect, let's do it
SeatAll:  Booked. Confirmation code <code>.
```

### Who can do what

| Role | What they can do |
|---|---|
| Member | Chat, answer a plan, vote, suggest a change, share when they're free, add friends, join groups |
| Group admin | Everything a member can, plus creating the group from their friends. One per group |
| Plan organizer | Everything a member can, plus booking, cancelling, moving the plan and handing it over. One per plan, usually whoever started it. Only the organizer sees **Book** |

Votes are advice, not a rule. The organizer makes the call.

## Run it

You need Docker, Python 3.12, Node 22+ and the Google Cloud CLI.

```bash
gcloud auth application-default login   # for Gemini
make setup && make db-up && make migrate && make seed
make api        # http://localhost:8080
make booking    # http://localhost:8090
make web        # http://localhost:19006
```

Open the web app, pick a test person, and try `@SeatAll plan dinner for the three of us next Saturday at 7pm, Italian`. Open a second browser as someone else to see the group side. `make help` lists every command and `make test` runs the tests. Secrets live in `apps/api/.env`, which is not in git.

<details>
<summary>Something not working?</summary>

| Symptom | Fix |
|---|---|
| `docker: command not found` | Open Docker Desktop, or fix your PATH |
| Gemini says `DefaultCredentialsError` or `403 PermissionDenied` | Run `gcloud auth application-default login` with the Google account that has access to the project |
| `make web` warns about Node | The web app needs Node 22.13 or newer: `brew install node@22` |
| The web app shows old screens | Stop `make web`, start it again, hard-refresh the browser |
| New tables or screens missing after `git pull` | Run `make migrate` and restart `make api` |
| "The booking system didn't respond" | `make booking` isn't running, or `make migrate` hasn't been run |
| Event cards say "availability unknown" | Nobody in the plan has a calendar, entered times or usual times yet |
| Tests fail with "database not reachable" | Run `make db-up` |

</details>

## How it works

<p align="center"><img src="docs/diagrams/seatall-architecture.png" width="760" alt="SeatAll architecture"></p>

- **One agent.** A LangGraph ReAct agent on Gemini 2.5 Flash picks from deterministic tools for places, tables, votes and booking. No tool writes text with an LLM.
- **The database is the truth.** Everything lives in one Postgres with pgvector. The agent re-reads the plan from the tables on every step instead of trusting old chat, and every plan has its own memory thread.
- **Risky actions are guarded in code.** Booking, cancelling, rescheduling and handing a plan over each create a stored proposal. It runs only on a later message from the same person with identical details. The model cannot skip this step, and every reply is checked against the tools that actually ran.
- **Private by construction.** The group sees summaries ("one vegetarian, budget $$"), never whose. Calendars give free/busy only. What someone says about a friend applies to that plan and never changes the friend's profile.
- **Live group chat** through server-sent events on Postgres LISTEN/NOTIFY.
- **A demo booking provider** (`apps/fake_booking`) with its own schema stands in for a real reservation system.

### A plan's life

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> planning: people resolved, options found
    planning --> ready_to_book: answers and votes are in
    planning --> planning: suggestion accepted / time moved
    ready_to_book --> booked: organizer's clear yes + provider confirms
    booked --> planning: venue cancels (group told, another table offered)
    booked --> completed: outing happens
    planning --> cancelled: organizer cancels
    booked --> cancelled: organizer cancels (fee shown first)
    completed --> [*]
    cancelled --> [*]
```

> Let the model talk and choose the next step, and let code decide what is allowed.

### The confirmation gate

The agent can describe a booking, but it can't skip the yes. The first call only stores a proposal; the action runs on a later message.

```mermaid
sequenceDiagram
    actor O as Organizer
    participant A as Agent (Gemini)
    participant G as Gate (code)
    participant B as Booking service
    O->>A: "book the top pick"
    A->>G: propose booking
    G-->>O: summary: venue, time, party, cancellation fee
    Note over G: stored as a pending action, expires if unused
    O->>G: "perfect, let's do it"
    Note over G: same person, same details, still fresh, clear yes
    G->>B: book (once)
    B-->>G: confirmation code
    G-->>O: Booked
```

### Jev: the quick decisions

A chat app needs many small judgements: *is this message for SeatAll? is "perfect, the 7pm one" really a yes? is this dinner or bowling?* Asking the big model each time is slow and hard to threshold. For these we use **Jev**, a hosted classifier that answers with a probability, so each use has a tuned threshold. Jev only decides; it never writes what SeatAll says, and the app falls back to plain rules without it.

| Decision | Question | Threshold |
|---|---|---|
| Speak gate | Is this untagged message asking for something only SeatAll would give? | 0.6 |
| Outing routing | What kind of outing, in or out, what occasion? It trims the prompt and the tools to fit | 0.6 / 0.85 |
| Yes check | Is this reply a go-ahead for exactly the summary they were shown? | 0.85 |
| Plan offer | Are friends agreeing to go out? SeatAll offers once to start a plan | 0.7 |

### Events and mood boards

Events have their own service, so a flaky source can never slow down a chat. Five sources (SeatGeek, Choose Chicago, Grok on X, Luma, Muse) land in one table each, then merge into a single deduplicated table with a vector per event. The agent reads it through a read-only role as one more tool. A mood board turns 5 to 12 photos (from 51 bundled pictures) into vibe words like *romantic* or *cozy*, then types a normal request into the chat you pick. Nothing is sent until you send it. A separate moonshot experiment, [`apps/moonshot_mood_board`](apps/moonshot_mood_board/README.md), ranks venues by ambiance from their photos; it isn't wired into the app yet. See [`docs/events/`](docs/events/README.md) and [the full report](docs/PROJECT_REPORT.md#11-mood-boards).

## What was hard

- **Keeping the agent honest about money and other people.** A chat model will happily say "booked!" because that is what the conversation wants. So the dangerous actions are guarded in code, not in the prompt.
- **One memory per plan.** A chat can hold several plans, and one memory for the whole chat mixes them up. Each plan gets its own thread, with facts re-read from the database.
- **Two clocks.** "Tomorrow" is the user's calendar; "7pm" is the restaurant's clock. The server owns both and the model can't override either.
- **When the restaurant cancels.** The booking service is a separate system, so SeatAll notices the cancellation, puts the plan back to planning, tells the group and offers another table.
- **The same event from three places.** A show can appear on SeatGeek, Choose Chicago and an X post with different titles and times. Matching on day, place and title merges them, but two listings from one source never merge, so a matinee stays a matinee.

## Results

| Check | Result |
|---|---|
| Outing routing (what / where / occasion), 126 cases × 3 runs | 99–100% correct, median 89 ms |
| Agent scenarios (booking, votes, RSVPs, cancellations) | 63 of 63 pass with routing on |
| "Yes" check before booking, 63 replies × 3 runs | no false yes, no missed yes |
| Speak gate, 14 live messages | friends chatting ≤ 0.37, requests to SeatAll ≥ 0.70 |
| Mood-board ambiance ranking (moonshot), 40 venues × 5 boards, 4 raters | mean Spearman **0.74**, against **0.68** agreement between the raters themselves |

**What this supports:** the confirmation gate prevented every unconfirmed booking in the tested scenarios, and a small classifier can route outings fast enough to shape the prompt without noticeable delay. **What it doesn't yet:** that SeatAll saves real groups planning time, or that ambiance scores improve recommendations inside the app. It hasn't been tried by people outside the team or with a real reservation provider.

The method and the full list of what isn't measured are in [`docs/PROJECT_REPORT.md`](docs/PROJECT_REPORT.md). A written acceptance plan ([`docs/QA_TEST_PLAN.md`](docs/QA_TEST_PLAN.md)) covers the happy path and the awkward cases.

## Built with

| | |
|---|---|
| Agent | LangGraph ReAct agent, Gemini 2.5 Flash on Vertex AI, [Jev](#jev-the-quick-decisions) for quick classifications |
| Backend | FastAPI, SQLAlchemy and Alembic, server-sent events |
| Data | PostgreSQL 16 with pgvector: plans, memory, agent checkpoints, events, bookings (separate schemas) |
| App | Expo (React Native), shipped as a web app |
| Services | Google Places, National Weather Service, Google Calendar (free/busy), Unsplash pictures |
| Quality | pytest against a real database, scripted agent scenarios, Playwright browser tests |

## Status and what's next

- [x] Chat, planning, voting and booking against the demo provider
- [x] Events from five sources, mood boards, per-plan memory
- [x] Guarded actions, classifiers, evaluation sets
- [ ] Real sign-in (email and Google; for now you pick a test person)
- [ ] Deploy the database and services to Google Cloud
- [ ] A real reservation provider in place of the demo one
- [ ] Try it with groups outside the team

## Where things are

| Folder | What's in it |
|---|---|
| `apps/api` | FastAPI backend, the agent, memory, evaluation sets |
| `apps/mobile` | The app (Expo, shipped as a web app) |
| `apps/fake_booking` | The demo booking service |
| `apps/events` | Pulls events from five sources into one table |
| `apps/moonshot_mood_board` | Experiment: ranking venues by ambiance from photos |
| `docs/` | [Index](docs/README.md) · [architecture](docs/ARCHITECTURE.md) · [data model](docs/DATA_MODEL.md) · [memory and privacy](docs/MEMORY.md) · [agent design](docs/AGENT_DESIGN.md) · [rollout plan](docs/ROLLOUT_PLAN.md) · [test plan](docs/QA_TEST_PLAN.md) |

## FAQ

<details>
<summary>Does it book real restaurants?</summary>
Not yet. It books through a demo provider with the same shape as a real one, so the whole flow, cancellation fees included, works end to end.
</details>

<details>
<summary>Can it book without anyone saying yes?</summary>
No. Booking, cancelling, rescheduling and handing a plan over each need a clear yes from the right person in their own next message. That rule lives in code, not in the prompt.
</details>

<details>
<summary>Who can see my preferences?</summary>
The group sees only summaries like "one vegetarian, budget $$", never who. You can see what SeatAll remembers about you and delete it.
</details>

<details>
<summary>What if Jev or Gemini is down?</summary>
Without Jev, plain rules take over (it answers when tagged, and "yes" must be a plain yes). Without Gemini the agent can't plan: you get "Sorry, I couldn't finish that" and nothing risky happens.
</details>

## Contributing

Plan before code, in small steps. Tests pass first, then review. Commits follow [Conventional Commits](https://www.conventionalcommits.org/) with a scope (`feat(api): ...`), and docs are updated in the same commit as the change. The working agreement is in [`docs/ROLLOUT_PLAN.md`](docs/ROLLOUT_PLAN.md).

## Your data

- **The group sees summaries, never one person's details.** SeatAll says "one vegetarian, budget $$", not who.
- **Your profile changes only when you say so.** Something clear and lasting ("I'm vegetarian") is saved; something vague becomes a "Save to profile?" suggestion you accept or dismiss.
- **Calendars:** free/busy only, never titles; busy times are not stored; the token is encrypted. You choose which calendars count and can disconnect any time.
- **You can see what SeatAll remembers about you and delete its notes.**
- **Sources:** Google Places data and photos are fetched live and shown with attribution. Events link back to their own pages, and SeatAll never buys tickets. Mood pictures are from Unsplash.

---

<p align="center"><sub>Built at the University of Chicago with LangGraph, Gemini on Vertex AI, Jev by TypeSafe AI, FastAPI, Expo and PostgreSQL.</sub></p>
