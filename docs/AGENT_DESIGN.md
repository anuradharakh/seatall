# SeatAll — Agent Design: ReAct vs Deterministic

**Related:** [`ARCHITECTURE.md`](./ARCHITECTURE.md) §5 (the agent's contract and diagrams), [`DATA_MODEL.md`](./DATA_MODEL.md).

> **Team decision (2026-10-07):** SeatAll goes with the **LangGraph ReAct agent** (`create_react_agent`, `orchestrator.py`) as the main path. The fixed node pipeline (`graph.py` + `nodes/`) was removed on 2026-10-11: it needed Gemini too, so it was not a real fallback. A stage-gated design was sketched at the time and is **not** being built; its safety rules live **inside the ReAct tools** instead (see §5).

**Today's behaviour** (the agent's contract) is described in [`ARCHITECTURE.md`](./ARCHITECTURE.md) §5, with sequence diagrams for a run and for the confirmation gate. In short:

- It replies in a group chat only when a message contains `@SeatAll`; in a person's own chat, to every message. In a group it also reads what people said since its last reply without mentioning it (up to 15 messages, as context only) and answers just the mention, plus a plain answer from the person it has just asked a question.
- One memory thread per plan; the plan's facts are re-read from the tables on every step; the last 24 messages are shown.
- Gemini chooses which tool to call and what to say. **Code enforces what is allowed** (section 5 below).
- A failed turn answers "Sorry, I couldn't finish that."

The difference between the two styles is **who decides the next step**:

- **ReAct** — the LLM decides, in a loop: reason → call a tool → read the result → repeat.
- **Deterministic** — our Python code decides, using the plan's stage and rules.

We use ReAct for the conversation and deterministic code for everything that carries risk (the hybrid in section 5). Next deterministic step planned: check table availability for the top candidates before showing options, inside the ranking tool rather than relying on the model to remember.

---

## 1. History: what the repo had before (2026-10-07)

| | Deterministic pipeline (removed 2026-10-11) | ReAct agent (the only agent) |
|---|---|---|
| Files | `agents/graph.py` + `nodes/` | `agents/orchestrator.py` + `tools.py` |
| Who picked the next step | Code, fixed order | Gemini via `create_react_agent` |
| Weakness | Rigid; still needed Gemini to read every message; could not do RSVPs, suggestions, rescheduling or guarded booking | Unpredictable order; 4–7 LLM calls per turn |

---

## 2–4. Design notes that are NOT being built

The stage-gated "deterministic workflow with ReAct only in `explore`" design sketched on 2026-10-07 was not built. Its safety rules live inside the ReAct tools instead (next section). It stays in git history (see the version before 2026-10-11) for reference.

---

## 5. Guardrails inside the ReAct tools (decided path)

With the model choosing the order of steps, the rules that matter are enforced in tool code, so a prompt mistake can't break them:

