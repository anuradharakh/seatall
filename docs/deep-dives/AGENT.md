# The agent: one LLM, guarded tools, fast classifiers

[← Back to the README](../../README.md)

How the ReAct agent plans, why every risky action is guarded in code rather than in the prompt, and where small classifiers replace the big model.

## The agent and its tools

There is one agent: a LangGraph ReAct agent (`create_react_agent`, [`app/agents/orchestrator.py`](../../apps/api/app/agents/orchestrator.py)) on Gemini 4 Hydrogen (`gemini-4-hydrogen` on Vertex AI's global endpoint, set in [`app/agents/model.py`](../../apps/api/app/agents/model.py); low reasoning, temperature 0.3, 60 s timeout, 2 retries). The model decides which tool to call and when; the tools are ordinary, deterministic Python that read and write Postgres. That split is the whole design: **the model is the agentic part, the tools are the reliable part, and the risky tools are guarded in code.**

### One run, step by step

1. **A message arrives** (`app/chat/dispatch.py`). In a group chat it only reaches the agent if it is tagged, answers SeatAll's question, or passes the Jev speak gate. One run per conversation at a time (Postgres advisory lock).
2. **Routing** (Jev) labels the outing: what, where, occasion. This decides which strategy sections go into the prompt and which tools are bound for this run.
3. **The system prompt is built fresh for every model call** ([`app/agents/prompt.py`](../../apps/api/app/agents/prompt.py)): today's date, the user's and the venue's time zones, and a **plan block** read from the tables right now (people, answers, options, votes, booking, any summary waiting for this person's yes). The prompt files are in [`app/agents/prompts/`](../../apps/api/app/agents/prompts/): `identity.md`, `rules.md`, `tools.md` are frozen; `strategy/` (restaurants, tables, things to do, celebrations, hangouts, food and drinks, general) is the only part a prompt optimizer such as GEPA may tune.
4. **The loop.** Gemini calls a tool, reads the result, calls another, and so on, until it can reply. Each run has a cap on tool calls (`SEATALL_MAX_TOOL_CALLS`, default 8; recursion limit 2 × 8 + 1). The conversation memory is the plan's own LangGraph thread in Postgres, trimmed to the recent messages (`SEATALL_CONTEXT_MESSAGES`, default 24); facts always come from the plan block, never from old turns.
5. **Every tool result passes a privacy filter** (`app/agents/privacy.py`) before the model sees it, so one person's private profile data never reaches the model, whichever tool returned it.
6. **Claims check** (`app/agents/claims.py`). If the reply says something was done ("I've updated your RSVP") or promises a search ("I'll look for…") with no tool behind it in this turn, the agent gets one more turn to do it or to reword.
7. **The reply** streams to the chat. If anything fails: "Sorry, I couldn't finish that." Every decision along the way (routing, gates, guarded actions, token usage) goes to the decision log and LangSmith.

```mermaid
sequenceDiagram
    participant U as Person
    participant API as Chat API
    participant D as dispatch.py
    participant J as Jev
    participant R as runner.py
    participant A as ReAct agent (Gemini)
    participant T as Tools
    participant DB as Postgres

    U->>API: posts a message
    API->>DB: save message, NOTIFY
    API->>D: next_step()
    alt tagged, private chat, or answering SeatAll's question
        D->>R: run the agent
    else untagged group message
        D->>J: is this meant for SeatAll? (speak gate)
        J-->>D: probability
        D->>R: run only if >= 0.6
    end
    R->>J: routing: what / where / occasion
    R->>A: message + background chat
    loop at most 8 tool calls
        A->>DB: plan block re-read for the prompt
        A->>T: tool call
        T->>DB: read / write
        T-->>A: result (through privacy.for_model)
    end
    A-->>R: reply
    R->>R: claims check (one more turn if unbacked)
    R->>DB: save reply + cards, NOTIFY
    DB-->>U: live update over SSE
```

### The tools

28 tools in [`app/agents/tools.py`](../../apps/api/app/agents/tools.py):

