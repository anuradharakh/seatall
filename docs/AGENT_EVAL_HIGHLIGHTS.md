# Agent evaluation: highlights (DeepEval, Ragas, GEPA), 2026-12-01

Local experiment on branch `eval/gepa-spike`; production was not touched. Details and how to rerun: [`AGENT_EVAL_EXPERIMENT.md`](./AGENT_EVAL_EXPERIMENT.md).
Total spend about $16.8 (agent runs $11.2, judge $5.5) of a $25 hard limit.

## 1. The agent that was evaluated

| Item | Value |
|---|---|
| Agent type | **ReAct agent**: LangGraph `create_react_agent` (`app/agents/orchestrator.py`) |
| Model | **Gemini 4 Hydrogen** (`gemini-4-hydrogen`) on Vertex AI, `global` endpoint, thinking level low |
| Tools | 26 tools bound in the evaluated runs (routing on); confirmations, booking and cancel are enforced in code, not by the model |
| Memory | one LangGraph `PostgresSaver` thread per plan; plan facts re-read from the database each turn |
| Side models | Jev (TypeSafe AI) for routing, the speak gate and the "smarter yes" check |
| What was run | 67 end-to-end scenarios, one pass, routing on, real Gemini, local test database |
| Judge (not the agent) | **Gemini 2.5 Flash**, a different model so the judge does not grade its own style |

## 2. GEPA: before and after

| | Before GEPA (the current prompt) | After GEPA | Comment |
|---|---|---|---|
| Scenario accuracy, all 67 | **66 of 67 = 98.5%** (the run reported 65 = 97.0%; see the Jev note) | **unchanged** | No candidate prompt was produced, so nothing changed |
| GEPA validation set (7 scenarios: the target, 3 safety, 3 others) | 7 of 7 = 100% | unchanged | The seed was already perfect on it |
| Target scenario `separate_outing_new_plan` | **2 of 5 = 40%** over repeated plays (it sometimes calls no tool after "the whole SeatAll team") | unchanged | The only real weak spot found |
| Cost per agent run | $0.0395 (about 33,000 input tokens, 180 output, 319 thinking) | unchanged | A length cap kept any candidate within 20% of the seed's size |
| Median time per run | 5.7 s | unchanged | |

| Change we added | Yes / No | Why |
|---|---|---|
| New text in the agent's prompt (`strategy/general.md`) | **No** | GEPA made 15 attempts (52 scenario plays, $4.18) and proposed **nothing**: every sampled batch passed, so it skipped reflection. One pass/fail play cannot see a scenario that fails about half the time. A change was not required by the data. |
| Change to production code or to any deployed service | **No** | Not needed, and the experiment was local only |
| Evaluation tooling (scorer, judge wrapper, spend meter, GEPA harness, optional full trace) | Yes | Eval-only, off by default, nothing deployed |
| Fix to the scenario runner's events stand-in | Yes | It had fallen behind master and broke every events scenario |

**To make GEPA useful next time:** score the flaky scenario over at least five repeats (about $1 per candidate for that scenario) so the failure is visible.

## 3. Ragas

Only **one** Ragas metric was run: **Faithfulness**, on the 80 replies that follow a search or memory lookup (events, venues, memory). Judge: Gemini 2.5 Flash.

| Metric | How it works | Score | Why we got it | Comment |
|---|---|---|---|---|
| **Faithfulness** | Splits the reply into claims and checks each against what the agent was given (tool results, plan block, conversation so far). Score = supported claims / all claims | **0.871** (n=80): 33 replies = 1.0, 36 = 0.7 to 0.99, 10 = 0.4 to 0.69, 1 below 0.4 | Most replies repeat tool results accurately. The lowest ones contain offers and policy statements ("let me know if you'd prefer another neighborhood", "only the organizer can book") or a window from the group's usual times that is not spelled out in the data the judge saw | Healthy. The low tail is mostly wording the judge cannot find in the context, not invented venues |
| ResponseRelevancy | Not run | none | Needs an embedding model wrapper; we used a custom helpfulness score instead | Not needed for the demo |
| ContextPrecision / ContextRecall | Not run | none | Need reference answers, which we do not have | Would need a labelled gold set |

On the 12-reply judge check, Ragas gave a grounded reply 0.83 to 1.0, an invented price 0.0, and a recommended place not in the data 0.33.

## 4. DeepEval Faithfulness (strict mode)

| Item | Value |
|---|---|
| What it measures | Share of claims in the reply supported by the retrieval context; in strict mode, claims that are neither supported nor contradicted also count against it |
| Score | **0.706** (n=60 first-message replies: 15 = 1.0, 16 = 0.7 to 0.99, 24 = 0.4 to 0.69, 5 below 0.4) |
| Why it is low | The judge counts **any statement not literally in the context** as unfaithful: dates and times the server worked out ("Wednesday, Dec 2" when the plan block says "When: not set yet"), creative suggestions (dishes for a potluck), descriptions of what the agent will do or offers, and a few real mistakes (one reply called a plan "confirmed" while its status was "planning"). 29 of 60 replies scored under 0.7 |
| Is it the agent or the judge? | Mostly the judge's strictness. 24 of the 29 low replies contain a question or an offer, but so do 26 of the 31 high ones, so wording alone does not explain it. The one clear real error is the "confirmed" status |
| What to improve (agent) | State only tool-derived facts as facts; phrase ideas as suggestions; never state a plan status the plan block does not give; keep computed dates tied to a tool result |
| What to improve (the evaluation) | Give the judge the system prompt, the current date and the tool descriptions, so computed dates and instructed behaviour are recognised; score only factual claims (the custom *grounded facts* metric did this: **0.942**); do not use strict Faithfulness as an optimization target, because it rewards a reply that says less |

Other DeepEval scores, same replies: helpfulness **0.963**, SeatAll rules **0.932**, grounded facts **0.942**. `AnswerRelevancy` was dropped: it gave a correct, concise reply 0.50.

## 5. How this compares with production practice

| Practice at companies running agents | What we did | Gap |
|---|---|---|
| Offline golden set and scenario suite, run on every change | 67 scenarios, hard pass/fail checks | Not yet a gate on every pull request |
| LLM-as-judge for quality, validated against human ratings | Gemini judge, checked on 12 made-up replies | No human-rated gold set; no second judge family |
| Repeats and confidence intervals (agents vary run to run) | One pass; repeats only on two scenarios | Needs 3 to 5 repeats |
| Online monitoring: traces, sampled production replies scored by the judge, user thumbs up or down | None yet (no pilot users) | After the pilot starts |
| Canary and A/B releases, shadow mode for a new prompt or model | Not done | Cloud Run revisions already allow a no-traffic test address |
| Failures from production become new tests | The Beste and Alberto bug reports already became scenarios | Keep doing it |
| Safety gates that can never regress | 9 safety scenarios must pass 100% | Done |
| Cost and latency tracking per run | $ per run, seconds, tokens | Done |

## 6. Open items

| Item | Status |
|---|---|
| Jev key | The full baseline ran **without** a valid Jev key (the app reads `JEV_API`; `.env` had `JEV_API_KEY`). Only `natural_yes_books` depends on it: **3 of 3 pass with the key**. The GEPA runs used the key. A clean rerun of the booking and yes scenarios with the key is recommended (about $1.6) |
| Token cost comparison | Before and after GEPA is moot (no change). The useful comparison is the same 67 scenarios on `gemini-2.5-flash` (about 5 times cheaper per token): about $1 |
| Another full set of runs | Not recommended: a full pass costs about $5 plus about $4 to judge it, which is the whole remaining budget |
