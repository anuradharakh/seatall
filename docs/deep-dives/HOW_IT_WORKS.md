# How SeatAll works: the product

[← Back to the README](../../README.md)

The whole experience, from the first message in a group chat to a booked table, with screenshots of every screen.

## Overview

1. **Chat in a group.** Friends talk as they normally would. Mention **@SeatAll** when you want help ("find us an Italian place next Saturday at 7").
2. **SeatAll plans.** It works out who is coming, remembers what each person likes and can't eat, checks when everyone is free, and finds real restaurants (Google Places), checked for an open table, ranked by how well they fit the whole group, with the reasons.
3. **Everyone answers.** People say they're in or can't make it. "Can't make it, can we do Sunday?" counts as a suggestion for the organizer to decide on, not a no.
4. **The group votes.** One vote each, and you can change it. Most votes is highlighted.
5. **The organizer books.** Only the plan's organizer sees **Book**. It shows exactly what will be booked (venue, day, time, party size) and any cancellation fee, and one more click confirms. If the restaurant cancels later, SeatAll tells the group and offers another table.
6. **SeatAll remembers.** "I hate sushi" goes on your profile. Once a plan is done it learns habits, like "this group usually goes out on Fridays".

A request can be as loose as "somewhere cozy for a date night", or as specific as "vegetarian-friendly, under $$$, near the Loop". Each place gets a match score for the whole group, and SeatAll says what the score is based on. It can also find things to do (concerts, comedy, festivals, free events, meetups); see [Events](EVENTS.md). And if you can't put the evening into words, pick a few pictures on a [mood board](MOOD_BOARDS.md).

The repository contains two things:

- **The application:** a web app (Expo), a FastAPI backend with the LangGraph agent, a demo booking provider, and an events service, all on one Postgres database with separate schemas.
- **The research and evaluation work:** labelled evaluation sets and scripts for the agent's classifiers, scripted agent scenarios, and the *Mood Board* moonshot that ranks venues by ambiance from photos.

### Who can do what

| Role | What they can do |
|---|---|
| Member | Chat, answer a plan, vote, suggest a change, say when they're free, add friends, join groups, connect a calendar |
| Group admin | Everything a member can, plus creating the group from their friends. One admin per group |
| Plan organizer | Everything a member can, plus booking, cancelling, moving the plan, editing its details and handing it to someone else. One per plan, usually whoever started it. Only the organizer sees **Book** |

Votes are advice, not a rule. The organizer makes the call.

### How SeatAll behaves

