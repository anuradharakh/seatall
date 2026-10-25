# Agent design audit (2026-10-24)

Why: we kept fixing one scenario at a time, and the next case broke the same way somewhere else. This audit checks every
tool, the plan block and the prompt against six design rules, so problems are found before scenarios find them.
Read-only review of `apps/api/app/agents/tools.py` (25 tools), `plan_context.py`, `plan_status.py`, `runner.py`, the
memory and availability code, and every prompt file. About 150 findings; the most serious were checked by hand against
the code.

## The six rules

1. **True and named for what it is.** Every field, status and message a tool returns is true, and says how certain it is.
2. **Code decides what can be decided.** Dates, who, whether something was said, the next step, food or home, a "yes":
   code works them out; the model chooses the words and makes judgement calls.
3. **One request, one tool; one job per tool**, with a name that says the job.
4. **The model gets only what it needs, at group level.** Personal facts never reach it unless an action needs them, so
   a "don't say it" prompt line is only ever a backstop.
5. **Facts and the next step, never "tell them / say X"** in a tool's answer.
6. **A short, structured prompt.** What SeatAll is, a few hard rules, how the tools fit together, strategy. No line per
   scenario, nothing said twice, nothing that contradicts a tool.

## High-severity findings (checked against the code)

| # | Rule | Where | What is wrong |
|---|---|---|---|
| H1 | 1 | `booking_flow.cancel_booking` (sets `plan.status = "cancelled"`) | Cancelling **only the booking** cancels **the whole plan**: votes, RSVPs and the plan are lost, and the next search starts a new plan. `cancel_plan`'s own docstring says to use `cancel_booking` for "just a booking" |
| H2 | 1 | `check_table_availability`, `book_reservation` (no `takes_tables` check) | A bowling alley or museum that became an option (via `search_places` + `rank_venues`) gets the demo's dinner seatings reported as tables, and **can actually be booked** |
| H3 | 2 | `update_plan_details`, `decide_suggestion` (`if not confirmed:`) | The only confirmation is a flag the model sets; accepting a suggested time reschedules and resets everyone's RSVPs without the code checking the organizer's yes (book, cancel, reschedule, hand-off already use the code gate) |
| H4 | 2 | `resolve_participants` `confirm_invite` | Inviting someone into a plan and its chat is confirmed by a model-set flag, not the person's words |
| H5 | 1/5 | `runner.py:260` `reply = last_tool_message or "Got it."` | When the model ends with no words, the tool's message becomes the user's reply, including instructions meant for the model ("Read this back to the organizer and ask them to confirm.", "Show the person this summary … Do not try again in this turn") |
| H6 | 4 | `resolve_participants` `travel` | Each named person's home area, travel limit and transport reach the model; "where they live" is something people can decline to share |
| H7 | 4 | `recall_memory` | Memory notes about individual people are passed on word for word ("someone in the plan" names the person in a two-person plan) |
| H8 | 1 | `check_availability` `common_free_windows`, proposals' `"free"` | Still named "free" when built only from usual times (the cause of "you and Minhae are free" in 4 of 10 runs) |
| H9 | 5 | `book_reservation` proposal | The likely cause of the "issue with the option ID" failure: at the yes, the model must rebuild the booking details from memory (the history is trimmed to 24 messages and the plan block lists at most 8 options); the code already stores the pending proposal |
| H10 | 1 | `cancel_plan` with a booking | The organizer confirms "This also cancels its booking" without seeing the fee; and if the model leaves out `with_booking`, they confirm, get an error, and confirm again |
| H11 | 1 | prompts: `restaurants.md:7` vs `tools.md` / `tables.md:6` | Contradiction: restaurants.md says search then rank for suggestions, the others say use the scout |
| H12 | 1 | prompts: `general.md:32` vs `tools.md:17` | Contradiction: "ask for their explicit yes before calling those tools" adds a second confirmation round before the code gate's |

## All findings, by pattern

**Pattern 1: data that isn't true or is named misleadingly (Rule 1)**
- `common_free_windows` / `free` from usual times (H8); the "Found common free times" note; `based_on: "calendars"` also
  for entered times.
- `search_places` returns Google's `open_now` (at search time) and `reservable` (not a checked table).
- `scout_venues` `status: "ok"` when every venue is "other times"; a bar request searches "restaurants".
- `check_table_availability`: `closed` (the provider can't tell full from closed), `slot_full` (also when no seating
  exists at that time), echoes the asked time instead of the real slot.
- `check_weather`: an unknown `option_id` quietly gives downtown's forecast; real 0% rain / 0 mph wind are dropped.
- `get_plan_status` `blockers` lists things that don't block booking (votes, RSVPs, suggestions); `invited` counts the
  organizer and decliners.
- `switch_plan` returns a raw UTC time; the plan block's "the group's pick" with 1 vote of 5 forbids asking.
- `resolve_participants`: a solo plan returns `resolved: false`; its docstring still says data_gaps name "who".
- Runner step texts ("Checked everyone's calendars", "Checking booking details", "Checking the cancellation policy")
  shown even on refusals or errors.
- Prompt lines describing tools that changed: `switch_plan` missing from tools.md; restaurants.md "Closer to me" points
  at the scout in "search" mode where it isn't bound; celebrations.md "use what resolve_participants returned for
  them" (it returns only combined needs); food_drinks.md leaves out the scout; location `source` values listed wrong.

