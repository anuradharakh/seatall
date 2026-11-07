# Muse webhook on GCP: Cloud Run and a bucket now, Cloud SQL later: plan

**Status:** plan written 2026-11-06 (Alberto); G1–G3 committed; G4 runbook written (`MUSE_G4_RUNBOOK.md`), **waiting for Anu's approval**. Nothing created in GCP. Five steps, one local commit each,
each stops for "approved, commit". G1–G3 are code only. **G4 changes GCP and needs Anu's approval.**
Follows `MUSE_V2_PLAN.md` (one sender, format v1, corroborated; done).

## Why

Today Muse posts to the webhook on Alberto's laptop through ngrok. That works for a test, but:

- the laptop and ngrok must be running whenever Muse sends, or the delivery is lost (the 502 on 2026-11-04);
- on ngrok's free plan the address changes when ngrok restarts, and Muse has to be set up again.

Cloud Run gives one HTTPS address that never changes and is always up (it scales to zero between deliveries). But the
webhook writes to Postgres as it receives, and Cloud Run can't reach the Postgres on a laptop. Cloud SQL (S3 / S11) isn't
there yet, and moving only the webhook to it would not help: the app runs locally and would never see the events.

## Decision (2026-11-06)

| Topic | Decision |
|---|---|
| Now (**B**) | The webhook runs on Cloud Run. It checks the token and the format, then saves the body as a file in a private Cloud Storage bucket. `muse-pull`, run on a laptop, loads the bucket's files into the local database with the same code as today. |
| Later (**A**) | When Cloud SQL is set up (S11), the same service writes straight to the `events` schema (`MUSE_INBOX=db`, today's behaviour), and the bucket is retired. |
| One switch | `MUSE_INBOX` = `db` (default; local and plan A) or `gcs` (plan B). The image, the service, the secret and Muse's URL stay the same from B to A. |
| The token | Unchanged: `MUSE_WEBHOOK_TOKEN` in the URL (`/v1/inbox/<token>`) or as Bearer, from Secret Manager on Cloud Run. **A new random token before G4**; the short test token is never used on Cloud Run. |
| No database on Cloud Run in B | In `gcs` mode the service never opens a database connection. Refusals go to Cloud Run's logs (without their body), not to `muse_deliveries`. |

## How a delivery flows in B

```mermaid
flowchart LR
    MU["Muse"] -->|"POST /v1/inbox/&lt;token&gt;"| RUN["Cloud Run: muse-webhook<br/>MUSE_INBOX=gcs"]
    RUN -->|"token + format check, then save the body"| GCS[("Bucket: muse/inbox/")]
    RUN -.->|"202 queued, invalid_details"| MU
    LAP["Laptop: muse-pull"] -->|"read in time order"| GCS
    LAP -->|"save_delivery + compile (today's code)"| PG[("Local Postgres: events")]
    LAP -->|"move to muse/done/"| GCS
```

**The file** (`muse/inbox/<UTC time>-<8-character id>.json`, so names sort in time order):

```json
{"received_at": "2026-11-06T16:45:32Z", "content_type": "application/json", "user_agent": "...", "raw_body": "<the body as text>"}
```

**The reply in `gcs` mode** (202). The webhook runs the same format check (`payload.interpret`), so Muse still learns
about bad fields straight away:

```json
{"status": "queued", "delivery_id": "20261106T164532Z-1a2b3c4d", "events_queued": 4, "invalid_events": 0,
 "invalid_details": [], "queued_titles": ["..."], "message": "Queued 4 event(s); they show in the app after the next pull."}
```

New, updated and duplicate events are told apart at the pull, against the database, as today. If the bucket can't be
written, the reply is 503 `storage_unavailable`, so Muse knows the delivery was not kept and can send it again.

## Steps

### G1. A container for the events service (code only)
- `apps/events/Dockerfile`: `python:3.11-slim` (the version the events venv and its tests run on), `requirements.txt`,
  a non-root user, runs `uvicorn webhook.main:app --host 0.0.0.0 --port $PORT --no-access-log` (Cloud Run sets `PORT`,
  8080; no access log, because the URL carries the token and Cloud Run logs each request once already).
  One image for the events service, so the later Cloud Run Job `events-ingest` (`DESIGN.md` §10) can use it too.
- `apps/events/.dockerignore`: an allowlist (code, migrations, scripts, `requirements.txt`, `alembic.ini`); everything else,
  including `.env`, `.luma_tokens/`, `data/` and `tests/`, stays out. **No key ever goes into the image.**
- Check: `docker build` then `docker run` locally in `db` mode against the Docker Postgres
  (`EVENTS_DATABASE_URL` with `host.docker.internal`), a curl delivery lands and compiles. The existing tests still pass.

### G2. Inbox mode `gcs` (code only)
- `settings.py`: `MUSE_INBOX` (`db` | `gcs`, default `db`; anything else refuses to start) and `MUSE_INBOX_BUCKET`.
- `app/sources/muse/inbox.py`: a small bucket wrapper, so tests can use a fake. G2 needs only `save` (never overwrites:
  `if_generation_match=0`); listing, reading and moving to `done/` come with `muse-pull` in G3.
- `webhook/main.py`, in `gcs` mode:
  - the same checks in the same order (token 401 / 503, size 413, empty 400), logged without the body;
  - `interpret` for the reply's counts and `invalid_details`, then the file is saved; 503 `storage_unavailable` if that fails;
  - no database: the runtime builds no engine; the GET `/events` and `/deliveries` routes answer 404 (no database to read);
  - the settings are read at start-up, so an unknown `MUSE_INBOX`, `gcs` without a bucket, or no Google login stops the
    service before it takes traffic (on Cloud Run the bad revision never goes live).
- `requirements.txt`: `google-cloud-storage`.
- Tests (fake bucket): a good delivery writes one file with the body and the receive time, and the reply is 202 with the
  right counts; a bad, missing or short token writes nothing; a too-large or empty body writes nothing; a bucket failure
  gives 503; `db` mode is unchanged (the existing tests); in `gcs` mode no engine is created.

### G3. `muse-pull` (code only)
- `scripts/muse_pull.py` (`make muse-pull`; on Windows `.venv\Scripts\python.exe -m scripts.muse_pull`), with your own
  Google login (`gcloud auth application-default login`):
  - reads `muse/inbox/` in name order; for each file runs `interpret` (with the date it was received), `save_delivery`
    (the delivery row keeps the file's `received_at`) and moves the file to `muse/done/`;
  - one compile at the end (the compile lock already exists);
  - prints how many files and events, and stops at the first error with that file left in the inbox, so a re-run picks it up;
  - `--dry-run` lists what's waiting.
- Running it twice, or the same file twice, adds nothing new: Muse's `id` (or title + date) already decides what is a duplicate.
- `save_delivery` takes an optional `received_at` (today the database sets it). The webhook's db mode and the pull land a
  delivery through one function, `store.land`, so both read and save it the same way.
- If the pull stops after a file is landed but before it is moved, the next run lands it again: no new events, but the
  delivery is logged twice in `muse_deliveries` (accepted while it's a by-hand step; plan A removes the pull).
- Tests (fake bucket, test database): files load in time order and move to `done/`; a second run adds nothing; a failure
  leaves the file in the inbox; the delivery keeps the receive time; a v1 file compiles as `corroborated`.

### G4. Create it in GCP (**needs Anu's approval**; Anu or Alberto runs it)
The exact commands, checks, token change and undo: [`MUSE_G4_RUNBOOK.md`](./MUSE_G4_RUNBOOK.md).

In Anu's project and region (`<PROJECT>`, `<REGION>`, for example `us-central1`):

| What | Detail |
|---|---|
| Bucket | `<PROJECT>-muse-inbox`: private (uniform access, public access prevention on), lifecycle: delete `muse/done/` files after 90 days |
| Secret | `MUSE_WEBHOOK_TOKEN`, a new value from `python -c "import secrets; print(secrets.token_urlsafe(32))"`, never pasted into chat or git |
| Service account | `muse-webhook@<PROJECT>`: Storage Object Creator on the bucket only, Secret Accessor on that one secret only. No database, no other access |
| Service | `gcloud run deploy muse-webhook --source apps/events --region <REGION> --service-account muse-webhook@<PROJECT>.iam.gserviceaccount.com --allow-unauthenticated --max-instances 2 --memory 512Mi --timeout 30 --set-env-vars MUSE_INBOX=gcs,MUSE_INBOX_BUCKET=<PROJECT>-muse-inbox --set-secrets MUSE_WEBHOOK_TOKEN=MUSE_WEBHOOK_TOKEN:latest` (`--source` builds the Dockerfile with Cloud Build and keeps the image in Artifact Registry) |
| Pulling | Alberto's own Google account: Storage Object User on the bucket (read, and move files to `done/`) |
| APIs | Cloud Run, Cloud Build, Artifact Registry, Secret Manager, Cloud Storage (if not already on) |

`--allow-unauthenticated` is needed because Muse can't sign its requests with a Google identity; the token is the lock.
`--max-instances 2` caps the cost if someone floods the URL. Expected cost at our volume: within the free tiers
(Cloud Run, Cloud Storage, Secret Manager, Cloud Build); worth a budget alert on the project.

**Changing the token:** add a new secret version, then deploy a new revision (Cloud Run reads `latest` when an instance
starts), then update Muse.

### G5. Switch Muse over (no code; docs)
- Muse's webhook URL becomes `https://muse-webhook-<hash>-<region>.run.app/v1/inbox/<new token>`.
- A live test from Muse, then `muse-pull`; the events show in the app as `corroborated`. Stop using ngrok.
- Docs: the Muse README (run on Cloud Run, `muse-pull`), `DESIGN.md` §10 (the Muse webhook row and the approvals),
  `TESTING.md`, `EVENTS_IMPLEMENTATION_PLAN.md` (rows G1–G5).

## Later: plan A (with Cloud SQL, S11)

1. `events` migrations and the `events_app` role on Cloud SQL (part of S11).
2. Redeploy `muse-webhook` with `MUSE_INBOX=db`, `--add-cloudsql-instances <PROJECT>:<REGION>:seatall-db`, the secret
   `EVENTS_DATABASE_URL` (as `events_app`), and Cloud SQL Client for its service account; drop its bucket access.
3. A last `muse-pull` into Cloud SQL for anything still in the inbox, then delete the bucket and the pull permission.

Muse's URL and token don't change. Embeddings for mood search stay with the ingest job (`make embed` locally, the
`events-ingest` job on GCP); the webhook never embeds.

## Not in this plan

- Signed requests from Muse (HMAC of the body): only if Muse can sign; the token in the URL was decided 2026-11-03.
- Running `muse-pull` on a schedule: it is run by hand until plan A makes it unnecessary.
