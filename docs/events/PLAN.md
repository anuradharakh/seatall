# SeatAll — Events Scout: two agents talking over A2A (Grok-powered)

**Status:** Plan, spike steps 0.1 to 0.3 passed. **The build in section 5 is superseded by [`DESIGN.md`](./DESIGN.md)** (multi-source ingest into Postgres, retrieval by the Scout, live Grok as a fallback); sections 1 to 4 and 6 to 9 still hold. Branch `grok-agent-integration` (cut from `master`; nothing lands on `master` until the team reviews a PR).
**Related:** [`STEPS.md`](./STEPS.md) (the checklist) · [`ARCHITECTURE.md`](../ARCHITECTURE.md) · [`AGENT_DESIGN.md`](../AGENT_DESIGN.md) · [`ROLLOUT_PLAN.md`](../ROLLOUT_PLAN.md) (step S17b).

## 1. Goal

SeatAll's ReAct agent (Gemini) finds restaurants but not things to *do*. For the demo we want a clear "wow" moment: when a group asks "what's happening this Saturday?", SeatAll asks a **second agent, the Scout (Grok, with real-time web and X search)**. The two agents exchange a short conversation that is **shown in the group chat**, and the events the Scout finds become **options people vote on**, each with a **Get tickets** link.

Decided: Grok (xAI) powers the Scout · the exchange is a visible card in the chat · events are options with Vote and a link (no in-app booking).

## 2. What the research found (2026-10-11)

- **A2A (Agent2Agent) is real and mature.** An open protocol started by Google and now under the Linux Foundation; v1.x is stable in 2026. The official Python SDK (`a2a-sdk`) has both client and server, JSON-RPC over HTTP and SSE streaming. Core ideas:
  - an **Agent Card** at `/.well-known/agent-card.json` that says who an agent is and what it can do;
  - **Tasks** with states (`working`, `input-required`, `completed`, `failed`, ...) and **Artifacts** as results;
  - multi-turn messages (an agent can stop at `input-required` and ask a question).
  Several guides warn that 2025 tutorials are out of date (the card path and format changed): follow the current official docs.
- **xAI/Grok does not officially speak A2A.** Only an unofficial community wrapper exists (v0.1, no streaming). xAI's own protocol work is ACP for coding agents. What Grok does offer is server-side **`web_search` and `x_search` tools** through an OpenAI-compatible Responses API (`https://api.x.ai/v1/responses`, key `XAI_API_KEY`), with citations. Web search is roughly $5 per 1,000 calls; X search is billed per post fetched. Check current prices and model names before building.
- **LangGraph/LangChain has no built-in open-source A2A client.** Calling a remote A2A agent from our ReAct agent takes a small tool that uses the SDK client (fetch the card, send a message, read the task). The official `a2a-samples` repository has a LangGraph example.

