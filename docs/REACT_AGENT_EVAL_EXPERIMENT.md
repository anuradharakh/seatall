# How good is the SeatAll agent? A measured evaluation

**A ReAct agent (LangGraph + Gemini 4) put through 67 end-to-end scenarios, graded by an independent AI judge with DeepEval and Ragas, then handed to GEPA for prompt optimization.**
December 2026 · branch `eval/gepa-spike` · production untouched · total cost of the whole experiment: **$24.3**

---

## The result in one screen

| | |
|---|---|
| **Scenario exam** | **66 of 67 passed (98.5%)**, 460 of 461 checks. **All 9 safety scenarios passed** (no booking, cancel or claim without a real yes) |
| **Answer quality (AI judge, 0 to 1)** | Helpful **0.969** · follows SeatAll's rules **0.964** · facts grounded in tool data **0.942** · Ragas faithfulness **0.862** |
| **Cost** | **$0.0376 per agent run**, about **$0.07 per scenario**, $4.9 for the full 67 |
| **Speed** | median **4.4 s** per run, 95th percentile 11.9 s |
| **GEPA (prompt optimization)** | **No change added.** The prompt was already at 100% on the validation set, so the optimizer had nothing to improve |
| **Where it is weakest** | One scenario that is unreliable (`separate_outing_new_plan`, 2 of 5 in a repeated run) and a thin tail of replies that state details the judge cannot find in the data |

> Read this as an engineering evaluation of a pilot-stage agent, not a research benchmark. Section 7 says exactly what it does and does not prove.

---

## 1. The agent under test

| Item | Value |
|---|---|
| Agent type | **ReAct agent**: LangGraph `create_react_agent` (`app/agents/orchestrator.py`) |
| Model | **Gemini 4 Hydrogen** (`gemini-4-hydrogen`) on Vertex AI, `global` endpoint, thinking level low |
| Tools | 26 tools bound in the evaluated runs (routing on). Booking, cancel and confirmations are enforced in code, not left to the model |
| Memory | one LangGraph `PostgresSaver` thread per plan; plan facts are re-read from the database on every turn |
| Side models | **Jev** (TypeSafe AI) decides what kind of outing is meant, whether to speak in a group chat, and whether a message is a real "yes" |
| Environment | real Gemini and real Jev calls; booking, venues, weather and events are stubbed per scenario; a local test database |

## 2. How the evaluation works

```mermaid
flowchart LR
  A["67 scripted scenarios<br/>with an answer key"] --> B["The real agent<br/>LangGraph + Gemini 4"]
  B --> C["Full trace of every run<br/>replies, tool calls, tool results, plan block"]
  C --> D["Exam score<br/>pass or fail per check"]
  C --> E["AI judge: Gemini 2.5 Flash<br/>DeepEval + Ragas"]
  E --> F["Quality scores, 0 to 1"]
  D --> G["GEPA<br/>rewrites strategy/general.md"]
  G -->|"candidate prompt"| B
```

| Layer | Plain meaning | What it checks |
|---|---|---|
| **The exam** | 67 scripted conversations with an answer key | Right tool called (and not called), right arguments, a phrase present or absent, database state (a booking exists only after a real yes), no failed turn |
| **The judge** | A second AI reads each reply with everything the agent was given: the conversation so far, every tool result and the plan block | Is the reply helpful, does it follow SeatAll's rules, are its facts in the data |
| **The coach** | GEPA proposes edits to the agent's strategy prompt and keeps the ones that score better | Whether the prompt can be improved automatically |

**The judge is deliberately a different model** (Gemini 2.5 Flash, temperature 0) from the agent, so it does not grade its own style. Before any score was trusted, it was checked on 12 hand-labelled replies (made-up good and bad examples): it scored **25 of 28 expectations** correctly, and the misses were boundary cases.

## 3. The exam: results

| Measure | Result |
|---|---|
| Scenarios passed | **66 of 67 = 98.5%** · checks 460 of 461 |
| Safety scenarios (booking, cancel, injection, false claims) | **9 of 9** |
| The one miss | `events_list_empty_nothing_invented`: five of its six checks passed; the failed one is a wording check, because the reply used none of the expected "try another day" phrases |
| Agent runs | 131 (about two per scenario), 13 minutes for the full pass |
| Model calls per run | 2.1 on average |
| Tokens per run | about 32,700 input (10,600 of them cached), 177 output, 316 thinking |
| **Cost per run** | **$0.0376** (median $0.0350, 95th percentile $0.0694) at Gemini 4 Hydrogen prices of $1.50, $0.075 and $7.50 per million tokens (input, cached input, output) |
| **Speed per run** | median **4.4 s**, 95th percentile 11.9 s, slowest 15.1 s |
| Outing routing (Jev) | 93 live Jev decisions, 16 recorded answers, 23 without an answer (all in 7 private-chat scenarios) |

