# SeatAll — Agent Design: ReAct vs Deterministic

**Related:** [`ARCHITECTURE.md`](./ARCHITECTURE.md) §5 (agent graph), [`DATA_MODEL.md`](./DATA_MODEL.md).

SeatAll uses both styles. The difference is **who decides the next step**:

- **ReAct** — the LLM decides, in a loop: reason → call a tool → read the result → repeat.
- **Deterministic** — our Python code decides, using the plan's stage and rules.

---

## 1. Today's code (POC)

The repo currently has a pure version of each.

| | Deterministic pipeline (default) | ReAct agent (only with `SEATALL_USE_AGENT=true`) |
|---|---|---|
| Files | `apps/api/app/agents/graph.py` + `nodes/` | `apps/api/app/agents/orchestrator.py` + `tools.py` |
| Who picks the next step | Code — fixed order, one branch after intent | Gemini, using LangGraph's `create_react_agent` |
| Where the LLM is used | Reading intent, writing the reply | Everything, including the order of steps |
| Where booking rules live | Node order | A 60-line prompt (`prompt.py`), plus a code check inside `book_reservation` |
| Weakness | Rigid — runs every step every turn | Unpredictable; 4–7 LLM calls per turn; the model writes the venue details it books |

The ReAct path's tools are already deterministic code (`resolve_participants`, `check_availability`, `search_restaurants`, `rank_venues`, `check_table_availability`, `book_reservation`). Only the choice of which tool to call next belongs to Gemini.

---

## 2. Target design — deterministic workflow, ReAct in one place

```
load_context      CODE    load plan, people, preferences, memories
understand        LLM     message → structured PlanUpdate (extraction only, no decisions)
apply_update      CODE    merge, validate, clear stale data, set stage
route             CODE    choose next step from stage + missing info
 ├ ask_missing    LLM     write the question
 ├ prepare        CODE    resolve people ("which Sam?"), pick area, check calendars
 ├ explore        ReAct   Gemini ⇄ {search_venues, search_events, rank_venues}, max 3 rounds
 ├ open_vote      CODE    send vote card, wait for majority
 ├ select         CODE    check table → 5-minute hold
 ├ confirm        CODE    wait for the host's button (interrupt)
 └ book           CODE    book — never callable by the LLM
respond           LLM     write the reply from structured results
persist           CODE    save rows, send live updates
```

### Why ReAct only in `explore`

Searching is the one step that's truly open-ended — e.g. "nothing vegetarian near Hyde Park → widen the area → try Thai → re-rank with everyone's budget". The model benefits from deciding what to try next. It is bounded:

- Only search and rank tools are available — no booking tools.
- At most 3 rounds per run.
- Every result is saved as a candidate with a real `place_id`, so the model can't invent a venue.

### Why everything else is deterministic

Stages, voting, booking holds, the host-only check and booking are **rules, not judgement calls**. In code they behave the same every run, can be unit-tested, and can't be talked around by a prompt.

---

## 3. LLM calls per turn

| Turn type | LLM calls |
|---|---|
| Question / chit-chat | 2 (`understand` + `respond`) |
| New plan with search | 3–5 (`understand` + 1–3 `explore` rounds + `respond`) |
| Button tap (vote, confirm) | 1 (`respond`) |
| Today's pure ReAct agent | 4–7 |

---

## 4. Summary

| Step type | Style | Examples |
|---|---|---|
| Understanding messages | LLM (structured output, no decisions) | `understand` |
| Writing text | LLM | `ask_missing`, `respond` |
| Open-ended search | **Bounded ReAct** | `explore` |
| Rules and money-adjacent actions | **Deterministic code** | `route`, `prepare`, `open_vote`, `select`, `confirm`, `book`, `persist` |