| Rule | Where it's enforced |
|---|---|
| Venue facts come from Google, not the model | `rank_venues` re-fills each venue from the run's search results / the plan's saved options (by place_id, else name) before ranking, so a model that re-types a venue can't drop its address or place_id |
| Never invent a venue | `book_reservation` / `check_table_availability` take a `plan_options.id`, not a venue dict |
| Only the organizer books | `book_reservation` checks the caller is `plans.organizer_id` |
| Book the popular choice | The "most popular" card shows Book on the leading option (most `plan_votes`; each tied option on a tie). Booking needs at least one vote and the top choice, a tie for the top is fine, in chat and on the button (decided 2026-10-26, `plan_status.vote_refusal`). In chat, "book it" books the group's pick: the plan block's Votes line names it and `book_reservation` without `option_id` uses it (a tie asks which) |
| Booking needs the user's explicit OK | **Enforced by the server, not the model** (`persistence/confirmations.py`, `pending_actions`): the first call only proposes (a summary incl. any fee); the action runs only on a later run, with the same details, while the proposal is fresh, and only if that person's own message is a clear yes. A clear yes is a plain yes by the rules (`is_affirmative`: "yes", "let's do it", "works for me") or, for a reply the rules refuse, Jev's reading of it against the exact summary shown (`app/chat/yes_gate.py`, probability ≥ `SEATALL_YES_THRESHOLD`, 0.85). Jev never sees a reply with a question, a no-word ("but", "instead", "wait"), a closer or doubt ("thanks", "lol", "I guess") or no word of agreement or action; no key or Jev down = the rules alone. Measured with `make eval-yes` (63 labelled replies × 3: no false yes, no missed yes). Logged as `yes_gate`. The plan block lists the speaker's waiting summaries (`plan_context._waiting_line`). A time move's summary already says which of the plan's places have a table at the new time (`tables_at_new_time`, `booking_flow.recheck_options(at=)`), open times closest to the one asked first, so "make it 10pm" is answered with the place's 9:30 before anyone agrees. Same for cancelling a booking or plan, rescheduling and handing over a plan. The yes is carried out in code before the model runs (`runner._carry_out_yes`, `yes_carried_out`), so it never depends on the model calling the tool again; a plain yes to your waiting summary reaches SeatAll in a group chat even when its last message went to someone else, and takes priority over a waiting "Plan it again" line or plan offer (`chat/dispatch.py`) |
| Booking over the group is an informed choice | `booking_flow.book` adds a "Heads up" to the confirmation summary when people haven't answered (`plan_status.booking_warnings`). The warnings are part of the confirmed params, so if they get worse before the yes (someone new hasn't answered) the gate issues a fresh summary instead of booking; if they only cleared (people answered in between), the yes books (`confirmations._only_better`, decided 2026-11-16: "I had to say book it multiple times"). Unanswered RSVPs never block a booking; the vote rule does. Each outcome is logged (`booking_guard`) |
| Speaking up unprompted can't act | Event-driven nudges (`app/agents/triggers.py`) are detected by pure rules, never the model; the message is written by a separate agent whose only tool is `get_plan_status` and that has no checkpointer. One nudge per plan state (unique key), a cooldown and a per-plan cap |
| A model never decides who the agent answers (yet) | The answer window (`agent_runner.answers_agent_question` = `question_to` + regex `asks_something`) stays authoritative. `SEATALL_REPLY_CLASSIFIER=jev` (TypeSafe AI, key `JEV_API`, pinned `jev-1.13.0`) or `regex` runs `app/chat/reply_classifier.py` in shadow mode: same candidates, its verdict logged next to the regex (`reply_classifier`, `shadow_agree` / `shadow_disagree`) for the eval phase. Booking confirmation (`is_affirmative`) is never given to a model |
| Constraints said in chat survive | A price request is saved on the plan (`set_plan_budget` → `plans.budget_tier`) and wins in `build_plan_profile` (`source = plan`), so re-resolving people can't silently reset it; the plan block shows it every step |
| Adding people is asked, never assumed | In a private chat, `resolve_participants` asks before adding someone to an existing plan only when the person named them, in this message or the one just before ("I'm going with Anu", "add her too"); otherwise nobody is added until they do. The model-set `confirm_invite` flag is gone. Adding is additive, so nobody is dropped because the model left them out; removal needs `exclude_names` or `replace_people` |
| When SeatAll speaks in a shared chat | 1:1 chat: always. Group / plan chat: on @SeatAll; when the person it just asked answers (regex window); and, new, when Jev (`app/chat/gate.py`, live) judges an untagged message to be a request only SeatAll would answer (probability ≥ `SEATALL_GATE_THRESHOLD`, 0.6). Pure chatter ("ok", "lol", emoji) never reaches Jev; Jev down or no key = tag-only. Every decision logged (`gate`). The gate only decides whether the agent runs: every guard inside the tools is unchanged. When the gate says no in a group chat with nothing planned, a second Jev question (friends proposing or agreeing on an outing, ≥ `SEATALL_OFFER_THRESHOLD`, 0.7) may post one offer to start a plan, at most once a week per chat; nothing is created until someone's yes within 30 minutes, and whoever says yes organizes (`app/chat/offer.py`, A4; logged as `offer`) |
| Buttons act, not just talk | The chat's suggestion buttons change the plan in code before SeatAll replies (budget step, home area, the venue meant), and their message says it is already done, so the model neither forgets nor repeats the change. Vote, Book, Cancel and RSVP buttons call the API directly |
| No double booking | `bookings.idempotency_key` + provider idempotency |
| IDs never come from the model | `user_id`, `plan_id`, `conversation_id` injected from the request config |
| Bounded cost | Max 15 tool-call rounds per turn (`SEATALL_MAX_TOOL_CALLS`); the same call with the same details and the same answer is stopped at the 3rd try (`app/agents/repeat_guard.py`); explore-style searches capped at 3 |
| Facts come from tables | Tools read RSVPs, preferences and options from Postgres each call; nothing cached in the prompt |
| Every decision is measurable | `app/agents/decisions.py`: `log_decision(point, ...)` writes an `activity_events` row (`type = agent_decision`; payload: point, plan_id, conversation_id, user_id, input_summary, output, confidence, route, latency_ms, model) and a LangSmith run `decision:<point>`; best effort, never breaks a turn; `decisions(...)` reads them back for evals |

