# Plan: fixing the agent design audit (2026-10-24)

Goal: fix the audit's findings (`docs/AGENT_DESIGN_AUDIT.md`) **by mechanism, not by scenario**, so the same class of bug
can't come back in a tool we haven't looked at yet, and without creating new problems.

## No unnecessary restrictions

A fix must not add friction where nothing is at stake. Reviewed 2026-10-24, the plan only keeps restrictions that protect
money, other people's agreement, privacy or the truth:

- **A "yes" only where money or other people's agreement is affected:** booking, cancelling a booking or the plan,
  moving the time (including accepting someone's suggested time) and handing the plan over. Changing the title, party
  size or occasion needs no confirmation (the organizer just changes it).
- **Inviting someone the person named themselves happens at once**; SeatAll asks only when it would be guessing who.
- **Privacy removes only genuinely private profile data** (home areas, travel limits, usual times, guessed preferences,
  memory notes, one person's dietary needs or budget), never what everyone already sees in the app (who is in the
  plan, who hasn't answered).
- **The contract test on tool wording only catches "reply now and stop" instructions** ("Tell the person…", "Read this
  back…"), not every hint.
- **Limits in today's code that go:** availability only looked 7 days ahead (it now covers the plan's own date or the
  day asked about); party size was capped at 20 (the booking service has its own limit per venue); booking required a
  separate table check first.
- **Kept, because they are needed:** only the organizer moves the time, books or cancels; a booked plan is not moved
  without cancelling the booking; the plan is handed only to someone who accepted it; the organizer can't decline
  their own plan; a time is saved only from the person's own words, never in the past; tables only at restaurants and
  bars; an ambiguous "next Friday" is asked about.

## How we make sure the fixes are general and don't break things

1. **A baseline first.** Before any change: the full 21-scenario run, routing off and on, 3 repeats, on today's code.
   Every batch is compared with it. A scenario that gets worse stops the batch until its traces are understood.
2. **Rules enforced by tests that look at *every* tool**, not one scenario. Batch 0 adds "contract tests" that loop over
   all 25 tools and the prompt files, so a new tool or prompt line that breaks a rule fails the suite at once:
   - no tool takes a model-set `confirmed`-style flag (signature check);
   - every tool is in `tools.md`, and every tool name the prompt mentions exists;
   - no tool's messages tell the model to reply now and stop ("Tell the person…", "Read this back…", "Show the
     person this summary…"), checked over the message strings in the tool layer;
   - no tool result contains a personal field about a named person (home area, travel, usual times, per-person dietary
     or budget, memory note text), checked by wrapping every tool during the existing DB tests;
   - no prompt line is repeated across files.
   Tests that the current code fails are marked as known debt with the batch that fixes them, and each batch turns
   its own on.
3. **One mechanism per concern, in one place**, instead of per-tool patches:
   - one confirmation mechanism (the existing `confirmations.gate`) for every action that needs a "yes";
   - one filter at the tool boundary (`for_model`) for what personal data may leave a tool;
   - one result shape (status, facts, next step) for every tool;
   - one place that decides what the user reads (the model's reply, never a tool's text).
4. **Small commits, each with its tests**, docs updated in the same commit, frozen prompt files shown to you before
   they change, schema changes to Anu, booking changes to Alberto.
5. **New scenarios for each fixed behaviour**, written as outcomes (what the user sees and what the database holds),
   never as "tool X was called", so they stay valid when tools are reorganised.
6. **Anything that fails its measurement is reverted, not tuned.**

## Batch 0: baseline and contract tests (no behaviour change)

- Run the full comparison on today's code; keep its traces as the baseline.
- Add the contract tests above, with today's failures marked as known debt per batch.
- Give scenarios a safe date relative to the day they run (the "this Saturday evening" one failed tonight only
  because 7 PM had passed), so every run is comparable.

Risk: none for users. It only measures.

## Batch 1: safety and truth (audit H1–H5, H9, H10)

| Fix | How | Why it is general | What could break, and the safeguard |
|---|---|---|---|
| **Cancelling a booking keeps the plan** (H1) | `cancel_booking` puts the plan back to "planning", as a venue-side cancellation already does (`booking_sync`), keeping votes and RSVPs; only `cancel_plan` ends a plan | One meaning for "cancel the booking", the one the venue path already uses | The web Plan Detail screen and the nudges read the plan status: tests for both, and a scenario "cancel the booking, then book another option" |
| **Only restaurants and bars get tables** (H2) | `takes_tables` moves next to the booking code and is checked by **every** table path: the scout, `check_table_availability` and `book_reservation`, based on the option's saved place type | The rule lives where tables are checked, not in one tool that happens to search | Options saved before place types were stored have no type: they are treated as before (checked), like the scout already does |
| **A "yes" only where it matters, and always checked by the server** (H3, H4) | Accepting a suggested time goes through the existing gate as a reschedule; title, party size and occasion changes need no confirmation; inviting someone the person named happens at once (asked only when SeatAll would guess); the dead `confirmed` / `accept_cancellation_policy` / `with_booking` parameters are removed from all tools | One confirmation mechanism for what matters, none where nothing is at stake; the contract test stops a new model-set flag | No migration needed (the gate's existing "reschedule" kind covers an accepted time). Test_001 has decide-then-reschedule: accepting a suggested time becomes one confirmed action, not two |
| **A "yes" carries out what was proposed** (H9) | On the person's clear yes, the gate returns the **stored** proposal and the tool carries out exactly that; the model no longer has to repeat the details | Fixes every gated action at once (booking, cancel, reschedule, hand-off), and the likely cause of the option-ID failure | If the person's yes comes after a *different* proposal, only the latest one is pending (as today); a scenario confirms a booking 10+ messages after it was proposed |
| **Tool texts never become the user's reply** (H5) | When the model ends with no words, the runner asks it once more to reply, instead of sending the last tool's message | One rule in one place for what the user reads | One extra model call in a rare case; tests that a silent ending never shows a tool's text |
| **Cancelling a booked plan shows the fee first** (H10) | `cancel_plan` finds the booking itself and puts the venue and fee in the summary to confirm | Code knows whether there is a booking; the model no longer passes `with_booking` | Same summary path as `cancel_booking`, already tested |

## Batch 2: privacy by construction (H6, H7, pattern 4)

- **One filter at the tool boundary**, `for_model(result)`, applied to every tool by the same wrapper that registers
  them. It keeps what everyone already sees in the app (who's in the plan, who hasn't answered, who was invited, who to
  ask) and **removes genuinely private profile data**: home areas, travel limits and transport, usual times, who has
  which guessed preference, memory notes about a person, one person's dietary needs or budget.
- What the model still needs is given **at group level**, worked out in code: "the group's combined needs",
  "someone in the group can travel at most 20 minutes", counts per source instead of name lists.
- Memory notes: only group-level hints and the speaker's own notes; no note text about another named person.
- Small groups: a range or count that would give one person away (budget min/max with 2 people, "2 of 3 lean…") is
  replaced by a plain statement ("budgets differ").
- Then the duplicated "never say whose need it is" lines in the editable strategy files are removed: the one in
  `rules.md` stays as the backstop.

Why general: the data can't leak because it never reaches the model; the contract test checks every tool.
What could break: answers that relied on a personal detail (e.g. picking an area near people). Safeguard: the
group-level summary covers what the strategy uses (an area that suits everyone); the dietary-privacy scenarios and
a new "where people live is never mentioned" scenario.

## Batch 3: honest names (H8, pattern 1)

- Availability: fields named by their basis (`common_free_windows` only from calendars or entered times;
  `within_usual_times` otherwise; proposals count `free` and `fits_usual_times` separately); the wording-rule
  note then shrinks.
- Table statuses: `no_tables_that_day` (not "closed"), `no_table_at_time` (not "slot_full"), the real slot time;
  the scout's `only_other_times`.
- Plan status: `blocks_booking` vs `open_items`; `participants` instead of `invited`.
- Weather: an unknown option says so; 0% rain is kept. `switch_plan` gives a local time. Runner step texts follow
  the result's status. Google's `open_now` / `reservable` are dropped from search results.

Why general: names are what the model believes (every misnaming caused a misstatement). What could break: code that
reads these names. The nudges use `plan_status.blockers` internally, so the internal codes stay and only the model-facing
names change; the web API is checked for each field before renaming.

## Batch 4: one job per tool (pattern 3), and limits that go

- A changed date or time re-checks the places already on the plan (found while reviewing batch 3): today a place the
  group agreed on is only re-checked when the organizer books, so "no tables on Sunday" comes as a refused booking.
  When the plan's time moves and it has options but no booking, the tables are checked for the new time and the result
  says which places have none (facts, not a reply).
- Availability covers the plan's own date (or the day asked about), not only the next 7 days; party size has no upper
  cap of 20 (the booking service checks each venue's own limit).

- **The time:** one `set_plan_time` that the code routes: the organizer with no time saves it; the organizer with a
  time goes through the gate (today's `reschedule_plan`); anyone else creates a suggestion (today's `suggest_change`
  for a time). The model no longer chooses among three tools by facts the code knows.
- **The budget:** only `set_plan_budget`, taking "cheaper" / "pricier" or a tier (the code does the step);
  `update_plan_details` and `remember_preference` no longer set it.
- **Places:** `search_places` saves what it finds as plan options with `option_id`s, so a named place or a bowling
  alley is one call; `rank_venues` only re-ranks; booking no longer needs `check_table_availability` first.
- `recall_memory`'s group-level hints come with `resolve_participants`.

Why general: every overlap was a choice the model got wrong some of the time. What could break: the most, since tools
change. Safeguards: one tool per commit; the routing tool lists updated with it; scenarios use outcome checks; the full
comparison after each tool change, not only at the end.

## Batch 5: facts and the next step (pattern 5)

- Every tool returns the same shape: `status`, the facts, and a `next_step` worked out in code (the plan block's rule,
  reused), never a "tell them / say" sentence.
- The plan block's next step also covers the later stages: votes missing, a tie, pending RSVPs, open suggestions.

Why general: one result shape and one next-step rule, checked by the contract test.
What could break: replies that leaned on the old wording. Safeguard: the full comparison.

## Batch 6: the prompt (pattern 6)

- Found in batch 5: a reply claimed "I've updated your RSVP to declined" with no set_my_rsvp. The scenario runner's
  claims check (an action said to be done, with no tool that did it) runs on every live reply: when it fails, the agent
  gets one more call to do it or say it wasn't done. Code, not another prompt line.
- Found in batch 4a: for a potluck, dishes are matched to the group's needs, never to a person ("Anu: a gluten-free
  side" reads as her need even when it was a guess from the combined list).
- The structure the audit proposed: `identity.md` (what SeatAll is), `rules.md` (about 8 hard rules), `tools.md` (one
  line per tool, grouped by job, how they fit together), then the code sections (Today, This plan with its next step,
  The outing), then `strategy/` (the planning order deferring to the next step, places, booking, one file per outing
  type, no repeated lines).
- Lines that batches 1–5 make unnecessary are removed (privacy duplicates, call orders the code now handles, UI-button
  special cases, rare cases moved into tool results).
- You see the full new text of the frozen files before it is applied; the contract tests check names and duplicates.

Why last: the prompt describes the tools, so it should be written once the tools have their final shape.
What could break: everything a prompt line was quietly doing. Safeguard: before/after full comparison, and every
removed line listed with the batch that made it unnecessary.

## Batch 7: decide routing on or off (after batch 6)

Routing (Jev: What / Where / Occasion for each message) is on in dev and shadow by default. Batch 6 changes the prompt's
size in both modes, so the decision waits for it. Measured so far (batches 4b and 4c, 126 runs a mode): routing on
passed 125, off 123; Gemini input tokens about equal overall (on saves 20–27% for outings with no restaurant search,
costs up to 19% on restaurant flows). The scenarios replay recorded Jev answers, so they say nothing about real Jev.

1. The full comparison once more, routing off and on, 3 repeats.
2. `make eval-routing` with real Jev: how often it labels the outing, the place (home or out) and the occasion right,
   and how long the call takes.
3. **On** if it passes at least as many scenarios as off, costs no more in total (Gemini tokens plus the Jev call),
   and real Jev is accurate and fast enough; above all, it must rarely call a restaurant outing "home" or "not
   planning" (that hides the restaurant tools when they are needed). **Off** otherwise: the per-outing strategy files
   then stay in the prompt for every outing.

**Decided 2026-10-25: on by default.** Step 1: on 63 of 63, off 62 of 63, Gemini input tokens 3.36M vs 3.48M. Step 2,
real Jev on 126 cases × 3: What 99.2%, Where 100%, Occasion 99.2%, the restaurant level 100% (it never called a
restaurant outing "home" or "not planning"), median 89 ms, p95 135 ms. Still open: Jev's price per call.

## After the batches: the repeat-call loop (2026-11-09)

**Found:** 4 of 3,049 saved eval traces (Oct 25–27) ended on the step cap's "That took more steps than I'm allowed".
Each was the organizer's "@SeatAll ok, let's move it to Sunday at 6:30pm" (TEST_001): Gemini called `set_plan_time`
8 times with the same details, got the same "needs confirmation" answer each time, and never wrote a reply.
**Root cause:** the person's words already sounded like a yes, while the confirmation gate (rightly) waits for a yes
in a *later* message; the gate's next step said "the same call then carries out exactly this summary", which read as
"call it again", and a repeat in the same turn got an answer that looked like the first. No finished eval turn ever
needed more than 7 tool rounds (6,814 turns: 99.6% used 4 or fewer).

**Fix:**
- `confirmations._needs`: the next step is the reply ("reply now: show this summary… nothing more to call for it in
  this turn"); a repeat in the same turn says "Already proposed in this turn: calling it again changes nothing" and
  is marked `repeated`. The rule itself is unchanged: the go-ahead still has to come in a later message.
- `app/agents/repeat_guard.py`, for every tool (in `tools._for_model`): the same call (tool and details) runs while
  its answer changes; the 2nd identical answer is marked; the next identical call is not run, and the runner ends the
  pass with one tool-free reply (`runner._write_reply`) instead of spending the cap. Times and the guard's own marks
  don't count as a change. Each pass of a turn starts afresh; a tool called outside an agent run is never guarded.
  A stop is logged (`activity_events`, point `repeat_guard`).
- The step cap stays, raised from 8 to 15 rounds (`SEATALL_MAX_TOOL_CALLS`), as the last backstop.

**Checked (real Gemini and Jev, routing on):** TEST_001 × 20: no turn hit the cap; at the move, 19 runs called
`set_plan_time` once and replied, 1 called it twice (marked as a repeat) and replied; 16 of 20 passed, the 4 failures
all the existing message-3 one (Beste's "I can't make it, can we do Sunday?" also records her as declined: 10 of 41
runs on Oct 27, 2 of 7 on Nov 2). All 47 scenarios once: 44 passed; the other two fail about half the time before too
(`new_user_asked_dietary_once` 6 of 11, `vague_outing_suggests_interests` 18 of 36). In those 67 runs the guard never
stopped a call.

Open, for Anu: whether an organizer's own clear instruction ("let's move it to Sunday 6:30") may count as the
go-ahead. That would change the confirmation rule, so it is not part of this fix.

## After the batches: a separate outing in a chat with an open plan (2026-11-09)

**Found (Beste, in the app):** in SeatAll Team's chat, with "Bowling for Minhae's birthday" open, Beste asked for
brunch and said three times it was "a separate brunch outing". The agent agreed, but the brunch places were saved into
the bowling plan, next to its old options and votes (the options card showed all four, the plan bar "top pick Avec").
**Root cause:** a chat could hold several plans and `switch_plan` could move between them, but nothing could create a
second one: `plans.ensure_plan` makes a plan only when the chat has no open one. Routing also ran on the open plan
before the agent: it carried the birthday into the brunch and saved the brunch's outing type over the bowling plan's.

**Fix:**
- `start_new_plan` (tool 29): a separate plan in the same chat (`plans.start_separate_plan`; the speaker organizes it,
  the chat's group), and the rest of the turn is about it. The open plan is left exactly as it was. One new plan per
  turn however often it is called; refused in a plan's own chat (the server pinned the plan) and when the chat has no
  open plan yet (plan as usual). No yes needed: nothing anyone agreed to changes. Logged as `point = new_plan`.
- Routing hands the turn over (`routing.move_to_new_plan`): the old plan gets back the outing type routing replaced,
  the new plan gets this message's, this turn's routing decision moves to the new plan (neither plan's history reads
  the other's), and an occasion carried from the old plan's history is dropped (one the message itself names stays).
- The turn moves to the new plan's memory and leaves the old plan's (`runner._carry_over(move=True)`), so going back
  to the bowling plan doesn't replay the brunch talk.
- Prompt: the tool's `tools.md` line, and in `strategy/general.md`: a different outing while a plan is open -> ask
  once whether it changes this plan or is a separate one, unless they said; a separate one -> `start_new_plan`.
- Unchanged for a chat with one plan: the tool is the only way to a second plan, and it does nothing unless called.

**Checked:** `tests/db/test_separate_plan.py` (7: the two plans keep their own places, the old one its outing type,
the next message stays on the new plan, back with `switch_plan`, once per turn, refused in a plan's own chat, routing's
hand-over and the occasion). Scenario `separate_outing_new_plan` (a birthday bowling plan with votes, then "brunch", then "a separate brunch
outing") on real Gemini and Jev, 11 runs: every "separate" started a new plan, the bowling plan stayed open, and the
brunch went on the new plan. The miss, 2 of 11: at "find somewhere for brunch" the agent searched straight away instead
of asking "this plan or a separate one?" (routing had said the outing changed), so those brunch places stayed on the
bowling plan. Forcing the question in code would also change a one-plan chat ("actually brunch instead"), so it is
left to the prompt for now. All 48 scenarios once: 46 passed (that miss once, and `vague_outing_suggests_interests`,
18 of 36 before). `make test`: 976 passed, the one failure as on master (`test_the_group_s_last_places_newest_first`).

## Decisions needed

Agreed 2026-10-24 (Beste: "start with batch 0 and continue until you complete all batches"): the plan as written,
including cancelling a booking putting the plan back to "planning", one extra model call after a silent ending, and
merging the time tools in batch 4. No migration is needed after dropping the unnecessary confirmations.
Still to do before applying: the new text of the frozen prompt files (`identity.md`, `rules.md`, `tools.md`) is shown
for approval; booking changes are worth a word with Alberto.

## Order and size

Batch 0, then 1, 2, 3 (each about one working session), then 4 (the biggest, tool by tool), 5, 6. Each batch ends
with its tests and one full comparison; nothing is pushed until you ask.
