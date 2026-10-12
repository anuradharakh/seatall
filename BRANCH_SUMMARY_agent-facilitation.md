# Branch `feature/agent-facilitation`

**Rollout step:** S21 "Group facilitation" (S21a–g, see `docs/ROLLOUT_PLAN.md`)
**Base:** `origin/master` (`f238f19`), 8 commits. Local only: not pushed, not merged.

## Why

SeatAll's agent could already search, rank and book. It couldn't help a group *decide*:
- It couldn't record someone's vote from chat.
- It had no way to say what was blocking a plan.
- It could book without telling the organizer that people hadn't answered or had voted for another option.
- It never spoke up when a plan got stuck.

This branch adds those abilities. As elsewhere in SeatAll, the rules that matter are enforced in code, not in the prompt, and every decision the agent's code makes is logged, so it can be measured.

## What changed

| Commit | Step | Change | Schema |
|---|---|---|---|
| `5f48f42` | S21a | **Decision log.** `app/agents/decisions.py` records each guard, trigger and classifier decision as an `activity_events` row (`type = agent_decision`, with plan, conversation, input, output, confidence, route, latency and model) and as a LangSmith run. Logging never breaks a turn. `decisions(...)` reads them back. | None |
| `99eff8d` | S21b | **`get_plan_status` tool.** It reports RSVP counts, who hasn't answered or voted, vote counts, the leading option, open suggestions and fixed blockers (`no_options`, `no_time`, `pending_rsvps`, `votes_missing`, `vote_tie`, `open_suggestions`). Plan members only. It never reveals who voted for what. | None |
| `07872a1` | S21c | **`cast_my_vote` tool.** The agent records the speaker's own vote ("I vote Alpha"). It takes only an `option_id`: the voter is always the sender, so it can't vote for anyone else. It uses the same rules and vote card as the web vote button. | None |
| `f09c1c7` | S21d | **Booking warnings.** When people haven't answered, or the chosen option isn't the most-voted, the booking confirmation ends with a "Heads up: …". It never refuses, since votes are advisory and the organizer decides. If the warnings change before the organizer says yes, a fresh summary is shown instead of booking. The Book button preview shows the same text. | None |
| `9322fe2` | S21e | **Event-driven nudges.** A background job (`make triggers`) checks open group plans and posts one agent message when a plan reaches a moment the group should hear about. Fixed rules decide when: everyone answered, a vote tie, a clear winner, someone silent for over 24 h, or the plan starting within 24 h while still unsettled. A bell alert goes to the right people. A separate agent writes the message. Its only tool is `get_plan_status` and it has no memory, so a nudge can't change anything. Each plan state fires once, with a 120-minute cooldown and at most 4 nudges per plan. The clock can be fast-forwarded for demos and tests. | **New table `agent_triggers`** (migration `0006`) |
| `5831d17` | S21f | **Reply classifier, in shadow mode.** When the agent has asked someone a question, their next plain message (no @SeatAll) still counts as an answer by the existing regex check, which stays in charge. A second judge can now give its verdict on the same message in the background, and both verdicts are logged for comparison. Off by default. | None |
| `f68a3ff` | S21g | **Jev as a shadow judge.** Jev, TypeSafe AI's hosted classifier, answers one yes/no question per candidate message with a probability. The model is pinned to `jev-1.13.0`. | None |
| `f9c302a` | S21g | **Gemini judge removed.** After the comparison below, the shadow judges are regex and Jev only. Gemini remains the agent's model. | None |

## How the agent speaks in a group chat

1. **When mentioned (@SeatAll).** It always replies. Unchanged.
2. **When the person it just asked answers** without mentioning it. The existing regex decides, unchanged. A shadow judge, if one is on, only logs its own verdict.
3. **New: at key plan moments.** Fixed rules decide, never the model. The message isn't a reply to anyone, so people respond with @SeatAll or the RSVP and vote buttons.

## Things to know