---

## 6. Summary of the style we use

| Step type | Style |
|---|---|
| Understanding messages, choosing tools, writing replies | LLM (ReAct loop, at most 15 tool-call rounds per turn) |
| Who may do what, explicit "yes", fees shown, ids, idempotency, booking and cancelling | **Deterministic code inside the tools** |
| Plan facts | Read from Postgres on every step |

### The six design rules (S24c, 2026-10-24)

Every tool, the plan block and the prompt are held to these rules. The design audit checked all 25 tools against them
and the fixes were made by mechanism, so a new tool can't break them the same way. `tests/test_contracts.py` and
`tests/db/test_contracts_privacy.py` check them across every tool; code comments cite them as "rule N".

1. **True and named for what it is.** Every field, status and message a tool returns is true, and says how certain it is.
2. **Code decides what can be decided.** Dates, who, whether something was said, the next step, food or home, a "yes":
   code works them out; the model chooses the words and makes judgement calls.
3. **One request, one tool; one job per tool**, with a name that says the job.
4. **The model gets only what it needs, at group level.** Personal facts never reach it unless an action needs them, so
   a "don't say it" prompt line is only ever a backstop.
5. **Facts and the next step, never "tell them / say X"** in a tool's answer.
6. **A short, structured prompt.** What SeatAll is, a few hard rules, how the tools fit together, strategy. No line per
   scenario, nothing said twice, nothing that contradicts a tool.

No unnecessary restrictions: a check is kept only where it protects money, other people's agreement, privacy or the
truth. A "yes" is asked only for booking, cancelling a booking or the plan, moving the time (including accepting a
suggested time) and handing the plan over; changing the title, party size or occasion needs none.

---

## 7. Where the prompt lives (S24a)

The system prompt is assembled by `app/agents/prompt.py` from files in `app/agents/prompts/`, split by **who may change them**:

