# docs/grok: events (ingest from SeatGeek, Choose Chicago and X; search by a tool)

Everything about the events work lives here, on branch `grok-agent-integration`. Nothing here is on `master` yet.

| File | What it is |
|---|---|
| [`DESIGN.md`](./DESIGN.md) | **The current design**: sources, data model, ingest, hybrid retrieval, the search endpoint, how SeatAll uses it, safety, tests, open questions |
| [`EVENTS_IMPLEMENTATION_PLAN.md`](./EVENTS_IMPLEMENTATION_PLAN.md) | **The step-by-step build plan**: database schema, adapter contract, the three providers, ten steps with gates, stop points, status |
| [`PLAN.md`](./PLAN.md) | The original plan: research, options compared, the A2A spike (its A2A build is superseded by DESIGN.md; **A2A is not used**) |
| [`STEPS.md`](./STEPS.md) | The working checklist: every step, its gate (done when), and its status. Updated with each commit |
| [`SPIKE.md`](./SPIKE.md) | Results of the spike and the manual source checks (X, Choose Chicago, SeatGeek, Do312, Grok Bot, pricing) |
| [`ARCHITECTURE.md`](./ARCHITECTURE.md) | The design in one page, with diagrams |

Rules: same as the main project (plan before code, tests pass, review, then commit; never push or touch GCP without approval; no keys or real emails in git). The xAI key goes in `apps/api/.env` and the events agent's own `.env`, never in a file that is committed.

Naming: the feature was first called the "Scout" (PLAN.md and SPIKE.md still use that name). On 2026-10-19 everything was renamed to **events**: folder `apps/events`, schema `events`, tool `search_events`, "events agent" in the chat. (`scout_venues` / Venue Scout on `master` is a different, older feature.)
