# docs/events: the events service (five sources into one table, mood search)

Everything about the events work lives here (folder renamed from `docs/grok` on 2026-10-29). Code: `apps/events`, branch `events`. Nothing is deployed.

| File | What it is |
|---|---|
| [`DESIGN.md`](./DESIGN.md) | **The design**: sources, data model, ingest, compile and dedupe, retrieval and mood search, how SeatAll reads it (read-only role), safety, deployment on GCP |
| [`TESTING.md`](./TESTING.md) | **A checklist for teammates testing the events**: what to run, what to look for in the chat, the plan, the % match and the moods, and what each source owner checks |
| [`ARCHITECTURE.md`](./ARCHITECTURE.md) | The design in one page, with diagrams |
| [`LUMA_CATEGORY_PLAN.md`](./LUMA_CATEGORY_PLAN.md) | Fixing Luma's event categories: L0 + L1 built, L2 (a model labels each event) only if needed |

Rules: same as the main project (plan before code, tests pass, review, then commit; never push or touch GCP without approval; no keys or real emails in git). The xAI key goes in `apps/api/.env` and the events agent's own `.env`, never in a file that is committed.

Naming: the feature was first called the "Scout". On 2026-10-19 everything was renamed to **events**: folder `apps/events`, schema `events`, tool `search_events`, "events agent" in the chat. (`scout_venues` / Venue Scout on `master` is a different, older feature.)