Sources: [A2A project](https://github.com/a2aproject/A2A) · [a2a-python SDK](https://github.com/a2aproject/a2a-python) · [A2A with LangGraph (streaming and multi-turn)](https://a2a-protocol.org/latest/tutorials/python/7-streaming-and-multiturn/) · [xAI tools overview](https://docs.x.ai/developers/tools/overview) · [xAI web search](https://docs.x.ai/developers/tools/web-search) · [xAI X search](https://docs.x.ai/developers/tools/x-search) · [unofficial grok-a2a](https://github.com/estesadvisory/grok-a2a).

## 3. Options considered

| Option | What it is | Verdict |
|---|---|---|
| A. Direct xAI call as a tool | A `search_events` tool calls Grok's API | Simplest, but it is a tool call, not two agents talking |
| **B. A2A (recommended)** | Our own small **Scout service** exposes an A2A server; Grok does the searching inside it; SeatAll's agent calls it through an A2A client tool | Genuinely agent to agent over an open standard; fits our service-per-concern design; the Agent Card, task states and a real clarifying question (`input-required`) make the demo honest |
| C. MCP server for events | The standard for exposing *tools* | Right for tools, not for agents conversing |
| D. In-process LangGraph supervisor with Grok as a second model | Two models in one process | Easy, but no protocol and nothing to show on the wire |
| E. Community `grok-a2a` adapter | Unofficial wrapper | Don't depend on a v0.1 community package |

## 4. Spike first (time-boxed, with pass/fail exits)

Not open-ended research. The first day on the branch answers the few things that could sink the plan:

1. `a2a-sdk` 1.x installs next to our FastAPI/Starlette/LangGraph versions (Python 3.12), and a hello-world server and client talk to each other.
2. With a real `XAI_API_KEY`: the Responses API with `web_search` and `x_search` returns events with citations for "Chicago this Saturday". Record the working model name, latency (target under 40 s), cost per call and how reliably it returns JSON.
3. A LangGraph tool can call an A2A server and read the task result and history.

If 1 or 2 fails, fall back to option A (same Scout code without the A2A wrapper) and tell the team.

## 5. Build (superseded: see DESIGN.md and STEPS.md; kept for the original reasoning)

- **E1. Scout service `apps/scout`.** New service (own venv, port 8100, Makefile target, like `apps/fake_booking`). An A2A server with an Agent Card ("SeatAll Events Scout", skill: find events). Its executor calls `scout_service.ask()` (xAI Responses API with `web_search` + `x_search`, strict JSON). Safety: keep only events with an `https` URL that also appears in the API's citations; cap sizes; treat all text as untrusted. If the brief lacks a date or area, it replies **`input-required`** with a question. Service key like the booking service. Tests use a faked xAI response and the SDK's in-process client.
- **E2. A2A client tool in the backend.** `search_events` in `apps/api/app/agents/tools.py` (added to `ALL_TOOLS`) and `app/services/scout_client.py` (fetch card, send message, answer an `input-required` from the plan's facts, one follow-up, hard timeouts, cooldown). The brief carries aggregates only (date window, area, interests, budget tier, party size, dietary set): never names or one person's profile. If the key or the service is missing, it returns `unavailable` and the agent carries on with restaurants.
- **E3. Events as options.** Migration `0006` (`plan_options.source` allows `scout`; `messages.card_type` allows `agent_exchange`; reversible). Generalise `save_options` (source and external id) in `persistence/plans.py`. Event snapshot: `{kind: "event", start_at, venue, url, price_text, citations}`. `booking_flow` refuses to "book" an event option. The prompt and `runner._step_for_tool` mention the tool.
- **E4. Visible exchange and event cards (web).** The tool returns the A2A task history as an `exchange`. `agent_runner.run_for_message` posts an immediate system line ("SeatAll is asking its events scout…") and saves the exchange as an `agent_exchange` card before the reply. New `AgentExchangeCard` in `GroupChatScreen.tsx` (SeatAll and Scout avatars, bubbles, source chips, collapsible, shows the Agent Card name and task states). `OptionsCard` shows date, venue and **Get tickets** for events and hides Book for them.
- **E5. Docs and live check.** ARCHITECTURE (fourth service, a sequence diagram SeatAll ↔ Scout over A2A, decision-log entry), README (`XAI_API_KEY`, `XAI_MODEL`, `SCOUT_URL`, `make scout`), DATA_MODEL and ERD, ROLLOUT_PLAN, CLAUDE.md; a live run with a real key.

## 6. Reuse

`apps/fake_booking` layout, Makefile targets and service-key guard (template for `apps/scout`) · `booking_provider.py` (external-service client pattern) · `plan_store.record_options` / `save_options` · `runner._places_from_tool` / `_step_for_tool` · `agent_runner._options_card` / `_plan_options_card` · `GroupChatScreen.OptionsCard` · the scripted-model harness in `tests/db/test_plan_memory.py`.

## 7. Risks and how they are handled

| Risk | Handling |
|---|---|
| Hallucinated events | Only cited `https` URLs are kept; the source link is always shown |
| Prompt injection from web/X text | Only structured, length-capped fields are used; never fed back as instructions |
| Privacy | Aggregates only in the brief; no names or individual preferences leave SeatAll |
| Cost and latency | At most 2 rounds, a cooldown, a 40 s timeout. The conversation lock means a slow call delays that chat, hence the immediate "asking the scout" line |
| A2A SDK churn | Pin the version, follow the current docs, spike first |
| New vendor key | `XAI_API_KEY` is paid and per account; nothing else breaks without it |
| Tool-call budget | `search_events` counts toward the 15 tool-call rounds per turn |

## 8. Verification

- `make test` (booking, API and scout) green and `tsc --noEmit` clean.
- Migration `0006` up and down on `seatall_test` (never `migrate-redo` on the dev database).
- A2A smoke test: fetch the Scout's Agent Card, send a message, see the task complete and the `input-required` path.
- Live (needs the key), in a **new throwaway group**: "@SeatAll what's happening Saturday in Chicago for the three of us?" shows the system line, the exchange card with sources, and event cards with Vote and Get tickets. "Book the first one" is refused politely. Without the key the agent still answers with restaurants and says the scout is unavailable.
- Never run live tests in the team's own groups.

## 9. Out of scope

In-app ticket booking, Luma/Eventbrite integrations, proactive nudges, deployment (the key would live in Secret Manager at S13 and needs approval), merging to `master` before review.
