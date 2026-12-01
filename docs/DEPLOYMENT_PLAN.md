# Deploying SeatAll on GCP: the plan

Status (2026-11-02): **a plan, nothing built in GCP.** Phase 0 (CI and container files) is in the repo; every later phase needs Anu's explicit approval
(working agreement 3). This extends `ROLLOUT_PLAN.md` S3, S11, S13 and `BOOKING_SERVICE_ROLLOUT_PLAN.md` BK7 with the events service, the pipeline and the
order of work. Target is one environment, GCP prod, proven locally first (decision in `CLAUDE.md`).

## 1. What runs where

| Piece | Where | Public? | Notes |
|---|---|---|---|
| Web app (Expo, exported as static files) | **Inside the API image**: `seatall-api` serves the build (`app/web_static.py`); no separate service | yes | Decided 2026-11-14. Two Cloud Run addresses are two sites to a browser, so the sign-in cookie would not reach the API; one address avoids that |
| API + agent (`apps/api`) | Cloud Run `seatall-api`, **CPU always allocated**, min 1 instance | yes | Agent runs finish after the HTTP response and the live-chat listener runs in the background |
| Booking service (`apps/fake_booking`) | Cloud Run `seatall-booking` | **no** (IAM only) | Called by the API with an ID token, plus its service key |
| Events ingest (`apps/events`) | Cloud Run **Job** `events-ingest` + Cloud Scheduler | no | fetch, compile, embed; the same code as `make ingest / compile / embed` |
| Muse webhook (`apps/events/webhook`) | Cloud Run `muse-webhook` | yes (token in the URL) | Replaces ngrok; scale to zero |
| Database | Cloud SQL for PostgreSQL 16 `seatall-db`, database `seatall`, pgvector on | no | Schemas `public`, `langgraph`, `booking`, `events`; roles `seatall_app`, `booking_app`, `events_app`, `events_reader` |
| Secrets | Secret Manager | no | See section 4 |
| Models | Vertex AI (Gemini, embeddings) through the service accounts | no | No API key |
| Images | Artifact Registry `seatall` | no | One image per service |

## 2. Blockers before a public URL (not GCP work)

1. **S12 login: done in code** (email and one shared password, cookie sessions, every route reads the cookie; the old `user_id` URL parameter is off in production). What remains is creating the five accounts in Cloud SQL (`scripts.create_accounts`, runbook 2.6) and the deliberate decision to make `seatall-api` public.
2. **S10.** The team's own two-browser run is still open.
3. **Event data terms.** Permission from Choose Chicago and SeatGeek's storage terms are open: keep those two sources out of the scheduled production ingest until settled (Grok, Luma and Muse have no such blocker; Grok costs money per call).
4. ~~Seeded demo people or real accounts~~ Decided: real accounts only (the five people who sign in). Do not run `make seed` against production.

## 3. Phases

**Phase 0: repo only, no GCP (done in this branch).** `.github/workflows/ci.yml` (tests on every PR), Dockerfiles for the API (which also builds and contains the web app; build it from the repo root), the booking service and the events job/webhook, ignore files, this document.

**Phase 1: GCP foundations (needs approval).** First a read-only inventory (`gcloud auth login`; list services, instances, repositories, accounts). Then: enable the APIs (Run, Cloud SQL Admin, Artifact Registry, Secret Manager, Scheduler, Cloud Build, IAM Credentials); Artifact Registry repository; one service account per service with only what it needs (API: Cloud SQL Client, Secret Accessor on its secrets, Vertex User, invoker of booking; booking: Cloud SQL Client; events job: Cloud SQL Client, Secret Accessor, Vertex User, Secret Version Adder on `LUMA_OAUTH`); Cloud SQL instance (smallest size that passes the tests, backups and point-in-time recovery on, pgvector enabled); secrets created empty.

**Phase 2: database (S3 then S11, approval).** Run the migrations on an **empty** production database as a one-off Cloud Run job (`alembic upgrade head` for the app, booking and events, `scripts/setup_langgraph.py`, the role and schema scripts). Then create the five accounts (`scripts.create_accounts`), S11: backup, migrate, TEST_001 and scenarios A, B, C pass against prod.

**Phase 3: services (S13 and BK7, approval).** Deploy booking (private), then the API (CPU always allocated; it serves the web app too), then the events job and the Muse webhook. Smoke test through the real URLs. Write the rollback: redeploy the previous image tag (Cloud Run keeps revisions), restore the database from the backup.

**Phase 4: delivery pipeline (written, not enabled).** `.github/workflows/deploy.yml` and [`DEPLOYMENT_RUNBOOK_PHASE_4.md`](./DEPLOYMENT_RUNBOOK_PHASE_4.md): a manually started workflow that builds the images, runs the migrations as Cloud Run jobs, deploys each service with no traffic, checks `/health/ready` at a test address and only then moves traffic. It stays switched off (`DEPLOY_ENABLED`) until one manual deploy (Phase 3) has worked end to end. See section 5.

**Phase 5: events in production.** Run the ingest job by hand first; the daily Scheduler trigger only after the data terms are settled. Create the Muse URLs with `scripts.muse_show_urls` against the production database (they are shown once).

## 4. Secrets and settings