| Group | Tools | What they do |
|---|---|---|
| Who and when | `resolve_participants`, `check_availability`, `offer_availability` | Work out who the plan is with (names, groups, "just me and Sam"), find times everyone is free from calendars, typed times and usual times, and record a time someone offers |
| Finding places | `search_places`, `rank_venues`, `scout_venues`, `check_table_availability`, `check_weather` | Google Places search, ranking for the whole group (rating, diet, cuisine, budget, avoids), checking the top five for an open table before they are shown, and the National Weather Service forecast (brought up only when there's a risk and the place is exposed: a patio, a rooftop, a park) |
| Finding events | `search_events`, `choose_event` | Search the events table (read-only role) and save a picked event as a plan option |
| Voting and answers | `set_my_rsvp`, `cast_my_vote`, `remind_to_vote`, `recommend_place`, `note_why_not` | The speaker's own answer and vote only, the organizer's vote reminder, SeatAll's pick, and why someone turned a place down |
| Changing the plan | `suggest_change`, `decide_suggestion`, `set_plan_time`, `set_plan_budget`, `update_plan_details`, `switch_plan` | Suggest a new time or place, accept or decline a suggestion, move the time, set the price range, rename or resize the plan, and pick which plan in the chat is being talked about |
| Guarded actions | `book_reservation`, `cancel_booking`, `cancel_plan`, `hand_off_plan` (plus `set_plan_time` and `decide_suggestion` on a time) | Only the organizer, and only after a clear yes (below) |
| Memory | `remember_preference`, `recall_memory`, `get_plan_status` | Save a lasting preference ("I'm vegetarian"), recall what SeatAll knows about the people and the group's habits, and say what is still blocking the plan |

### How a guarded action works

The first call never acts. It stores a *pending action* (`pending_actions` table, `app/persistence/confirmations.py`) and returns a summary: venue, day, time, party size, any cancellation fee, a heads-up about people who haven't answered, and for a time move, which places still have a table at the new time. The action only runs on a later turn, with the same details, while the proposal is fresh, and only if **that person's own next message** is a clear yes (the plain-yes rules `is_affirmative`, then the [Jev yes check](AGENT.md#jev-the-small-fast-decisions)). The model never sets a "confirmed" flag, and ids always come from the server. So the agent can describe a booking, but it can't skip the yes. If the warnings change before the yes, a fresh summary is issued instead of booking.

```mermaid
stateDiagram-v2
    [*] --> proposed: first tool call saves a pending_actions row (summary incl. fees)
    proposed --> confirmed: later message, same person, same details, still fresh, clear yes
    proposed --> superseded: a different proposal of the same kind
    proposed --> expired: TTL passes
    proposed --> proposed: reply is not a clear yes (asked again)
    confirmed --> executed: the action runs once (idempotency key)
    executed --> [*]
```

### Other guarantees in code

| Rule | Where it is enforced |
|---|---|
| Venue facts come from Google, not the model | `rank_venues` re-fills each venue from the run's search results or the plan's saved options by `place_id` |
| Never invent a venue | `book_reservation` and `check_table_availability` take a plan option id, not a venue |
| Only the organizer books | `book_reservation` checks `plans.organizer_id` |
| Book the popular choice | Booking needs at least one vote and the top option (a tie for the top is fine) |
| No double booking | `bookings.idempotency_key` plus provider idempotency |
| A "yes" in background chat never confirms | Only the speaker's own message counts |
| Adding people is asked, never assumed | `resolve_participants` asks before adding someone the person didn't name |
| A price said in chat survives | `set_plan_budget` saves it on the plan; it wins over profile defaults |
| Bounded cost | Max 8 tool calls per turn |

### Fewer tools when they don't fit

When routing is confident the outing isn't food (bowling, a show), the table check and booking tools are left out (`search` level); when the plan is at someone's home, all five restaurant tools are (`none` level). A smaller toolset means fewer wrong turns and fewer tokens.

### Ranking and Venue Scout

`app/services/consensus.py` is a pure scoring function: rating 0.30, dietary 0.30, cuisine 0.20, budget 0.20, weight-normalized over the factors that apply; an "avoid" hit multiplies the score by 0.35. `app/services/venue_scout.py` runs a fixed sequence with no LLM inside: search Google Places, rank for the group, check the top 5 (`SEATALL_SCOUT_CANDIDATES`) at the booking service for the plan's date and party size, and return the best 3, a table near the requested time first. It fails soft: booking service down means "unknown", nothing free means `none_available` with reasons.

### Nudges

`app/agents/triggers.py` (`make triggers`) detects plan moments with pure rules: everyone answered, a vote tie, a clear winner, answers pending too long, the start approaching, weather risk for an exposed plan. A second, restricted agent writes the message: its only tool is `get_plan_status` and it has no checkpointer, so a nudge never enters the plan's memory. One nudge per plan state, a cooldown, a per-plan cap, and a fixed fallback sentence if the model fails.

### Plan lifecycle

```mermaid
stateDiagram-v2
    [*] --> draft
    draft --> planning: people resolved, options found
    planning --> ready_to_book: answers and votes are in
    planning --> planning: suggestion accepted / time moved
    ready_to_book --> booked: organizer's clear yes + provider confirms
    booked --> planning: venue cancels (SeatAll tells the group, offers another table)
    booked --> completed: outing happens
    planning --> cancelled: organizer cancels
    booked --> cancelled: organizer cancels (fee shown first)
    completed --> [*]
    cancelled --> [*]
```

More detail, including every rule and the design audit: [`docs/AGENT_DESIGN.md`](../AGENT_DESIGN.md) and the sequence diagrams in [`docs/ARCHITECTURE.md`](../ARCHITECTURE.md).

---

## Where models are used (and where they are not)

**No tool generates text with an LLM.** The planning model is the one ReAct agent; everything it calls is deterministic code or an external API. Three tools use embeddings, and the guarded action tools reach Jev through the confirmation gate.

| Path | Model | Type | Purpose |
|---|---|---|---|
| ReAct agent (`orchestrator.py`) | Gemini 4 Hydrogen | Generation | Chooses tools and writes replies |
| Claims correction, empty-reply rescue (`runner.py`) | Gemini 4 Hydrogen | Generation | One extra turn when a reply is unbacked or empty |
| Speak gate, routing, yes check, plan offer | Jev | Classifier | See [section 9](AGENT.md#jev-the-small-fast-decisions) |
| `recall_memory` | text-embedding-005 | Embedding | pgvector search over saved notes |
| `note_why_not` | Vertex embeddings | Embedding | Merge turn-down reasons that mean the same |
| `search_events` | Gemini embedding | Embedding | Match a mood to event vectors |
| Nudges (`triggers.py`) | Gemini 4 Hydrogen | Generation (restricted agent) | Write a group nudge from `get_plan_status` only |
| Plan offer idea (`offer.py`) | Gemini 4 Hydrogen | Generation | Shorten the friends' idea to 6 words |
| Memory consolidation | Gemini 4 Hydrogen | Structured output (temp 0) | Propose long-term memories after a plan ends |
| Events ingest (`apps/events`) | Grok (xAI) + Gemini embedding | Generation + embedding | Find events on X and the web; embed every event |
| All other tools | None | Plain Python + APIs | Google Places, NWS weather, booking service, Postgres |

---

## Jev: the small, fast decisions

Gemini plans the outing. But a chat app also needs many small, quick judgements: *is this message for SeatAll? is that reply really a yes? is this a dinner or a bowling night?* Asking the big model each time would be slow and expensive, and its answers are hard to threshold. For these we use **Jev**, a hosted classifier from TypeSafe AI (`typesafe-sdk`, model `jev-1.13.0`, pinned so evals stay comparable). Jev answers a multiple-choice or yes/no question with a **probability**, so each use has a threshold we can tune on logged data.

Jev only ever decides; it never writes what SeatAll says. Fixed rules always run first, and no key or a Jev failure falls back to the old behaviour, so the app works without it.

| Where | The question Jev answers | Threshold | What happens |
|---|---|---|---|
| **Outing routing** (`app/agents/routing.py`) | What do they want to do (32 activities in 5 categories, from `app/registry/outings.yaml`)? Out or at someone's home? Any occasion (16 occasions in 7 rule groups: birthday, date night, bachelorette…)? One call, three questions | 0.6 for the category, 0.85 to name the exact activity | Picks which strategy section and tools the agent gets. A confident non-food outing leaves out the restaurant tools; "at my place" switches to coordination with no venue search; an occasion brings its own rules (guest of honor first, a couple, a somber tone). If the plan changes type, the agent confirms first |
| **Speak gate** (`app/chat/gate.py`) | Is this untagged message in a group chat asking for something only SeatAll would give? | 0.6 | SeatAll answers without the `@SeatAll` tag. On a live check, friends talking scored at most 0.37 and requests to SeatAll at least 0.70 |
| **Yes check** (`app/chat/yes_gate.py`) | Is this reply the go-ahead for exactly the action SeatAll proposed (the summary they were shown)? | 0.85 | Lets "perfect, the 7pm one" confirm a booking. Only reached when the plain-yes rules refuse a reply, and never for a reply with a question, a "but", "wait" or "instead", a "thanks" or "lol", or a doubt like "I guess" |
| **Plan offer** (`app/chat/offer.py`) | Are the friends proposing or agreeing to go out together? | 0.7 | One offer to start a plan, once a week per chat, only when nothing is planned. Anyone's yes in the next 30 minutes starts it, and whoever says yes organizes |
| **Reply classifier** (`app/chat/reply_classifier.py`) | Is this plain message an answer to SeatAll's last question? | n/a | Shadow mode only, off by default: it logs its verdict next to the regex's, and the regex still decides |

Routing modes: `on` (default), `shadow` (label and log only, in the background), `off`. With no confident label, every strategy section is in the prompt, so switching back is one setting.

Every Jev call is logged in the decision log (`activity_events`, `type = agent_decision`) with its probability, the route taken, latency and model, so thresholds are tuned on real data. Each one can be turned off with its own setting (see [Configuration](../GETTING_STARTED.md#configuration)).

**How we measured it.** Routing on 126 labeled requests × 3 runs: the right restaurant level every time, median 89 ms a call; with routing on, the agent scenarios passed 63/63 (62/63 off) and used fewer Gemini tokens (`make eval-routing`). The yes check on 63 labeled replies × 3: no false yes and no missed yes (`make eval-yes`).

