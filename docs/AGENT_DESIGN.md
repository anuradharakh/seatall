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
| Book the popular choice | The "most popular" card shows Book on the leading option (most `plan_votes`; each tied option on a tie); votes are advisory — the organizer decides. In chat, "book it" books the group's pick: the plan block's Votes line names it and `book_reservation` without `option_id` uses it (a tie asks which) |
| Booking needs the user's explicit OK | **Enforced by the server, not the model** (`persistence/confirmations.py`, `pending_actions`): the first call only proposes (a summary incl. any fee); the action runs only on a later run, with the same details, while the proposal is fresh, and only if that person's own message is a clear yes. Same for cancelling a booking or plan, rescheduling and handing over a plan |
| Booking over the group is an informed choice | `booking_flow.book` adds a "Heads up" to the confirmation summary when people haven't answered or the option isn't the most-voted (`plan_status.booking_warnings`). The warnings are part of the confirmed params, so if they change before the yes the gate issues a fresh summary instead of booking. Never a refusal: votes are advisory. Each outcome is logged (`booking_guard`) |
| Speaking up unprompted can't act | Event-driven nudges (`app/agents/triggers.py`) are detected by pure rules, never the model; the message is written by a separate agent whose only tool is `get_plan_status` and that has no checkpointer. One nudge per plan state (unique key), a cooldown and a per-plan cap |
| A model never decides who the agent answers (yet) | The answer window (`agent_runner.answers_agent_question` = `question_to` + regex `asks_something`) stays authoritative. `SEATALL_REPLY_CLASSIFIER=jev` (TypeSafe AI, key `JEV_API`, pinned `jev-1.13.0`) or `regex` runs `app/chat/reply_classifier.py` in shadow mode: same candidates, its verdict logged next to the regex (`reply_classifier`, `shadow_agree` / `shadow_disagree`) for the eval phase. Booking confirmation (`is_affirmative`) is never given to a model |
| Constraints said in chat survive | A price request is saved on the plan (`set_plan_budget` → `plans.budget_tier`) and wins in `build_plan_profile` (`source = plan`), so re-resolving people can't silently reset it; the plan block shows it every step |
| Adding people is asked, never assumed | In a private chat, `resolve_participants` asks before adding someone to an existing plan (`needs_confirmation`, then `confirm_invite=True` after the person's yes; a model-set flag, like `update_plan_details`). Adding is additive, so nobody is dropped because the model left them out; removal needs `exclude_names` or `replace_people` |
| When SeatAll speaks in a shared chat | 1:1 chat: always. Group / plan chat: on @SeatAll; when the person it just asked answers (regex window); and, new, when Jev (`app/chat/gate.py`, live) judges an untagged message to be a request only SeatAll would answer (probability ≥ `SEATALL_GATE_THRESHOLD`, 0.6). Pure chatter ("ok", "lol", emoji) never reaches Jev; Jev down or no key = tag-only. Every decision logged (`gate`). The gate only decides whether the agent runs: every guard inside the tools is unchanged |
| Buttons act, not just talk | The chat's suggestion buttons change the plan in code before SeatAll replies (budget step, home area, the venue meant), and their message says it is already done, so the model neither forgets nor repeats the change. Vote, Book, Cancel and RSVP buttons call the API directly |
| No double booking | `bookings.idempotency_key` + provider idempotency |
| IDs never come from the model | `user_id`, `plan_id`, `conversation_id` injected from the request config |
| Bounded cost | Max tool calls per turn (e.g. 8); explore-style searches capped at 3 |
| Facts come from tables | Tools read RSVPs, preferences and options from Postgres each call; nothing cached in the prompt |
| Every decision is measurable | `app/agents/decisions.py`: `log_decision(point, ...)` writes an `activity_events` row (`type = agent_decision`; payload: point, plan_id, conversation_id, user_id, input_summary, output, confidence, route, latency_ms, model) and a LangSmith run `decision:<point>`; best effort, never breaks a turn; `decisions(...)` reads them back for evals |

---

## 6. Summary of the style we use

| Step type | Style |
|---|---|
| Understanding messages, choosing tools, writing replies | LLM (ReAct loop, at most 8 tool calls per turn) |
| Who may do what, explicit "yes", fees shown, ids, idempotency, booking and cancelling | **Deterministic code inside the tools** |
| Plan facts | Read from Postgres on every step |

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