| File | What | May change |
|---|---|---|
| `identity.md` | Who SeatAll is | Frozen |
| `rules.md` | The rules that protect people (never invent venues or bookings, Chicago only, ids not names, invite confirmation, declined fields, aggregate privacy, dietary only for food, a friend's statement is for this plan only). Each has a comment saying how it is enforced (code, partly code, or prompt only) | **Frozen** |
| `tools.md` | What each tool does | Frozen (a wrong description makes the agent misuse a tool) |
| `strategy/` | How to plan well: the steps, reacting to each table status, the booking flow, scheduling, buttons, RSVPs, preferences, tone | **Editable** |

**A prompt optimizer (GEPA) may edit `strategy/` only, never `identity.md`, `rules.md` or `tools.md`.** Safety does not depend on the strategy: every guard that matters is enforced in code or written in `rules.md`. Comments (`<!-- … -->`) never reach the model. The parts that change per request (the time context and the plan block, and from S24b the outing type) are built in Python, not in the files. The files are plain Markdown, not templates. `tests/test_prompt_split.py` checks that the assembled prompt has exactly the lines it had before the split (headings aside) and that no comment leaks.

## 8. Outing routing (S24b)

One agent stays in charge; Jev only answers **three short questions in one call**, from the team's slim sheet (`app/registry/outings.yaml`, generated by `scripts/build_outings.py`):

| Question | Answers | What it changes |
|---|---|---|
| **What** are they doing? | 32 activities in 5 categories (Food & Drinks, Things to Do, Out & About, At Home, Trips), a "not said or other" per category, `mixed`, `unclear`, `not_planning` | The strategy section, and how it's booked (table / ticket for a date / time slot / walk-in / none) |
| **Where**? | `out`, `home`, `not_said` | At someone's home = coordination (no venue search) |
| Is there an **occasion**? | 16 occasions in 7 rule groups (none, celebrate someone, couple, holiday / cultural, team, somber, other) | Guest of honor first, a couple, holiday dates, who pays, a calm tone |

**The rule for the sheet:** a row or a column exists only if it changes what SeatAll does. Everything else is an example word inside a row (what Jev reads: the activity, its examples and a "Not this" line that tells near-twins apart), or it's already stored or found by a tool (budget and vibe in `groups.norms` and the plan; how often a group meets in `groups.recurring`; dietary needs and likes in preferences; who's coming in the plan; cuisine and venue features from Google Places; dates and tickets from the event tools).

`app/agents/routing.py` turns the answers into facts only. **What:** **clear** (the category is sure; an activity is named only when it holds `SEATALL_ROUTING_SPECIFIC`, 0.85, of its category, else "<category>, activity not said (maybe A or B)"), **kept** (chatter or a vague message keeps the plan's activity), **unclear** (ask once; `asked_before` stops a second ask), **changed** (a different category: confirm before switching), **flip_flop** (ask plainly), **mixed** (two places or one after another, e.g. dinner then a comedy show; several things at one place, like board games and wine at home or a drag brunch, are that activity, and an unsure "mixed" never dilutes the real category), **not_planning** (never triggers a question), **unknown** (Jev unavailable: nothing changes). **Where:** a confident out/home wins, else an activity that only happens one way (Potluck: home, Bowling: out), else the plan's earlier answer. **Occasion:** a confident occasion wins and sticks ("none" never erases it); a couple's occasion is dropped when more than 2 people are in the plan or the group chat ("date night with the girls"). All three stick per plan through the decision log (`point = routing`), including the labels saved in the chat just before SeatAll created the plan (an older plan's labels never carry over); no schema change.

| `SEATALL_ROUTING` | Effect |
|---|---|
| `on` (default since S24c batch 7) | A "# The outing" block in the prompt ("Outing: Bar (Food & Drinks, 0.91). Booked as walk-in or a table…", "Where: …", "Occasion: Birthday (Celebrate someone). …") and the strategy sections: the activity's (`food_drinks`, `things_to_do`, `hangouts`; `hangouts` whenever it is at someone's home) plus `celebrations` when there is an occasion |
| `shadow` | Ask and log only, in a background thread: no added delay, the prompt does not change |
| `off` | Nothing |

**Why on (S24c batch 7, 2026-10-25).** Real Jev on the 126 labelled cases, 3 repeats (`make eval-routing`): What
99.2%, Where 100%, Occasion 99.2%, the restaurant level 100% (it never left the restaurant tools out of a restaurant
outing), median 89 ms. The full scenario comparison on the same code: on 63 of 63, off 62 of 63, Gemini input tokens
about 3% lower with it on. With no outing picked (off, shadow, Jev down, nothing certain) every outing file is in the
prompt, so switching back is one setting. Open: Jev's price per call, to weigh against the tokens it saves.

