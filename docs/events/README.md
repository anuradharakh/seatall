# docs/events: the events service (five sources into one table, mood search)

Everything about the events work lives here (folder renamed from `docs/grok` on 2026-10-29). Code: `apps/events`, branch `events`. Nothing is deployed.

| File | What it is |
|---|---|
| [`DESIGN.md`](./DESIGN.md) | **The design**: sources, data model, ingest, compile and dedupe, retrieval and mood search, how SeatAll reads it (read-only role), safety, deployment on GCP |
| [`EVENTS_IMPLEMENTATION_PLAN.md`](./EVENTS_IMPLEMENTATION_PLAN.md) | **The build plan and status**: schema, adapter contract, the providers, steps E1 to E10 (section 7 is the current state) |
| [`TESTING.md`](./TESTING.md) | **A checklist for teammates testing the events**: what to run, what to look for in the chat, the plan, the % match and the moods, and what each source owner checks |
| [`PLAN.md`](./PLAN.md) | The original plan: research, options compared, the A2A spike (its A2A build is superseded by DESIGN.md; **A2A is not used**) |
| [`STEPS.md`](./STEPS.md) | The working checklist: every step, its gate (done when), and its status. Updated with each commit |
| [`SPIKE.md`](./SPIKE.md) | Results of the spike and the manual source checks (X, Choose Chicago, SeatGeek, Do312, Grok Bot, pricing) |
| [`ARCHITECTURE.md`](./ARCHITECTURE.md) | The design in one page, with diagrams |
| [`MUSE_V2_PLAN.md`](./MUSE_V2_PLAN.md) | Muse v2 (done 2026-11-04): one sender and one secret, format v1, Muse events `corroborated` |
| [`MUSE_HOSTING_PLAN.md`](./MUSE_HOSTING_PLAN.md) | The Muse webhook on GCP: Cloud Run and a bucket pulled locally now (G1–G5), straight to Cloud SQL later |
| [`MUSE_G4_RUNBOOK.md`](./MUSE_G4_RUNBOOK.md) | G4: the exact GCP commands (bucket, secret, service account, deploy), checks and undo; needs Anu's approval |

Rules: same as the main project (plan before code, tests pass, review, then commit; never push or touch GCP without approval; no keys or real emails in git). The xAI key goes in `apps/api/.env` and the events agent's own `.env`, never in a file that is committed.

Naming: the feature was first called the "Scout" (PLAN.md and SPIKE.md still use that name). On 2026-10-19 everything was renamed to **events**: folder `apps/events`, schema `events`, tool `search_events`, "events agent" in the chat. (`scout_venues` / Venue Scout on `master` is a different, older feature.)