| Name | Used by | Where |
|---|---|---|
| `DATABASE_URL` (role `seatall_app`) | API | Secret Manager |
| `EVENTS_READER_DATABASE_URL` (role `events_reader`, SELECT on `seatall_events` only) | API | Secret Manager |
| `BOOKING_DATABASE_URL`, `BOOKING_API_KEY` | booking; the API sends the key | Secret Manager |
| `EVENTS_DATABASE_URL`, `EVENTS_ADMIN_DATABASE_URL` (migrations only) | events job, webhook | Secret Manager |
| `XAI_API_KEY`, `SEATGEEK_CLIENT_ID`, `JEV_API_KEY`, `GOOGLE_PLACES_API_KEY` | API / events job | already in Secret Manager |
| `SEATALL_OAUTH_STATE_SECRET` (random; required), `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` (when Calendar is turned on) | API | Secret Manager |
| `LUMA_OAUTH` (the SeatAll Luma sign-in; `LUMA_TOKEN_STORE=gcp`) | events job | create, then grant Secret Accessor and Secret Version Adder |
| Calendar token key (KMS, `SEATALL_KMS_KEY`) | API | Cloud KMS key |
| `GCP_PROJECT_ID`, `GCP_LOCATION`, `EVENTS_ENV=prod`, `SEATALL_ENV`, `BOOKING_PROVIDER_URL`, `BOOKING_PROVIDER_AUTH=google` (the API shows a Google ID token to the private booking service) | all / API | plain environment variables |

With `SEATALL_ENV=prod` the API checks its settings once at start (`app/startup_checks.py`) and refuses to start, naming every problem, if `EVENTS_READER_DATABASE_URL`, `SEATALL_OAUTH_STATE_SECRET`, `SEATALL_KMS_KEY`, `BOOKING_PROVIDER_URL` or `BOOKING_PROVIDER_KEY` is missing, or if `SEATALL_ALLOW_USER_ID_PARAM` or `SEATALL_DEMO_TOOLS` is on. A new Cloud Run revision that fails this check never takes traffic, so the old one keeps serving. No secret goes in an image or in git.

## 5. GitHub Actions

**Do we need a paid GitHub plan?** The repository is private. On GitHub Free a private repository gets **2,000 minutes a month of standard Linux runners**; our CI (about five jobs of a few minutes each) should use a small part of that. Check Settings, Billing for the account's plan. Workload Identity Federation costs nothing. One limit matters: **"required reviewers" on an environment (an approval click before deploy) is not available for private repositories on Free, Pro or Team**, only on Enterprise or for public repositories. So production deploys use a **manually started workflow** instead (`workflow_dispatch`, runnable only by people with write access, only from `master`).

| Stage | Workflow | When | GCP access |
|---|---|---|---|
| CI | `ci.yml` (in the repo) | every PR and push to `master` | none |
| Build and push images | `deploy.yml` (written, off until `DEPLOY_ENABLED`) | manual, on `master` | Workload Identity Federation: GitHub proves who it is to GCP, no key file is stored |
| Deploy to Cloud Run | same workflow | same run, after the images are pushed | a deployer service account that can only deploy these services |
| Migrations | same workflow, as a step before the new revision takes traffic | same run | Cloud SQL Client |

Order: CI now. CD only after one manual deploy has worked end to end (Phase 3) and the rollback is written. Costs to estimate before Phase 1 approval: the Cloud SQL instance (the main cost), the API's always-on CPU, Scheduler and Artifact Registry storage (small), Vertex embeddings (cents), Grok (per call; keep it manual).

## 6. Decisions still open

- Region (secrets are already in `us-central1`; use the same).
- The Muse webhook: a Cloud Run webhook, its service account (`muse-webhook`) and its token secret (`MUSE_WEBHOOK_TOKEN`) already exist in the project from the Muse work. Whether the events image replaces that service, or the existing one stays as it is, is decided with its owner before Phase 5. The deploy workflow never touches it.
- The Cloud SQL size and whether the instance is shared by all schemas (the current design) or split. The connection budget (about 70 at worst, `DEPLOYMENT_CONFIG.md` gap 8) must fit the tier's `max_connections`: check it with `show max_connections` once the instance exists.
- Who holds GCP admin rights, and who can start the deploy workflow.

## 7. What is not verified

My `gcloud` was not logged in when this was written, so **nothing about the project's current resources is known** (whether any Cloud SQL instance, Cloud Run service or repository exists).

Production-mode rehearsal of the API image (2026-11-14, local database, `SEATALL_ENV=prod`): with only the database set the container exits with code 3 and names the five missing settings; with the demo switch and the `user_id` switch left on it exits naming both (no value is ever printed); with everything set it starts, `/health` and `/health/ready` answer 200, `/docs`, `/openapi.json` and `/redoc` are 404, a page request gets the web app, `?user_id=` and the demo endpoint get 401, and the sign-in cookie is `HttpOnly; SameSite=lax; Secure`. The image runs as a non-root user with no `tests` folder. With `BOOKING_PROVIDER_AUTH=google` and no metadata server a booking call fails with "could not get a Google ID token" after about 3 s (`ProviderUnavailable`, no crash). **Not covered locally:** a real Cloud Run metadata server, so the token itself is first proven in Phase 3.

Web app inside the API image (2026-11-14): the image builds from the repo root, runs as a non-root user against the local database, and a browser signed in, reloaded a deep link (`/plans`) and stayed signed in with every request going to one address.

What was checked locally (2026-11-02): the three Dockerfiles build (API 837 MB, events 519 MB, booking 342 MB) and run: the API and booking answer `/health` and `/health/ready` with 200 against the local database, and the events image ran `app.compile` against it as a non-root user. The CI steps were rehearsed with the same commands on a clean database, with `apps/api/.env` and Google login hidden: events 266, booking 94 and API 869 tests pass (the web type check passes too). **The workflow itself has not run on GitHub**: the first run may show differences (runner versions, timing), so expect to fix a thing or two. Two findings from the rehearsal: the API's tests need a migrated and seeded app database and placeholder Google credentials (the agent's model is built at import time), and one booking test had gone stale after the brunch and lunch seatings landed (it asked for a table at 11:00; it now asks for 15:00).
