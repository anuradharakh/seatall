# Research, evaluation and results

[← Back to the README](../../README.md)

The research questions, how we measured them, what we found, and what we can and cannot claim yet.

## Research questions

| ID | Research question | Evidence status |
|---|---|---|
| RQ1 | Can a ReAct agent plan and book group outings while code-level guardrails prevent unconfirmed or unauthorized actions? | Measured: scripted scenarios (63 of 63 with routing on) and the yes-check eval (no false yeses) |
| RQ2 | Can a lightweight classifier route a message to the right kind of outing accurately and fast enough to shape the agent's prompt and tools? | Measured: 126 labelled messages × 3 runs, ~99% accuracy, median 89 ms |
| RQ3 | Can a model reliably tell whether an ambiguous reply is a "yes" to a specific booking summary? | Measured: 63 labelled replies × 3 runs, no false yes and no missed yes |
| RQ4 | Can photo embeddings rank venues by ambiance in a way that agrees with people? | Measured (moonshot): centered cosine reaches mean Spearman 0.74 vs a human agreement of 0.68 |

---

## Key contributions

- **One agent, guarded tools.** A LangGraph ReAct agent on Gemini 2.5 Flash chooses which of 28 deterministic tools to call. Every safety rule is enforced inside the tools, so a prompt mistake cannot break it.
- **A two-step confirmation gate.** Booking, cancelling, rescheduling and handing over a plan first create a stored proposal; the action runs only on a later message, from the same person, with identical details, while the proposal is still fresh.
- **Jev for the small decisions.** A hosted classifier answers narrow questions with a probability: is this message for SeatAll, what kind of outing is this, is this reply a yes, are friends agreeing to go out.
- **Outing routing.** One classifier call labels *what*, *where* and *occasion*; the answers pick prompt sections and drop tools that cannot apply.
- **Availability-first suggestions.** `scout_venues` checks the top five candidates for a table before showing the best three.
- **Claims check.** Every reply is checked against the tools that actually ran; a reply that claims an action no tool performed gets one more turn to fix it.
- **Privacy filter on every tool result.** Private profile data never reaches the model; ids are injected by the server.
- **Per-plan memory.** One LangGraph checkpoint thread per plan, with plan facts re-read from Postgres on every step.
- **A five-source events service** with confidence levels, deduplication and meaning-based search.
- **Mood boards** that turn pictures into a request, plus a moonshot that scores venues by ambiance from photos.
- **Measurable decisions.** Every agent decision is logged to Postgres and LangSmith, with an evaluation script for each classifier.

---
---

## What was hard

**Keeping the agent honest about money and other people.** A chat model will happily say "booked!" because that is what the conversation wants. So the dangerous actions are guarded in code, not in the prompt: booking, cancelling, moving or handing over a plan all go through a stored pending action that only a clear yes from the right person completes. The agent can describe the summary, but it can't skip it.

**Group privacy.** The group has to see what it needs to plan ("one vegetarian, budget $$") without learning who it is. Calendars give us free or busy and nothing else. The availability match on an event is a count, never a name. What someone says about a friend applies to that plan only and never changes the friend's profile.

**One memory per plan.** A chat can hold several plans, and a single memory for the whole chat would mix them up. So every plan gets its own thread, and the plan's facts are re-read from the database on every step instead of being remembered from the conversation.

**Two clocks.** "Tomorrow" means the user's calendar. "7pm" means the restaurant's clock. A person planning a Chicago dinner from another time zone breaks any code that mixes them up, so the server owns both and the model can't override either.

**When the restaurant cancels.** The booking service is a separate system, so SeatAll has to notice a cancellation on its own side, put the plan back to planning, tell the group, and offer another table.

**The same event from three places.** A show can appear on SeatGeek, on Choose Chicago and in an X post, with slightly different titles and times. Matching on day, place and title merges those, but two listings from one source are never merged, so a matinee and an evening show stay what they are.

---

## Evaluation methodology

- **Classifier evals** run the labelled sets through real Jev three times each to measure accuracy and stability.
- **Agent scenarios** are short scripted chats played through real Gemini against the test database; Jev answers, venues, weather and the booking service are recorded in the scenario so runs are repeatable. Group messages go through `app/chat/dispatch.py`, the same function the chat API calls.
- **`make eval-validate`** checks every scenario file without any model or database (it also runs in the test suite).

| Eval | Metric | Why |
|---|---|---|
| Routing | Accuracy per question, stability across repeats, calibration, median latency, restaurant-level accuracy | Routing changes the prompt and the bound tools |
| Yes check | False yeses and missed yeses per threshold, per path (rules, hard no, Jev) | A false yes could book without consent |
| Scenarios | Pass count with routing off / shadow / on | End-to-end behaviour, including guards |
| Token usage | Model calls, input / cached / output / thinking tokens per run (`point = usage`) | Cost of routing on vs off (`scripts/usage_report.py`) |
| Mood board | Spearman vs mean human score, precision@5, NDCG, hard-negative accuracy, rater agreement | Agreement with people, and how noisy the human truth is |

**Production decision logging.** `app/agents/decisions.py` writes an `activity_events` row (`type = agent_decision`) and a LangSmith run for every decision point: `gate`, `offer`, `routing`, `yes_gate`, `scout`, `weather`, `booking_guard`, `reply_classifier`, `usage`. Logging is best effort and never breaks a turn.

---
---

## Evaluation sets

| File | Size | Labels |
|---|---|---|
| `apps/api/evals/routing_cases.jsonl` | 126 messages | What / Where / Occasion (a list means any answer is right) |
| `apps/api/evals/yes_cases.jsonl` | 63 replies | The summary shown, the reply, yes or not (some tagged `held_out`) |
| `apps/api/evals/scenarios/*.yaml` | 47 scenarios | Setup, chat turns and checkable expectations (never exact wording) |
| `apps/moonshot_mood_board/eval/` | Round 1: 20 venues × 3 boards; round 2: 40 venues × 5 boards | 1–5 human fit scores from 3–4 raters, plus hard-negative pairs |

