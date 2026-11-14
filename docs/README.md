# SeatAll — Design Docs

| Doc | What it answers | Status |
|---|---|---|
| [`ARCHITECTURE.md`](./ARCHITECTURE.md) | **Diagrams** and how the system fits together: services, the agent's contract, booking, availability, chat, plan lifecycle, data, deploy; decision log | Current (2026-10-11) |
| [`DATA_MODEL.md`](./DATA_MODEL.md) | Every table and column (type, required, default, constraints), architecture decisions for storage, login, chat, memory | Current — **source of truth for the schema** |
| [`ERD.md`](./ERD.md) | Entity relationship diagrams (Mermaid) | Current, follows `DATA_MODEL.md` |
| [`MEMORY.md`](./MEMORY.md) | Persistent, short-term and long-term memory; privacy and retention | Current |
| [`BOOKING_SERVICE_DATA_MODEL.md`](./BOOKING_SERVICE_DATA_MODEL.md) | The demo booking service's own tables (schema `booking`), invariants, and what SeatAll keeps about a confirmed booking | **Approved 2026-10-10** |
| [`BOOKING_SERVICE_ROLLOUT_PLAN.md`](./BOOKING_SERVICE_ROLLOUT_PLAN.md) | Steps BK1–BK8 to make the booking service durable and wire it into SeatAll | BK1–BK6 done; BK7–BK8 wait for GCP approval |
| [`AGENT_DESIGN.md`](./AGENT_DESIGN.md) | ReAct vs deterministic; guardrails inside the agent's tools | Current |
| [`DEPLOYMENT_PLAN.md`](./DEPLOYMENT_PLAN.md) | How SeatAll goes onto GCP: what runs where, blockers, phases (0 repo-only CI and containers, 1 foundations, 2 database, 3 services, 4 delivery pipeline), secrets, GitHub Actions and what it costs | Plan; Phase 0 in the repo, nothing in GCP |
| [`DEPLOYMENT_RUNBOOK.md`](./DEPLOYMENT_RUNBOOK.md) | Phase 1 as copy-paste `gcloud` steps: look first, APIs, registry, one service account per service, secrets, a KMS key, Cloud SQL. Placeholders only, safe to publish | Written; nothing run |
| [`DEPLOYMENT_CONFIG.md`](./DEPLOYMENT_CONFIG.md) | Every setting each service needs in production (secret or plain, which name the code reads) and ten gaps found by reading the code (booking cannot be private yet, nudges have no job, missing secrets, ...) | Written from the code; nothing run |
| [`DEPLOYMENT_RUNBOOK_PHASES_2_3.md`](./DEPLOYMENT_RUNBOOK_PHASES_2_3.md) | Phase 2 (migrations on the empty Cloud SQL through the Auth Proxy) and Phase 3 (build and push images, deploy booking, API, web, jobs, private tunnels, smoke test, rollback) as copy-paste steps | Written; nothing run |
| [`events/README.md`](./events/README.md) | The events service (`apps/events`): five sources (SeatGeek, Choose Chicago, Grok/X, Luma, Muse) into one deduplicated `seatall_events` table, mood search by embeddings, read-only access for the app. Design, build plan, diagrams | Built and tested locally on branch `events`; not deployed |
| [`ROLLOUT_PLAN.md`](./ROLLOUT_PLAN.md) | Step-by-step build plan, laptop → prod, review-and-approve workflow | Current |
| [`QA_TEST_PLAN.md`](./QA_TEST_PLAN.md) | Happy path TEST_001 ("3 Girls"), acceptance scenarios A/B/C, P0/P1 cases, group chat cases, results log | Current |
| [`PRODUCTION_PLAN.md`](./PRODUCTION_PLAN.md) | — | Retired (see `ROLLOUT_PLAN.md`) |

**Key decisions (2026-10-07):** ReAct agent only (the legacy pipeline was removed 2026-10-11) · group chat in scope · Postgres only (Cloud SQL), no Firestore · one environment (GCP prod), proven locally first · web app, serverless where possible, in-app alerts · group admin + plan organizer · advisory voting (most-voted option gets the organizer's Book button) · `friends` table (one-sided adds, no request flow; admin creates groups from friends) · every build step reviewed and approved by Anu before commit.

**Team inputs:** `Seatall_Data_Inputs_v9.xlsx` (data inventory and decisions), `User Case Scenarios.xlsx`, Figma "SeatAll UX Design" ver3.
