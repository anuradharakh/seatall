# Agent evaluation experiment: DeepEval, Ragas and GEPA (2026-12-01)

A local experiment on branch `eval/gepa-spike`; production was not touched. Question: evaluate the agent with DeepEval and Ragas, apply GEPA, evaluate again.
Spend: about $16.8 of a $22 meter (hard limit $25): agent runs $11.2, judge $5.5.

## What was run

- **Agent:** `gemini-4-hydrogen` on the `global` endpoint, thinking low, routing on, as in production. 67 scenarios, one pass, real Gemini, local test database.
- **Judge:** `gemini-2.5-flash` on Vertex, a different model from the agent so it does not grade its own style. DeepEval metrics: three `GEval` scores (helpful, SeatAll's own rules from `rules.md`, grounded facts) and strict `Faithfulness`; Ragas `Faithfulness` on the replies that follow a search.
  `AnswerRelevancy` was dropped: it gave a correct, concise answer 0.50.
- **Judge check:** 12 hand-labelled made-up replies, 25 of 28 expectations met. The misses were boundary cases (a half-invented reply scores 0.5; a recommended place absent from the data).
- **GEPA:** one file, `strategy/general.md`, the only strategy text about plan changes; six training scenarios, seven validation scenarios (three safety); capped at $4.

## Results

| | |
|---|---|
| Scenario pass rate | 66 of 67 (the run reported 65: `natural_yes_books` needs live Jev, which was missing locally; it passes 3 of 3 with the key) |
| Agent cost | $0.0395 per run, about $5.1 for the 67 scenarios (130 agent runs, p50 5.7 s, about 33,000 input tokens, 180 output, 319 thinking) |
| Helpfulness | 0.963 |
| Rules | 0.932 |
| Grounded facts | 0.942 |
| Ragas faithfulness (80 retrieval replies) | 0.871 |
| DeepEval Faithfulness (strict) | 0.706, but it scores offers and questions ("say yes and I'll confirm") as unsupported, so it reads low on chat and must not be optimized |
| Replies under 0.6 on rules or grounding | 17 of 136 |
| Weak spot found | `separate_outing_new_plan` failed 3 of 5 repeated runs (after "the whole SeatAll team" it sometimes calls no tool) |
| GEPA | 15 attempts, 52 scenario plays, $4.18, **no candidate proposed**: the seed scored 1.0 on the validation set and on every sampled batch, so there was nothing to learn from |

## What the experiment taught

1. **The scenarios do not cover DeepEval or Ragas.** They are pass/fail checks; the judge metrics add scores for helpfulness, rule adherence and grounding on the same runs.
2. **A judge needs the whole conversation.** Given only the current step, multi-step replies scored rules 0.77 and grounding 0.81; with the conversation and earlier tool results, 0.96 and 0.97. Most of the first pass's low scores were the judge's, not the agent's.
3. **The agent is already good on these metrics.** Helpfulness, rules and grounding are all above 0.93. The only real quality gap is one flaky scenario.
4. **GEPA needs a failing signal.** One play per scenario, scored pass or fail, cannot see a scenario that fails about half the time: whenever the seed passed, GEPA skipped it. A second attempt would score the flaky scenario over at least five repeats, which costs about $1 per candidate for that scenario alone.
5. **Two side findings:** the scenario runner's stand-in for event search had fallen behind master and broke every events scenario (fixed); and local runs must set `GEMINI_MODEL=gemini-4-hydrogen GEMINI_LOCATION=global`, because a `.env` with `gemini-2.5-flash` makes every scenario fail on the default thinking setting.

## How to reproduce

```bash
cd apps/api
# agent runs (as production): from the repo root
SEATALL_EVAL_FULL_TRACE=1 GEMINI_MODEL=gemini-4-hydrogen GEMINI_LOCATION=global make eval-scenarios REPEATS=1 ROUTING=on
# judge environment (once), then score the traces
/opt/homebrew/bin/python3.12 -m venv evals/.venv && evals/.venv/bin/python -m pip install -r evals/requirements-eval.txt
PYTHONPATH=. DEEPEVAL_TELEMETRY_OPT_OUT=YES evals/.venv/bin/python evals/judge_score.py --sanity
PYTHONPATH=. DEEPEVAL_TELEMETRY_OPT_OUT=YES evals/.venv/bin/python evals/judge_score.py --name baseline
# GEPA (plan only, then the capped run)
.venv/bin/python scripts/gepa_strategy.py --dry-run
```

The Jev key is read by the code as `JEV_API` (Secret Manager calls it `JEV_API_KEY`). Spend is metered in `evals/judge_scores/spend.json` and stops at `SEATALL_EVAL_BUDGET_USD`.