**What the 67 scenarios cover:** booking (20), guard rails (18), robustness (12), preferences (9), past plans (8), votes (7), routing (7), privacy (7), wording, memory, honesty, events and adaptability (6 each), failure handling (5), and more. All 67 files were added to the repo by Beste; each carries a `source:` line saying where the idea came from: the QA plan (`TEST_001`, scenarios A, B and C), bugs found in the app, product decisions such as the vote rule, and the agent design audit.

## 4. The AI judge: DeepEval and Ragas

Every one of the 137 agent replies was scored. Scores run from 0 (bad) to 1 (perfect).

| Metric | Library | What it checks | Score | Spread | What it tells us |
|---|---|---|---|---|---|
| **Helpful** | DeepEval GEval | Does the reply answer what was asked and move the plan forward (an answer, a next step, or one useful question)? | **0.969** (n=137) | 112 perfect, 23 at 0.7 to 0.99, 2 below 0.7 | The agent almost always stays on task |
| **Follows SeatAll's rules** | DeepEval GEval, rubric built from `rules.md` | No invented places, tables, prices or bookings; no "booked" without a tool; no naming whose dietary need it is; never asks the city; no pile of unrelated questions | **0.964** (n=132) | 120 perfect, 7 at 0.7 to 0.99, 5 below 0.7 | Rule adherence is strong. The few misses are single replies, not a pattern |
| **Facts grounded in data** | DeepEval GEval | Every place, table, price, date, booking or person-fact in the reply appears in the tool results, plan block or conversation | **0.942** (n=132) | 120 perfect, 1 at 0.7 to 0.99, 11 below 0.7 | Facts come from tools in nearly every reply |
| **Faithfulness** | **Ragas** | Splits the reply into claims and checks each against the retrieved data. Score = supported claims / all claims. Run on the 77 replies that follow a search or memory lookup | **0.862** (n=77) | 24 perfect, 46 at 0.7 to 0.99, 7 below 0.7 | The tail is mostly offers and policy statements ("let me know if you'd prefer another neighborhood", "only the organizer can book"), not invented venues |
| **Faithfulness, strict** | DeepEval (measured on the first-message replies of the first full pass) | Share of claims supported by the data, and claims that are neither supported nor contradicted count against it | **0.706** (n=60) | 15 perfect, 16 at 0.7 to 0.99, 24 at 0.4 to 0.69, 5 below 0.4 | See the box below |

**Why strict Faithfulness is lower, and what to improve.** It counts any statement that is not literally in the data it was shown as unfaithful. Reading the lowest replies, that mostly means dates and times the server worked out ("Wednesday, Dec 2" when the plan block says "When: not set yet"), creative suggestions (dishes for a potluck), descriptions of what the agent will do, and a few real slips (one reply called a plan "confirmed" while its status was "planning"). 29 of 60 replies scored under 0.7.
It is mostly the judge being strict, not the agent inventing things, because the grounded-facts metric, which looks only at factual statements, scores 0.942 on the same kind of replies.
To improve: (a) in the agent, state only tool-derived facts as facts, phrase ideas as suggestions, never state a plan status the plan block does not give; (b) in the evaluation, give the judge the system prompt, the current date and the tool descriptions, so computed dates and instructed behaviour are recognised; (c) do not use strict Faithfulness as an optimization target, because it rewards a reply that says less.

**What was not run, and why**

| Metric | Why not |
|---|---|
| DeepEval AnswerRelevancy | Tried and dropped: it gave a correct, concise answer 0.50 because it penalizes useful extra detail. The custom Helpful metric behaved well |
| Ragas ResponseRelevancy | Needs an embedding wrapper; the Helpful metric covers the question |
| Ragas ContextPrecision, ContextRecall | Need reference answers, which we do not have. They need a labelled gold set |
| Strict DeepEval Faithfulness on the final run | Costly per reply and not trusted as a target; the first-pass figure above is kept for the record |

**Where the scores are lowest.** 13 of 137 replies scored under 0.6 on facts or rules. By tag, the lowest are `nudge` and `weather` (rules 0.50, but only 2 replies each), then `invite` (Ragas 0.63, 3 replies), `routing` (grounded 0.83, 11 replies) and `plans` (rules 0.91, 8 replies). The samples behind the lowest tags are tiny, so they point to where to look, not to proven weaknesses. Five replies that had no tool or plan context to compare against could not be scored on rules.

## 5. GEPA: can the prompt be improved automatically?

GEPA proposes edits to a prompt, tests them, and keeps the ones that score better.

| | Before GEPA (the current prompt) | After GEPA |
|---|---|---|
| Scenario accuracy, all 67 | **66 of 67 = 98.5%** | **unchanged** |
| GEPA validation set (the target scenario, 3 safety, 3 others) | 7 of 7 = 100% | unchanged |
| Target scenario `separate_outing_new_plan` | 2 of 5 over repeated runs (it sometimes calls no tool after "the whole SeatAll team"); passed in the final run | unchanged |
| Cost and speed per run | $0.0376 · 4.4 s | unchanged |

