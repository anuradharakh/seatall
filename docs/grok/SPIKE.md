# Spike results (2026-10-11)

Goal: find out cheaply whether two agents talking over A2A is feasible before building the Scout service. Code for the spike was throwaway (not committed); the facts are below.

## 0.1 Does the A2A library fit our stack? **Pass**
- `a2a-sdk` **1.2.2** installs into the API's Python 3.12 environment without upgrading or downgrading anything we already use (a dry run first, then a real install). FastAPI 0.143, Starlette 1.7, Pydantic 2.14, LangGraph 1.2 and httpx 0.28 stay as they were. The API still imports and starts.
- New small dependencies: `aiologic`, `culsans`, `json-rpc`, `wrapt`, `httpx-sse`.

## 0.2 Do a server and a client talk? **Pass**
A hello-world "Events Scout" server (about 40 lines) and a client:
- The server publishes its **Agent Card** at `/.well-known/agent-card.json` (name, description, skills, JSON-RPC interface, streaming capability).
- Turn 1: the client sends "find live music in Chicago" (no date). The server moves the task to **`input-required`** (state 6) and asks "Which date should I search?".
- Turn 2: the client answers "this Saturday" on the same task. The server finishes the task (**`completed`**, state 3) with an **artifact** ("3 events found for…").
- The task's **history** holds the whole conversation in order (user, agent status messages, the question, the answer), which is exactly what the chat's "agent exchange" card needs.
- API notes for building it (SDK 1.x, easy to get wrong from 2025 tutorials):
  - server: `AgentExecutor.execute(context, event_queue)` with a `TaskUpdater`; `DefaultRequestHandler(agent_executor, task_store, agent_card)`; routes `create_agent_card_routes(card) + create_jsonrpc_routes(handler, rpc_url="/")` in a Starlette app;
  - card: `AgentCard(supported_interfaces=[AgentInterface(url, protocol_binding="JSONRPC", protocol_version="1.0")], capabilities=..., skills=[...])`;
  - client: `await create_client(url, client_config=ClientConfig(streaming=False))`, then `client.send_message(SendMessageRequest(message=...))`; the message **must have the user role** (`Role.ROLE_USER`) or the server answers "Message must be from a user"; to continue a task set `task_id` and `context_id` on the next message.

## 0.3 Can a LangGraph tool call an A2A server? **Pass**
A synchronous LangChain `@tool` that runs the async client with `asyncio.run(...)` works both called directly and from a worker thread (how LangGraph runs sync tools). It returns the task state, the question and the history. No special adapter is needed.

## 0.4 Does Grok return cited events? **Not yet tested**
Needs an `XAI_API_KEY` (paid, per account). To run once the key is in `apps/api/.env`: call the xAI Responses API with `web_search` and `x_search` for "events in Chicago this Saturday" and record the working model name, latency (target under 40 s), cost per call, whether citations come back, and how reliably it returns JSON. If it fails, fall back to a direct Grok call without the A2A wrapper.

## Verdict
Steps 0.1–0.3 pass, so building the Scout as an A2A service is feasible. The only open question is Grok itself (0.4). Until we have the key, steps 1 and 2 can be built and tested with a faked Grok response.