- **When it answers.** In your own chat with it, on every message. In a group or plan chat, when a message contains `@SeatAll`, when you answer a question it just asked you ("What's your phone number?", within 10 minutes), or when a message is plainly asking for something only SeatAll would give ("so what are our options?") even without the tag. That last check is made by [Jev](AGENT.md#jev-the-small-fast-decisions); "ok", "lol" or an emoji never makes it speak. It reads what people said in between (up to 15 messages) as background.
- **When it speaks first.** Rarely, and never more than the rules allow: if friends agree on an outing in the group chat without tagging it ("let's go bowling Saturday!") and nothing is planned yet, it offers once to start a plan (at most once a week per chat). It also sends event-driven nudges, like a reminder before a plan starts or a weather warning.
- **What it knows.** Who is speaking, the plan as it is stored right now (people, answers, options, votes, booking), and its recent conversation about that plan. Each plan has its own memory, so two plans in one chat don't get mixed up.
- **What it won't do without you.** Book, cancel, reschedule or hand over a plan unless the organizer says a clear yes in their next message, or clicks the button after reading the summary. It never says something is booked until the booking system confirms it.
- **When it fails.** You get "Sorry, I couldn't finish that." and nothing risky has happened.

---
---

## Features

- **Group chat** with live messages, friends, and groups with an admin: add members, hand on the role, leave. A group can say how often it usually meets, and SeatAll notices when it goes quiet.
- **Planning with `@SeatAll`:** who's coming, everyone's preferences, restaurant search and ranking, and tables checked before a place is shown.
- **Answers and votes:** "I'm in", "can't make it", suggesting a change, voting, a reminder to vote, rescheduling, handing a plan over, cancelling.
- **Finding a time** from connected calendars (free or busy only), times people type in, or their usual times.
- **Booking** with a summary and an explicit confirmation, cancellation fees shown first. The repo includes a demo booking provider; if a venue cancels, SeatAll tells the group and offers another table.
- **Events** from five sources, shown as cards with a match score from the group's availability. Pick one and it becomes a plan option the group can vote on. Events link out to the event's own page. Home also shows events picked for each of your groups.
- **Mood boards:** pick pictures from the Inspiration Gallery and SeatAll turns them into a request for places, for you or a group.
- **Outing routing:** SeatAll first works out what kind of outing a message is about (dinner, a bar, a show, bowling, a potluck at home) and whether there is an occasion (a birthday, a date night), and plans accordingly.
- **Weather:** a forecast from the National Weather Service, brought up only when there's a risk and the place is exposed (a patio, a rooftop, a park).
- **Nudges:** the agent speaks up when the group should hear something (everyone voted, a tie, the start is close, rain).
- **Memory** of preferences, group habits and learned tastes.
- **Add to calendar:** a booked plan gives you a link and an `.ics` file.

---
---

## The application

<img src="../images/screenshot-group-chat.png" width="300" align="left" alt="Group chat with @SeatAll">

**Group chat.** Friends chat live; mentioning `@SeatAll` (or a plain request the speak gate catches) starts or continues a plan, and venue cards with a Vote button appear inline.

<br clear="all">

<img src="../images/screenshot-plan-detail.png" width="300" align="left" alt="Plan detail screen">

**Plan detail.** Who is coming, answers ("Are you in?" card, "Your answer · Change"), options with votes, the time, Suggest a change, and for the organizer **Book**, **Cancel booking** and Change the time.

<br clear="all">

<img src="../images/screenshot-booking-confirm.png" width="300" align="left" alt="Booking confirmation summary">

**Booking confirmation.** The organizer sees exactly what will be booked and any fee before the booking runs.

<br clear="all">

<img src="../images/screenshot-home.png" width="300" align="left" alt="Home screen">

**Home.** Upcoming plans, invitations that need an answer, events picked for your groups, and "SeatAll noticed" when a group has gone quiet.

<br clear="all">

<img src="../images/screenshot-my-plans.png" width="300" align="left" alt="My Plans tab">

**My Plans.** Invitations (Accept / Decline), upcoming plans, drafts and plans you can't make.

<br clear="all">

<img src="../images/screenshot-events.png" width="300" align="left" alt="Event cards">

**Events.** Cards with date, venue, price, source and a % match from the group's availability; **Get tickets** links out.

<br clear="all">

<img src="../images/screenshot-mood-board.png" width="300" align="left" alt="Mood board">

**Mood boards.** Pick 5 to 12 pictures, add a few words, choose who's coming, and the request is typed in for you.

<br clear="all">

<img src="../images/screenshot-onboarding.png" width="300" align="left" alt="Onboarding and profile">

**Onboarding and profile.** Dietary needs, cuisines, activities you love, budget, usual times, "prefer not to say" for any field, calendar connection, and a view of what SeatAll remembers (with delete).

<br clear="all">

<img src="../images/screenshot-friends-groups.png" width="300" align="left" alt="Friends and groups">

**Friends and groups.** Add friends by handle, create groups, set the group's usual rhythm, hand on the admin role.

<br clear="all">

---
## Example conversation

*An illustration of the flow, not a recorded transcript.*

### Start a plan

```text
Anu:     @SeatAll dinner for the three of us next Saturday at 7, somewhere Italian in River North
SeatAll: [venue cards: three places with a table near 7 PM, each with a match score and a Vote button]
```

SeatAll resolves the group, merges preferences in aggregate, checks availability, and scouts venues that can actually seat three.

### Vote and answer

```text
Beste:   [taps I'm in, votes for the first place]
Minhae:  Can't make it Saturday, can we do Sunday?
```

Minhae's message becomes a suggestion for the organizer, not a decline.

### Book with confirmation

```text
Anu:     @SeatAll book the top pick
SeatAll: Here's what I'll book: <venue>, Sat 7:00 PM, 3 people. Heads up: 1 person hasn't answered. Reply yes to confirm.
Anu:     perfect, let's do it
SeatAll: Booked. Confirmation code <code>.
```

The first message only creates a proposal. The booking runs on Anu's next message, after the plain-yes rules (or Jev) accept it.

### A non-organizer tries to book

```text
Beste:   @SeatAll book it
SeatAll: [refuses: only the organizer can book this plan]
```

The refusal comes from code in `book_reservation`, not from the prompt.