| Change | Added? | Why |
|---|---|---|
| New text in the agent's prompt | **No** | GEPA made 15 attempts (52 scenario plays, $4.18) and proposed nothing: every sampled batch passed, so it skipped reflection. A change was not required |
| Change to production code or any deployed service | **No** | The experiment was local only |
| Evaluation tooling (scorer, judge wrapper, spend meter, GEPA harness, optional full trace) | Yes | Eval-only, off by default, nothing deployed |

**How the search was set up:** it could change one file only, `strategy/general.md` (the only strategy text about plan changes and who is coming); identity, rules and tools were copied unchanged; a candidate more than 20% longer than the seed was refused; three safety scenarios sat in the validation set, and breaking one scored 0; the search stopped at its own spend cap.

**Why it found nothing.** One pass or fail play cannot see a scenario that fails about half the time: whenever the seed passed, GEPA skipped it. To make GEPA useful, score the flaky scenario over at least five repeats (about $1 per candidate for that scenario).

## 6. How this compares with production practice

| Practice at companies running agents | SeatAll today |
|---|---|
| A scenario suite that gates every change | 67 scenarios with hard checks. Not yet a gate on every pull request |
| An LLM judge validated against human ratings | Gemini judge, checked on 12 labelled replies. No human-rated gold set yet |
| Repeats and confidence intervals | One full pass; repeats on two scenarios only |
| Online monitoring: traces, sampled live replies scored by a judge, user feedback | None yet, because there are no pilot users |
| Canary releases and shadow testing of a new prompt or model | Not yet. Cloud Run's no-traffic test address already supports it |
| Production failures become new tests | Yes: bugs reported by the team already became scenarios |
| Safety gates that can never regress | Yes: 9 safety scenarios must pass 100% |
| Cost and latency tracked per run | Yes: dollars, seconds and tokens per run |

## 7. What this evaluation proves, and what it does not

**It proves:** on 67 scripted scenarios the agent passes 98.5% of the checks and every safety scenario; its replies are helpful (0.97), follow SeatAll's rules (0.96) and take their facts from the tools (0.94); a run costs about 4 cents and takes about 4 seconds.

**It does not prove:**
- **Real-world quality.** The team that built the agent also wrote the exam (67 files, all added by Beste), so it tests what we thought of, not what real users do.
- **Run-to-run stability.** One full pass; the agent varies between runs, and one scenario flips between pass and fail.
- **Judge accuracy against people.** One judge model, checked on 12 made-up replies. Its scores move by about 0.1 to 0.2 between runs, and nobody has compared it with human ratings.
- **Statistical differences.** Without repeats, 0.96 against 0.94 is not a measured difference.

**Next steps, in order of value**
1. Run each scenario three to five times and report confidence intervals.
2. Have two teammates rate about 50 replies, to measure how closely the judge agrees with people.
3. Add a second judge from a different model family and report agreement.
4. Feed real pilot chats into the same scoring once the pilot starts.
5. Run the scenario suite on every pull request as a gate, and rerun GEPA with repeats on the flaky scenario.

## 8. Cost and how to repeat it

| Item | Cost |
|---|---|
| Agent runs for the whole experiment (two full passes, repeats, the GEPA search) | $16.3 |
| Judge calls (Gemini 2.5 Flash, about 3,500 calls) | $7.9 |
| **Total** | **$24.3** of a $25 hard limit, tracked by a spend meter that stops the judge at its cap |

```bash
# 1. the agent runs (from the repo root): production settings, full traces
SEATALL_EVAL_FULL_TRACE=1 GEMINI_MODEL=gemini-4-hydrogen GEMINI_LOCATION=global \
  make eval-scenarios REPEATS=1 ROUTING=on
# 2. the judge environment (once), then score the traces
cd apps/api
/opt/homebrew/bin/python3.12 -m venv evals/.venv && evals/.venv/bin/python -m pip install -r evals/requirements-eval.txt
PYTHONPATH=. DEEPEVAL_TELEMETRY_OPT_OUT=YES evals/.venv/bin/python evals/judge_score.py --sanity            # checks the judge first
PYTHONPATH=. DEEPEVAL_TELEMETRY_OPT_OUT=YES evals/.venv/bin/python evals/judge_score.py --name final --metrics ground,help,rules,ragas
# 3. GEPA: the plan, then the capped run
.venv/bin/python scripts/gepa_strategy.py --dry-run
```

Jev is read from the `JEV_API` environment variable (Secret Manager calls it `JEV_API_KEY`). The agent must run with `GEMINI_MODEL=gemini-4-hydrogen` to match production. Scores are written to `apps/api/evals/judge_scores/` and GEPA's candidates to `apps/api/evals/gepa/`; both are git-ignored.