---

---

## Results

### Outing routing (real Jev, 126 cases × 3 repeats)

| Question | Accuracy |
|---|---|
| What | 99.2% |
| Where | 100% |
| Occasion | 99.2% |
| Restaurant level | 100% |
| Median latency | 89 ms |

With routing on, the scenario suite passed **63 of 63**; with routing off, **62 of 63**. Gemini input tokens were about 3% lower with routing on. A live A/B per model call measured −23% tokens for plans at home, −11 to −13% out of the house, +3–4% for food and +7–8% when unsure.

![Routing token usage chart](../images/chart-routing-tokens.png)

### Speak gate (live check, 14 messages)

Friends talking to each other scored at most 0.37; requests meant for SeatAll scored at least 0.70, either side of the 0.6 threshold.

### Yes check (real Jev, 63 replies × 3 repeats)

No false yes and no missed yes at the 0.85 threshold.

### Mood board moonshot (round 2: 40 venues × 5 boards, 4 raters, 5 photos per venue)

| Board | Rater agreement | `profile_match` | `direct_cosine` | `centered_cosine` |
|---|---|---|---|---|
| romantic | 0.65 | 0.57 | 0.64 | **0.75** |
| nightlife | 0.65 | 0.68 | 0.57 | 0.68 |
| casual | 0.47 | 0.70 | 0.29 | 0.66 |
| upscale | 0.86 | 0.81 | 0.84 | 0.83 |
| outdoor | 0.75 | 0.48 | 0.71 | **0.77** |
| **mean** | 0.68 | 0.65 | 0.61 | **0.74** |

On the held-out venues, centered cosine with 5 photos raised mean Spearman from 0.51–0.54 to 0.76. A fixed reference beat pool centering at every pool size (0.65 / 0.68 / 0.70 for pools of 5 / 8 / 12).

![Mood board results chart](../images/chart-mood-board.png)

| Board text | Mean Spearman, all 40 venues |
|---|---|
| Full sentence, 60% images / 40% text (chosen) | **0.74** |
| Short keywords, 60/40 | 0.72 |
| Images only | 0.67 |
| Text only | 0.65 |
| The wrong board's sentence (control) | 0.26 |

### What is not yet measured

- Real users outside the team, and real group chats.
- Bookings with a real reservation provider.
- Jev's cost per call against the Gemini tokens routing saves.
- Mood-board ambiance ranking inside the live app.

---

## What the results support

### Supported claims

- The confirmation gate and organizer checks prevent unconfirmed bookings in every tested scenario.
- A small classifier can route outings accurately and fast enough to shape the prompt without adding noticeable latency.
- The rules-then-classifier yes check made no false yes on the labelled set.
- Photo embeddings with a fixed reference can rank venues by ambiance about as well as people agree with each other.

### Claims not supported yet

- That SeatAll reduces planning time for real groups.
- That routing lowers cost overall (it is roughly token-neutral when most plans are food).
- That ambiance scores improve real recommendations inside the app.

### Practical interpretation

> Let the model talk and choose the next step, and let code decide what is allowed. The guarded-tool design made the agent safe to test end to end; the classifiers made narrow decisions cheap and measurable.

---
---

## Conclusion

- **RQ1, guarded agent.** Putting every risky rule in tool code, plus a two-step confirmation gate, kept the agent from booking, cancelling or rescheduling without the right person's clear yes in every tested scenario.
- **RQ2, routing.** One classifier call labels the outing with about 99% accuracy at a median of 89 ms, enough to choose prompt sections and drop tools that cannot apply.
- **RQ3, yes check.** Hard rules first, then a classifier only for unclear replies, gave no false yes and no missed yes on the labelled set.
- **RQ4, ambiance.** Centering photo embeddings on a fixed reference ranks venues by ambiance about as well as people agree with each other (0.74 vs 0.68 mean Spearman).

What the evaluation itself taught us: checkable expectations beat exact-wording tests for an LLM agent, recorded classifier answers make scenarios repeatable, and logging every decision made it possible to compare routing modes on real token counts.

Overall: a single LLM agent can run a messy, multi-person workflow if the model decides what to say and code decides what is allowed.

---

---

## Limitations

1. **Cost per turn.** A turn makes 4–7 LLM calls; latency and cost are real.
2. **Less predictable step order.** ReAct lets the model choose the order; guards keep it safe, not deterministic.
3. **Demo booking only.** No real reservation is ever made.
4. **Simple login only.** Five people sign in with an email and one shared password (no Google sign-in, no sign-up); every API route reads the session cookie.
5. **Local only.** Cloud SQL and Cloud Run deployment are designed but not built.
6. **Chicago only** for the pilot.
7. **Tables checked late for named venues.** `scout_venues` checks new suggestions first, but a venue the user names is checked only after it is picked.
8. **Jev dependency.** Without `JEV_API`, SeatAll falls back to tag-only answering and rule-only yeses.
9. **Jev cost not weighed** against the tokens it saves.
10. **Calendar testing mode.** Google connections expire after 7 days.
11. **Small, team-labelled evaluation sets.** 126 routing cases, 63 yes cases, 47 scenarios; mood-board differences under about 0.2 Spearman are noise.
12. **Event data stays local.** Source terms are not cleared for storing it in the cloud; Grok runs by hand.
13. **Ambiance ranking not integrated.** The moonshot scoring is not wired into the app.
14. **Alerts are polled** every 8 seconds; live push is not built.
15. **No guest invites yet.** Invite links for people without an account are planned.

