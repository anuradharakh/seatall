# SeatAll — Docs

Only docs that describe the system as it is, or work that is still open, live here. A plan is deleted once it is
fully built: what it decided goes into the reference docs below, and the full text stays in git history.

## Start here

The [README](../README.md) is the project overview. Its deep dives explain each part for a first-time reader:
[the product](deep-dives/HOW_IT_WORKS.md) · [the agent](deep-dives/AGENT.md) · [system](deep-dives/SYSTEM.md) ·
[booking](deep-dives/BOOKING.md) · [events](deep-dives/EVENTS.md) · [mood boards](deep-dives/MOOD_BOARDS.md) ·
[privacy](deep-dives/PRIVACY.md) · [results](deep-dives/RESULTS.md). To run it: [`GETTING_STARTED.md`](GETTING_STARTED.md).

## How the system works (reference)

| Doc | What it answers |
|---|---|
| [`ARCHITECTURE.md`](./ARCHITECTURE.md) | **Diagrams** and how the system fits together: services, the agent's contract, booking, availability, chat, plan lifecycle, data, deploy; decision log |
| [`DATA_MODEL.md`](./DATA_MODEL.md) | Every table and column; **source of truth for the schema** |
| [`ERD.md`](./ERD.md) | Entity relationship diagrams (Mermaid), following `DATA_MODEL.md` |
| [`MEMORY.md`](./MEMORY.md) | Persistent, short-term and long-term memory; privacy and retention |
| [`AGENT_DESIGN.md`](./AGENT_DESIGN.md) | The ReAct agent, the guardrails inside its tools, the **six design rules**, the prompt files, outing routing |
| [`BOOKING_SERVICE_DATA_MODEL.md`](./BOOKING_SERVICE_DATA_MODEL.md) | The booking service's own tables (schema `booking`) and what SeatAll keeps about a booking |
| [`QA_TEST_PLAN.md`](./QA_TEST_PLAN.md) | Happy path TEST_001 ("3 Girls"), scenarios A/B/C, RSVP / voting / booking cases, results log |
| [`events/`](./events/README.md) | The events service (`apps/events`): design, one-page architecture, testing checklist |

## Open work (plans)

| Doc | What is still open |
|---|---|
| [`ROLLOUT_PLAN.md`](./ROLLOUT_PLAN.md) | The working agreement and steps S0–S24; S3, S11, S13 (GCP) and S10 (team run) open |
| [`READINESS_PLAN.md`](./READINESS_PLAN.md) | From "coming soon" to tested: P7 acceptance (two-browser run) and open edge cases |
| [`BOOKING_SERVICE_ROLLOUT_PLAN.md`](./BOOKING_SERVICE_ROLLOUT_PLAN.md) | BK1–BK6 done; BK7 deploy and BK8 demo readiness wait for GCP approval |
| [`events/LUMA_CATEGORY_PLAN.md`](./events/LUMA_CATEGORY_PLAN.md) | Luma categories: L2 only if the rules leave too many wrong labels |

## Deploying to GCP (nothing run yet)

| Doc | What it answers |
|---|---|
| [`DEPLOYMENT_PLAN.md`](./DEPLOYMENT_PLAN.md) | What runs where, phases 0–4, secrets, GitHub Actions, cost |
| [`DEPLOYMENT_CONFIG.md`](./DEPLOYMENT_CONFIG.md) | Every setting each service needs in production, and the gaps found in the code |
| [`DEPLOYMENT_RUNBOOK.md`](./DEPLOYMENT_RUNBOOK.md) | Phase 1 as copy-paste `gcloud` steps (placeholders only) |
| [`DEPLOYMENT_RUNBOOK_PHASES_2_3.md`](./DEPLOYMENT_RUNBOOK_PHASES_2_3.md) | Phase 2 (migrations on Cloud SQL) and Phase 3 (build, deploy, smoke test, rollback) |
| [`DEPLOYMENT_RUNBOOK_PHASE_4.md`](./DEPLOYMENT_RUNBOOK_PHASE_4.md) | Phase 4: the manual deploy workflow (Workload Identity Federation, migration jobs, gated rollout, rollback) |

`images/` holds the README screenshots, `diagrams/` the system picture.

**Key decisions (2026-10-07):** ReAct agent only (the legacy pipeline was removed 2026-10-11) · group chat in scope · Postgres only (Cloud SQL), no Firestore · one environment (GCP prod), proven locally first · web app, serverless where possible, in-app alerts · group admin + plan organizer · advisory voting (most-voted option gets the organizer's Book button) · `friends` table (one-sided adds, no request flow; admin creates groups from friends) · every build step reviewed and approved by Anu before commit.

**Team inputs (kept out of git):** `Seatall_Data_Inputs_v9.xlsx` (data inventory and decisions), `User Case Scenarios.xlsx`, Figma "SeatAll UX Design" ver3.