- **The booking confirmation text changed.** For example: *"Book Sync Bistro on Fri Oct 16 at 6:30 PM CDT for 2. A $20 fee applies if cancelled within … hours. Heads up: 1 of 2 haven't answered yet (Beste)."*
- **New migration `0006_agent_triggers`.** One table (`plan_id`, `kind`, `fingerprint`, `fired_at`, `message_id`), unique on `(plan_id, kind, fingerprint)`. It downgrades cleanly and is documented in `docs/DATA_MODEL.md`. Run `make migrate`.
- **A new dependency, `typesafe-sdk==0.7.4`.** It's loaded only when Jev is selected, so the app runs without it or without a key. PyPI also has an unrelated package called `typesafe`: don't install that one.
- **New settings,** all optional and listed in `apps/api/.env.example`:
  - `SEATALL_TRIGGER_PENDING_HOURS`, `SEATALL_TRIGGER_APPROACHING_HOURS`, `SEATALL_TRIGGER_COOLDOWN_MINUTES` and `SEATALL_TRIGGER_MAX_PER_PLAN`: the nudge timings and limits.
  - `SEATALL_REPLY_CLASSIFIER` (`off` by default, or `regex`, `jev`): which shadow judge runs.
  - `JEV_API` and `SEATALL_JEV_MODEL`: the Jev key and model.
- **Booking confirmation never uses a model.** The "is this a clear yes?" check stays a fixed rule.

## Shadow judges: first live comparison

Gemini was measured as a third judge here, then removed: Jev did better, so the shadow judges are now regex and Jev only. Gemini remains the model the agent itself runs on. Each judge answered the same question: "SeatAll asked something; is this plain message a reply to it?" There were 12 scripted cases, labelled by hand.

| Judge | Correct | Median time | Slowest |
|---|---|---|---|
| Regex (decides today) | 8/12 | 0 ms | 0 ms |
| Gemini Flash-Lite | 9/12 | 539 ms | 2,088 ms |
| **Jev `jev-1.13.0`** | **10/12** | **117 ms** | **159 ms** |

- **The regex fails where meaning matters.** It took "chatting with Beste about something else", "lol did you see the game last night" and "Maya are you still coming?" as answers. It missed "Lmk your number so I can hold the table".
- **Only Jev got "Maya are you still coming?" right**: someone talking to a friend in the middle of a booking question.
- **Both models wrongly took "great" and "thanks!" after "Booked!" as replies.** But Jev was unsure (0.74 and 0.59) where Gemini was sure (0.90). Every true reply scored 0.85 or higher on Jev, so with a 0.8 cut-off Jev gets all 12 right. Gemini's scores stay between 0.8 and 1.0 whether it's right or wrong, so no cut-off helps it.
- **Cost:** a Jev call uses about 311 input tokens. Its public pricing isn't clear yet.

**This is an early signal, not proof.** The set is small and hand-labelled, and the 0.8 cut-off was chosen after seeing these results. That's why the regex stays in charge.

## Tests

- **About 40 new tests,** in `tests/db/` (against real Postgres) and as pure-rule tests in `tests/`.
- **Full suite: 381 passed, 1 failed.** The failure is `tests/db/test_chat.py::test_history_pages_backwards_in_order`, which **also fails on clean master**: it depends on test order, so it's not caused by this branch.
- **Live checks with the real services:**
  - The nudge writer (Gemini) posted a correct message that stuck to group totals.
  - Gemini and Jev, run as judges, returned the verdicts shown above.

## How to try it

```
make migrate                                  # applies 0006
make seed
make triggers ARGS="once --advance-hours 25"  # one pass, as if a day had passed
```

To collect shadow verdicts on real chats, set `SEATALL_REPLY_CLASSIFIER=jev` in `apps/api/.env`.

## Known limitations

- **The web Book button doesn't re-check the warnings when Confirm is clicked.** The click counts as the person's own confirmation, as before.
- **A nudge is sent at most once.** If posting fails after the trigger is recorded, that nudge is lost rather than repeated.
- **A nudge resets the agent's view of recent chat.** It counts as the agent's latest reply, so the next @SeatAll run only sees messages posted after it.
- **Jev is an outside dependency.** It's hosted only and in early access, and it needs an API key. Without one, the Jev judge simply stays off.