**Pattern 2: the model decides what code could (Rule 2)**
- Model-set confirmations: `update_plan_details`, `decide_suggestion` (H3), `confirm_invite` (H4), `cancel_plan`'s
  `with_booking` (H10); dead `confirmed` / `accept_cancellation_policy` parameters on reschedule, hand-off, cancel
  and booking that do nothing but still invite the model to set them.
- `set_plan_time` checks that a time was said, but saves whatever time the model passes; `suggest_change` has no such
  check and announces any time; neither rejects past times up front.
- `set_plan_budget` asks the model to do "one step cheaper" arithmetic the code already has (`step_budget`); the plan
  block's Budget line has no tier to step from.
- `rank_venues` / `scout_venues` ignore the plan's saved budget, cuisines and avoid unless the model copies them.
- `remember_preference` `kind="permanent"` writes straight to someone's profile on the model's word.
- `check_availability` needs `member_ids` copied from `resolve_participants`; `offer_availability` can't take
  "Sunday afternoon" (start = end).
- "Ask dietary once", "never show ids", "never claim an action no tool did" are prompt-only but checkable in code.
- prompt.py's "CAUTION … confirm the explicit date" contradicts "the server works out the date".

**Pattern 3: overlapping tools and two-step sequences (Rule 3)**
- Budget can be set by three tools (`remember_preference`, `set_plan_budget`, `update_plan_details`).
- The time by three (`set_plan_time`, `reschedule_plan`, `suggest_change`), chosen by facts the code knows.
- A named or non-restaurant place needs `search_places` then `rank_venues` (only rank creates option ids), then maybe
  `recommend_place`; `recommend_place` / `suggest_change(venue)` / `cast_my_vote` overlap.
- `check_table_availability` before `book_reservation` is a forced extra step (booking re-checks anyway) that ends in two
  confirmations.
- `recall_memory` "once after resolve_participants" is a fixed sequence.

**Pattern 4: personal data handed to the model (Rule 4)**
- `travel` (H6), memory notes (H7), `confirm_inferred` names who has which guessed preference, six per-person source
  lists in `check_availability`, budget min/max in a two-person plan, `people_lean` counts in small plans,
  `remember_preference` saying a named person "already told me their own preference", booking warnings naming who
  hasn't answered (posted into group chats), the plan block listing every member's name.
- Privacy rules duplicated in editable strategy files (hangouts.md, celebrations.md, general.md) where the prompt
  optimizer could weaken them.

**Pattern 5: "tell them" instructions and missing next steps (Rule 5)**
- `suggest_change` "Tell the speaker that.", `update_plan_details` "Read this back to the organizer…", confirmations'
  "Show the person this summary … Do not try again", `check_with_note` "ask them, in a few words…", scout and weather
  "say so plainly / say why", `remember_preference` ready-to-send sentences ("I'll keep theirs.").
- Results with no next step: `offer_availability`, `reschedule_plan`, `decide_suggestion`, `set_my_rsvp`,
  `hand_off_plan`, `switch_plan`, `get_plan_status`; the plan block once places exist (pending RSVPs, missing votes, ties).
- Prompt lines that make the model stop: tables.md "available → tell them it's open, then book once they confirm",
  rules.md "confirm_inferred: confirm before relying on them", general.md "group_note: confirm before planning".

**Pattern 6: prompt structure (Rule 6)**
- Visible words: identity 181, rules 733, tools 593, general 1000, restaurants 260, tables 560, food_drinks 160,
  things_to_do 212, hangouts 165, celebrations 214: about 3,300 static (4,100 with every outing file), plus about 3,000
  words of tool docstrings, which **tools.md largely repeats and has drifted from**.
- Duplicates: "a statement belongs to the speaker" twice in rules.md; the bring-list text three times; "estimates: say
  usually" four times; "never invent" five times across files; the booking handshake in tables.md and the docstring.
- Hard rules in editable strategy files (the booking handshake), strategy in the frozen rules file (data_gaps details).
- Rare cases and UI-button special cases in the prompt (invite keep/refresh, archived group, holidays, "Cheaper option",
  "Closer to me", "Why this pick?"); step numbers split across three files that routing levels then remove.
- Long rule-list docstrings: `resolve_participants` (11 parameters), `scout_venues` (17 lines), `book_reservation`
  (20 lines), `remember_preference` (a dietary taxonomy code could enforce).

## Proposed fix batches (order)

1. **Safety and truth (H1, H2, H3, H4, H5, H9, H10):** cancel_booking keeps the plan; table checks and booking refuse
   non-restaurants; every confirmation through the code gate (and the dead flags removed); a confirmed booking carries
   out the stored proposal; the runner never sends a tool's model-facing message to the user.
2. **Privacy by construction (H6, H7, pattern 4):** only group-level facts leave the tools; then delete the prompt-only
   privacy backstops from strategy files.
3. **Honest names (H8, pattern 1):** rename fields and statuses to what they are; every result says its certainty.
4. **One job per tool (pattern 3):** one time tool (code routes save / reschedule / suggest), one budget tool, places
   saved as options by the search itself, booking without the forced extra check.
5. **Facts and next steps (pattern 5):** results return a code-derived `next_step`, never "tell them".
6. **The prompt (pattern 6):** restructure along the six rules, with tools.md as a one-line-per-tool map; measured with
   the full scenario run before and after.

Each batch: tests for the rule, then the full 21-scenario run once, off and on.
