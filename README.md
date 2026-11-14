<div align="center">

# SeatAll

### You bring the vibes. SeatAll plans the night.

**An AI planner that lives in your group chat and turns "we should hang out" into a booked table.**

[![UChicago capstone](https://img.shields.io/badge/UChicago-capstone%202026-800000)](#the-team)
[![Agentic AI](https://img.shields.io/badge/agentic%20AI-LangGraph%20ReAct-1C3C3C)](docs/deep-dives/AGENT.md)
[![Gemini](https://img.shields.io/badge/LLM-Gemini%202.5%20Flash-4285F4)](docs/deep-dives/AGENT.md#where-models-are-used-and-where-they-are-not)
[![Postgres](https://img.shields.io/badge/data-Postgres%20%2B%20pgvector-336791)](docs/deep-dives/SYSTEM.md)

[The problem](#the-problem) · [One dinner, start to finish](#one-dinner-start-to-finish) · [Under the hood](#under-the-hood) · [The moonshot](#the-moonshot-can-a-computer-see-cozy) · [Business case](#the-business-case) · [Go deeper](#go-deeper)

<br>

<img src="docs/images/screenshot-group-chat.png" width="250" alt="A group chat where friends ask @SeatAll to plan dinner">&nbsp;&nbsp;
<img src="docs/images/restaurant-cards.png" width="250" alt="SeatAll's ranked restaurant cards, each with an open table and a match score">&nbsp;&nbsp;
<img src="docs/images/screenshot-booking-confirm.png" width="250" alt="The organizer confirms exactly what will be booked">

</div>

---

## The problem

Everyone has been in this group chat:

> **Maya:** we should do dinner this week!\
> **Sam:** yes!! when?\
> **Jen:** I can't do Thursday. also I'm vegetarian now\
> **Leo:** somewhere not too far from the Loop pls\
> *...two days and a lot of messages later...*\
> **Maya:** ok I guess I'll just call somewhere

Planning for a group is a **coordination problem**, not a search problem. Every extra friend adds a schedule, a diet, a budget and a neighbourhood, and restaurant apps are built for one person choosing for themselves. The thinking gets shared, the chore lands on one person, and a lot of plans quietly die in the chat.

**SeatAll is the friend who actually does the planning.** It sits in the conversation, knows who's coming and what they need, does the legwork, and never books anything nobody agreed to.

---

## One dinner, start to finish

*A story built entirely from features that work in the app today.*

<table>
<tr>
<td width="58%" valign="top">

### 1. Nobody tags the bot. It notices anyway.

Maya writes *"let's finally do that Italian place thing on Saturday?"* and Sam replies *"I'm in."* Nobody mentions SeatAll, but a small, fast classifier picks up that friends are agreeing on an outing. SeatAll offers, once: *"Want me to start a plan for Italian on Saturday? Just say yes."*

It doesn't butt into every conversation. "lol" and "ok" never wake it up, and it makes that offer at most once a week.

</td>
<td width="42%" valign="top"><img src="docs/images/screenshot-group-chat.png" width="100%" alt="A SeatAll group chat"></td>
</tr>
<tr>
<td valign="top">

### 2. It does the homework nobody wants to do.

Maya says yes and becomes the organizer. SeatAll already knows Jen is vegetarian and Leo wants to stay near the Loop. It checks who's actually free (connected calendars share free or busy, nothing more), searches real restaurants, and **checks which ones have a table at 7 before showing them**, so the group never falls for a place that's full.

Three cards come back, each with a match score for the whole group and the reason under it. The group sees *"good for one vegetarian"*, never *"because Jen..."*.

</td>
<td valign="top"><img src="docs/images/restaurant-cards.png" width="100%" alt="Ranked restaurant cards with open tables"></td>
</tr>
<tr>
<td valign="top">

### 3. Everyone gets a say.

Each person taps *I'm in* and votes. Leo writes *"can't make Saturday, can we do Sunday?"*, and SeatAll treats it as a **suggestion for Maya to decide on**, not a no. When one friend still hasn't voted, Maya taps *Remind to vote*.

</td>
<td valign="top"><img src="docs/images/screenshot-plan-detail.png" width="100%" alt="Plan screen with answers, votes and options"></td>
</tr>
<tr>
<td valign="top">

### 4. Sam tries to book. SeatAll says no.

Sam gets impatient: *"@SeatAll just book it."* SeatAll refuses, because only the organizer can book. That isn't a polite line in a prompt the AI might ignore. **The rule is written into the booking code itself**, so no clever phrasing can get around it.

</td>
<td valign="top">

> **Sam:** @SeatAll just book it\
> **SeatAll:** Only Maya, the organizer, can book this plan.

</td>
</tr>
<tr>
<td valign="top">

### 5. "perfect, the 7pm one"

Maya asks SeatAll to book the winner. It doesn't book yet. It shows exactly what will happen: the restaurant, Saturday 7:00 PM, four people, any cancellation fee, and a heads-up that one friend hasn't answered. Maya replies *"perfect, the 7pm one."*

Is that a yes? A person knows it is, and so does SeatAll. But a *"hmm, maybe the 7pm one?"* would not book anything. The table is reserved and the confirmation code goes to the group.

</td>
<td valign="top"><img src="docs/images/screenshot-booking-confirm.png" width="100%" alt="Booking summary waiting for the organizer's yes"></td>
</tr>
<tr>
<td valign="top">

### 6. Thursday: the restaurant cancels.

Life happens. The restaurant drops the reservation on its side. SeatAll notices on its own, puts the plan back into planning, tells the group, and offers to find another table. Nobody has to find out at the door.

</td>
<td valign="top">

> **SeatAll:** Heads up: the restaurant cancelled Saturday's table. Want me to find another place with a table at 7:00 PM?

</td>
</tr>
<tr>
<td valign="top">

### 7. Three weeks later, SeatAll notices.

The group usually goes out every couple of weeks, and nothing has been planned. Home shows *"SeatAll noticed"* with events picked for this group's tastes (a comedy night, a free festival) and how many of them are free. One tap opens the group chat with the idea typed in, ready to send.

</td>
<td valign="top"><img src="docs/images/screenshot-home.png" width="100%" alt="Home screen with SeatAll noticed and picked events"></td>
</tr>
</table>

**And when nobody can put it into words?** Pick a few pictures on a mood board (candlelit tables, a rooftop at dusk, a loud jazz bar) and SeatAll turns them into a request like *"somewhere romantic and cozy, with live music."*

[See every screen and the full product tour](docs/deep-dives/HOW_IT_WORKS.md)

---

## Under the hood

<table>
<tr>
<td width="50%" valign="top">

### An AI you can trust with a booking
Chatbots love to say *"Booked!"* when nothing happened. In SeatAll the risky actions (book, cancel, reschedule, hand over a plan) are **guarded in code, not in the prompt**. The AI can only propose; the action runs when the right person says a clear yes. Every reply is also checked against what actually happened, so SeatAll can't claim something it didn't do.

[How the guardrails work](docs/deep-dives/AGENT.md#how-a-guarded-action-works)

</td>
<td width="50%" valign="top">

### Built for groups, private by design
The group sees *"one vegetarian, budget $$"*, never who. Calendars share free or busy and nothing else. What you say about a friend never changes their profile. You can see and delete everything SeatAll remembers about you.

[Privacy and memory](docs/deep-dives/PRIVACY.md)

</td>
</tr>
<tr>
<td width="50%" valign="top">

### One big brain, many quick instincts
One language model plans and talks. But a chat app needs dozens of tiny judgements: *is this message for SeatAll? is that a real yes? dinner or bowling?* Those go to small, fast classifiers, so the big model only does what needs a big model, and the agent gets only the tools that fit the outing.

[The agent and its tools](docs/deep-dives/AGENT.md)

</td>
<td width="50%" valign="top">

### More than restaurants
Concerts, comedy, festivals, free food and meetups, gathered from five sources into one list. The same show listed in three places becomes one event, and a rumour seen in a single post is labelled as such. Picking one makes it a plan option the group votes on, like any restaurant.

[Events](docs/deep-dives/EVENTS.md) · [Booking](docs/deep-dives/BOOKING.md) · [System architecture](docs/deep-dives/SYSTEM.md)

</td>
</tr>
</table>

---

## The moonshot: can a computer see "cozy"?

Search engines know a restaurant's cuisine and price. They don't know whether it *feels* romantic, loud or laid-back. So we asked a research question: **can AI judge a venue's ambiance just by looking at its photos?**

We had people rate 40 Chicago venues against five moods, then compared the AI's ranking with theirs. The result surprised us: on average, **the AI agreed with the people about as well as the people agreed with each other**.

<p align="center"><img src="docs/images/chart-mood-board.png" width="720" alt="Chart: the photo-based ambiance ranking matches or beats agreement between human raters on most moods"></p>

[How the moonshot works, and every result](docs/deep-dives/MOOD_BOARDS.md)

---

## The business case

**Who it's for.** Friend groups, roommates, teams and clubs who go out together, and above all **the one person who always ends up organizing**.

| Who | What SeatAll gives them |
|---|---|
| **The group** | A plan that fits everyone's diet, budget and schedule, decided fairly by a vote, without the endless thread |
| **The organizer** | The chore taken away: options with real tables, a clear winner, one confirmed booking |
| **Restaurants** | Larger parties that arrive with a confirmed booking, from a group that chose them on purpose |
| **Event organizers** | Discovery by groups looking for something to do that night, with a link straight to tickets |

**Why now.** Language models can finally follow a messy conversation between several people. What's been missing is trust: an assistant that never spends your money or speaks for your friends without asking. That trust layer is the heart of what we built.

**Where it could go** *(directions we see, not yet validated with users)*:
- **Booking commission** through a real reservation partner, replacing our demo provider.
- **Ticket referrals** from event cards, which today link to the event's own page.
- **Group insights for venues**, always aggregated and never personal: "groups of six want vegetarian options on Fridays".
- **Teams and clubs** with recurring outings that SeatAll notices are overdue.

**Honest status.** A working product, run locally, piloting in **Chicago**. Bookings go through a demo reservation service, so no real restaurant is booked yet, and cloud deployment is designed but not live. [Limitations, in full](docs/deep-dives/RESULTS.md#limitations)

---

## Go deeper

| Deep dive | What you'll find |
|---|---|
| [**The product**](docs/deep-dives/HOW_IT_WORKS.md) | Every screen, who can do what, how SeatAll behaves in a chat |
| [**The agent**](docs/deep-dives/AGENT.md) | One language model, 28 guarded tools, the confirmation gate, the fast classifiers |
| [**System architecture**](docs/deep-dives/SYSTEM.md) | Services, data flows, the database, repository layout |
| [**Booking**](docs/deep-dives/BOOKING.md) | A demo reservation platform with holds, double-booking protection and venue cancellations |
| [**Events**](docs/deep-dives/EVENTS.md) | Five sources, deduplication, trust levels, search by meaning |
| [**Mood boards**](docs/deep-dives/MOOD_BOARDS.md) | Pictures to requests, and the ambiance research moonshot |
| [**Privacy and memory**](docs/deep-dives/PRIVACY.md) | What SeatAll remembers, what the group sees, responsible data use |
| [**Research and results**](docs/deep-dives/RESULTS.md) | Research questions, how we tested, what we found, limitations |
| [**Getting started**](docs/GETTING_STARTED.md) | Run it yourself: setup, commands, configuration, troubleshooting |
| [**Engineering docs**](docs/README.md) | Data model, architecture decisions, memory design, QA and deployment plans |

**Built with** LangGraph, Gemini on Vertex AI, Jev (TypeSafe AI), FastAPI, Expo / React Native Web, PostgreSQL with pgvector, Google Places and the National Weather Service.

---

## The team

Built as a capstone project at the **University of Chicago**.

| | Focus |
|---|---|
| **Anuradha** | Data model, memory, backend platform, events service, deployment |
| **Beste Karnibat** | Agent behaviour and guardrails, outing routing, the web app's planning flows |
| **Alberto** | Booking service, event sources (Luma, Muse) |
| **Minhae** | Mood board research moonshot, mood board screens, testing |

Advisor: [ADVISOR NAME]

## License

[LICENSE: no license file is in the repository yet. Add one (for example MIT) and link it here.]