The sheet's numbers are the team's estimates: they only ever appear as "typical" hints, never as facts, filters or quotes. Real data (Google Places, the booking service, later SeatGeek) wins. **The restaurant flow and tools only when they're needed (S24b2).** The restaurant flow is two strategy files: `restaurants.md` (finding and ranking places, the venue-card buttons) and `tables.md` (checking a table and booking). Live routing picks a level (`routing.restaurant_level`), and the prompt and the bound tools follow it (`tools.tools_for`; `orchestrator.build_agent` picks the bound model per call, every tool stays registered):

| Level | When | Left out |
|---|---|---|
| `full` | Food & Drinks; anything unsure (mixed, unclear, changed, Jev down); a plan that already has venue options or a booking; routing off or shadow | nothing |
| `search` | a confident outing out of the house that is not food (a show, bowling, a trip): Google Places still finds the comedy club or the bowling alley | `tables.md`, `check_table_availability`, `book_reservation` |
| `none` | a confident plan at someone's home | both files and the 4 restaurant tools |

`tools.md` drops the lines of the tools that are not bound. The rules are never trimmed, and the booking guards are in code, so a wrong route can only make SeatAll less helpful for one reply. The live A/B (`scripts/ab_routing.py`, real Gemini and Jev) measured per model call: at home −23%, out of the house −11 to −13%, food +3–4%, unsure +7–8%, with the replies the same or better. Overall that is roughly token-neutral when most plans are food, so routing stays in shadow mode by default.

**Venue Scout (S24d).** `scout_venues` gives new restaurant or bar suggestions that can actually seat the group: one deterministic call searches Google Places, ranks for the group, checks the top 5 at the booking service for the plan's date and party size (`app/services/venue_scout.py`) and returns the best 3, a table near the time first. Only those become plan options, so nobody votes for a full place. The availability note (the open times) is for the agent, never on the cards. It never holds, books or votes; the user's pick still goes through `check_table_availability` and the confirmation gate. Fails soft: the booking service down → ranked places marked unknown, and the agent says so; nothing fits → `none_available` with the reasons. A venue named by the user still uses `search_places`. Logged as `point = scout`.

**Weather (S24e).** `check_weather` asks the National Weather Service (`app/services/weather.py`, free and keyless, cached an hour) for the plan's place and time and returns a risk: rain (≥ 50%), wind (≥ 20 mph sustained), cold (< 40°F), heat (> 90°F) or none, plus `too_far_ahead` (beyond about a week) and `unknown` (no answer, never a guess). A plan is outdoor-exposed when the venue has outdoor seating or is a rooftop, or routing's label is an outdoor outing; the agent brings the weather up only when both apply (`mention`), and then offers an indoor backup. It never states weather the tool didn't return. Logged as `point = weather`.

**Measuring routing (S24c).** `make eval-routing` runs the labelled set (`apps/api/evals/routing_cases.jsonl`, 126 messages) through real Jev three times and scores what the agent would be told (routing's facts, not Jev's raw pick) and the restaurant level that follows. It reports accuracy, stability across repeats, calibration and latency. Every change to the sheet's words, the thresholds or the questions should be checked with it rather than by hand.

**What a run costs (S24b2).** Every agent run logs Gemini's own token counts in the decision log (`point = usage`): model calls, input (and cached) tokens, output tokens and thinking tokens (Gemini 2.5 thinks; billed as output, not in `output_tokens`), the total, the routing mode and the sections. `scripts/usage_report.py` sums them by routing mode; `scripts/prompt_sizes.py` estimates the prompt and tool definitions per kind of outing.

Events are built (PR #40, `docs/events/`): `search_events` reads the events service's deduplicated `events.seatall_events` (SeatGeek, Choose Chicago, Grok/X, Luma, Muse) by dates, category, area or a mood, and `choose_event` puts one on the plan as an option with votes (the organizer's pick sets the time); SeatAll never buys tickets, it gives the event's link. Not built yet: the bring-list, and the check that "dinner at Lou's" is at home only when Lou is in the group.

