# Events Scout: step list

Legend: [ ] not started · [~] in progress · [x] done. Each step ends with tests passing and an approved commit.

## Step 0. Spike (can we do it?)
Gate: pass/fail answers recorded in [`SPIKE.md`](./SPIKE.md). Fail on 1 or 2 means fall back to a direct Grok call (no A2A wrapper).
- [x] 0.1 `a2a-sdk` installs next to our FastAPI / Starlette / LangGraph versions on Python 3.12
- [x] 0.2 A hello-world A2A server and client talk to each other: Agent Card, one task, an `input-required` question and an answer
- [x] 0.3 A LangGraph tool can call that server and read the task result and history
- [ ] 0.4 (waiting for an XAI_API_KEY) With a real `XAI_API_KEY`: Grok's Responses API with `web_search` + `x_search` returns events with citations for "Chicago this Saturday" (note model name, latency, cost, JSON reliability)

## Step 1. Scout service `apps/scout`
Gate: Agent Card served; a message produces a completed task with cited events, or an `input-required` question; tests pass with a faked xAI response.
- [ ] 1.1 Service skeleton (own venv, port 8100, `make scout`, `.env.example`, service key)
- [ ] 1.2 `scout_service.ask()` calling the xAI Responses API (strict JSON out)
- [ ] 1.3 Safety filter: keep only events with an `https` URL that is also in the citations; cap sizes; strip markup
- [ ] 1.4 A2A executor + Agent Card ("SeatAll Events Scout"), `input-required` when the brief lacks a date or area
- [ ] 1.5 Tests (faked xAI, SDK in-process client)

## Step 2. A2A client tool in the backend
Gate: the ReAct agent calls the Scout through `search_events` and gets events; missing key or service degrades to restaurants.
- [ ] 2.1 `app/services/scout_client.py` (fetch card, send message, answer `input-required` from the plan's facts, one follow-up, timeouts, cooldown)
- [ ] 2.2 `search_events` tool in `app/agents/tools.py` and `ALL_TOOLS`; prompt text; step label
- [ ] 2.3 Brief carries aggregates only (no names or individual preferences); test proves it
- [ ] 2.4 Tests with the scripted-model harness and a fake Scout

## Step 3. Events as plan options
Gate: events are saved as options with Vote; booking an event option is refused.
- [ ] 3.1 Migration `0006` (`plan_options.source` allows `scout`; `messages.card_type` allows `agent_exchange`), reversible
- [ ] 3.2 Generalise `save_options` (source + external id); event snapshot fields
- [ ] 3.3 `booking_flow` refuses event options
- [ ] 3.4 Tests

## Step 4. The visible conversation (web)
Gate: in a group chat, a user sees a "SeatAll is asking its events scout" line, then an exchange card with both agents' messages and sources, then event cards with Vote and Get tickets.
- [ ] 4.1 Tool returns the A2A task history as `exchange`; `agent_runner` posts the system line and saves the `agent_exchange` card before the reply
- [ ] 4.2 `AgentExchangeCard` in `GroupChatScreen.tsx` (avatars, bubbles, source chips, collapsible, task states)
- [ ] 4.3 `OptionsCard`: date, venue, **Get tickets**, no Book for events; same in the private chat
- [ ] 4.4 Tests and `tsc --noEmit`

## Step 5. Docs and a live check
Gate: documents updated; a live run in a new throwaway group works with a real key.
- [ ] 5.1 ARCHITECTURE (fourth service, SeatAll ↔ Scout sequence diagram, decision log), README (config, `make scout`), DATA_MODEL / ERD, ROLLOUT_PLAN, CLAUDE.md
- [ ] 5.2 Live run; results logged in `docs/QA_TEST_PLAN.md` section 7
- [ ] 5.3 PR to `master` for review
