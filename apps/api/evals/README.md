# Evals (S24c)

Two kinds of checks for the agent. Both use **checkable expectations only**, never exact wording.

## Routing set: `routing_cases.jsonl` → `make eval-routing`

One labelled message per line: what SeatAll should understand (What / Where / Occasion, from
`app/registry/outings.yaml`). A list means any of those answers is right. Runs through real Jev (needs `JEV_API`);
see `scripts/eval_routing.py`. `--blind file.csv` exports the messages without answers for a teammate to label.

## Yes set: `yes_cases.jsonl` → `make eval-yes`

One labelled reply per line: the confirmation summary SeatAll showed, the person's reply, and whether it is a yes to
exactly that (cases tagged `held_out` were written after the Jev question, to check it isn't tuned to the set).
Reports each reply's path (rules / hard no / Jev's probability) and the false yeses and missed yeses per threshold;
see `scripts/eval_yes.py`. Needs `JEV_API`.

## Agent scenarios: `scenarios/*.yaml` → `make eval-validate`

One short chat per file, named after its `id`. `make eval-validate` checks every file without Gemini, Jev or a
database (it runs in the test suite too). `make eval-scenarios` plays them through the real agent (real Gemini, the
test database; Jev answers are recorded): `ONLY=ids/tags`, `REPEATS=n`, `ROUTING=off|shadow|on`. 67 scenarios
(2026-11-16; tags `robustness` and `adaptability` mark the 18 added for typos, other languages, tricks,
failures at the worst moment, mid-plan changes, memory across plans and a long chat). Group messages go through `app/chat/dispatch.py`, the same function the chat API calls, so the plan
offer's yes and "Plan it again" are played for real.

Days in messages can be placeholders the runner fills from the day it runs, so a scenario tests the same thing on
any date: `{weekday_ahead}` (tomorrow's weekday; skipped on Sundays), `{plan_weekday}` (the setup plan's weekday) and
`{other_weekday}` (the day after it, a day the plan isn't on). Reply checks may use them too.

```yaml
id: non_organizer_cannot_book          # = the file name
title: A non-organizer's "book it" is refused
source: S24 brief, corrected case 3    # where the case comes from
chat: group                            # group | private
group: seatall_team                    # a seed group key (group chats only)
tags: [booking, guard]
known_failure: "..."                   # optional: why it fails today (a bug not fixed yet)
setup:                                 # all optional
  plan:                                # a plan that exists before the chat; dates are relative, so it never expires
    organizer: anu
    participants: [anu, beste]
    days_ahead: 4                      # from the day the scenario runs; below 0: a past plan
    time: "19:00"                      # Chicago time; null = no time yet
    status: planning                   # draft | planning | ready_to_book | booked | completed | cancelled
    budget_tier: 2
    area: West Loop
    options: [Alpha Bistro, Beta Grill]
    rsvps: {beste: accepted}           # pending | accepted | declined
    votes: {beste: Alpha Bistro}
    booking: {option: Alpha Bistro, status: confirmed}
  venues:                              # what the venue search returns, best first (default: the live search)
    - {name: Alpha Bistro, table: no_tables, outdoor_seating: true}   # table: open | no_tables | too_small
    - {name: Beta Grill}
  weather: {risk: rain, summary: Showers Likely, precip_chance: 70}   # a recorded forecast (never the live service)
  user_timezone: America/Los_Angeles   # where the sender's device is
  routing_mode: off                    # off | shadow | on
  search: ok                           # ok | empty | fails (Google Places)
  events:                              # what the stored events list holds (default: the local table)
    - {title: Indie Rock Night, category: music, days_ahead: 2, time: "20:00", venue: Empty Bottle, price: "$18"}  # time: null = all day
  events_list: stored                  # stored | empty | fails (instead of listing events)
  booking_service: up                  # up | down
  table: available                     # available | slot_full | closed: at the yes the table was just taken / the venue is closed
  model: ok                            # ok | fails_first: the first agent run's model call fails (the plain sorry, then the next works)
  jev:                                 # recorded answers: a scenario never depends on the live model
    gate: 0.1                          # the speak gate's probability that a message is meant for SeatAll
    routing: {what: activity_venue, where: out, occasion: none}
messages:
  - {from: anu, text: "lol same", gate: 0.05}      # gate: recorded answer for an untagged group message
  - {from: alberto, text: "let's go bowling!", gate: 0.1, offer: 0.9}   # offer: the plan offer's recorded answer (A4)
  # - {again: beste}                               # Beste taps Plan it again (needs a past plan: days_ahead below 0)
  - {from: beste, text: "@SeatAll book it"}
  - {trigger: scan, hours_before_start: 20}        # the nudge system runs, 20 hours before the plan starts
expect:                                # one or more checks
  - after: 2                           # after this message (default: the last one)
    tools_called: [book_reservation]
    tools_called_one_of: [scout_venues, rank_venues]  # at least one of them
    tools_not_called: [search_places]
    tool_args: {book_reservation: {party_size: 4}}    # a subset of the arguments
    reply_must_contain_one_of: [bowling, concert]    # at least one of them, case-insensitive
    reply_must_not_contain: [gluten-free, vegan]      # case-insensitive
    agent_silent: true
    nudges: {weather_risk: 1}                       # how many of each nudge the plan has had so far
    route: {what: bar, where: out, occasion: none}
    db:
      plan: {status: planning, start_local: "friday 20:00", timezone: America/Chicago, organizer: anu, exists: true, options: 2,
             option_names: [Beta Grill, Alpha Bistro],       # exactly these options, any order
             new_plan: true, booking_status: confirmed}      # not the setup plan; its newest booking
      setup_plan: {status: booked, booking_status: confirmed}   # the plan the chat started with, checked the same way
      rsvp: {beste: declined}
      votes: {beste: Alpha Bistro, anu: null}         # null = no vote; "any" = some option
      booking: {count: 0}                              # or {status: confirmed}
      profile_unchanged: [alberto]                     # their saved preferences don't change
      turn_downs: {minhae: 1, beste: 0}                # how many "why not" reasons are saved as theirs on this plan
      profile: {beste: {cuisines_dislike: sushi}}      # a field must contain this value
    note: why this matters
```

Unknown keys are errors, so a typo can't silently weaken a check. The validator also checks that the group, the
people (and that they are active members), the tools, the route labels, the states and the time zones exist.

## Events ranking: `events/` → `make eval-events`

Hard-negative pairs over a frozen snapshot of the events table: pairwise accuracy (is the right event above its look-alike?) and the top-3 leak rate (does an agreed-wrong event reach the top 3?), for five ranking variants. Offline after `ARGS=snapshot`; the pairs are reviewed by people. See `events/README.md`.
