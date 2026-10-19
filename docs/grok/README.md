# docs/grok: the Events Scout (two agents talking over A2A)

Everything about the Grok / A2A work lives here, on branch `grok-agent-integration`. Nothing here is on `master` yet.

| File | What it is |
|---|---|
| [`DESIGN.md`](./DESIGN.md) | **The current design**: sources, data model, ingest, hybrid retrieval, the Scout agent, how SeatAll uses it, safety, tests, open questions |
| [`EVENTS_IMPLEMENTATION_PLAN.md`](./EVENTS_IMPLEMENTATION_PLAN.md) | **The step-by-step build plan**: database schema, adapter contract, the three providers, ten steps with gates, stop points, status |
| [`PLAN.md`](./PLAN.md) | The original plan: research, options compared, the spike (the five-step build in it is superseded by DESIGN.md) |
| [`STEPS.md`](./STEPS.md) | The working checklist: every step, its gate (done when), and its status. Updated with each commit |
| [`SPIKE.md`](./SPIKE.md) | Results of the spike and the manual source checks (X, Choose Chicago, SeatGeek, Do312, Grok Bot, pricing) |
| [`ARCHITECTURE.md`](./ARCHITECTURE.md) | The design in one page, with diagrams |

Rules: same as the main project (plan before code, tests pass, review, then commit; never push or touch GCP without approval; no keys or real emails in git). The xAI key goes in `apps/api/.env` and the Scout's own `.env`, never in a file that is committed.
