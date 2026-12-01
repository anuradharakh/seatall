# Deploying SeatAll on GCP: Phase 2 (database) and Phase 3 (services) runbook

Continues [`DEPLOYMENT_RUNBOOK.md`](./DEPLOYMENT_RUNBOOK.md) (Phase 1). Read [`DEPLOYMENT_CONFIG.md`](./DEPLOYMENT_CONFIG.md) first: it lists every setting
and the gaps found in the code (most are now fixed; the file says which). **Nothing here has been run.** Placeholders only (`<PROJECT_ID>`, `<CONNECTION_NAME>`); keep filled-in values out of git.
The `gcloud` flags are written from memory: when one is rejected, check it against Google's current reference before changing anything else.

Nothing in this runbook makes SeatAll public. Every service stays private and you test through authenticated tunnels (section 3.6); going public is a separate decision (end of 3.4).

---

# Phase 2: the database

Goal: the four schemas (`public`, `langgraph`, `booking`, `events`) and five roles exist on the **empty** `seatall-db`, created from your laptop through
the Cloud SQL Auth Proxy, so you see every error and no running service ever holds admin rights.

## 2.1 Connect

```bash
brew install cloud-sql-proxy                        # once
export PROJECT_ID=<PROJECT_ID>  REGION=us-central1
export CONN=$(gcloud sql instances describe seatall-db --format="value(connectionName)")

# in its own terminal tab, leave it running (it uses your gcloud login; your account needs roles/cloudsql.client, which Owner has)
cloud-sql-proxy "$CONN" --port 5433
```

From now on `localhost:5433` is the production database. **Every command below that touches it says so**; commands for your local database are not in this file.

## 2.2 Prepare as the admin (`postgres`)

Cloud SQL only lets its admin create extensions, and Postgres 15+ no longer lets ordinary roles create tables in `public`.

```bash
psql "host=127.0.0.1 port=5433 user=postgres dbname=seatall" <<'SQL'
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE EXTENSION IF NOT EXISTS citext;
GRANT ALL ON SCHEMA public TO seatall_app;
GRANT CREATE ON DATABASE seatall TO seatall_app;
SQL
```

Check: `\dx` lists `vector`, `pgcrypto`, `citext`. (The migrations say `CREATE EXTENSION IF NOT EXISTS`, which skips an extension that is already there; I have not
confirmed it skips without the privilege, so if the API migration still complains, run it as `postgres` once.)

## 2.3 Point the tools at production, and check before running anything

The apps read real environment variables first and `.env` files only for what is unset, so exporting these in a **new terminal** wins over any local file. Use the passwords
you chose in Phase 1 (type them with `read -rs`, not on the command line).

```bash
printf 'seatall_app: '; read -rs P_APP;     echo
printf 'booking_app: '; read -rs P_BOOKING; echo
printf 'events_app: '; read -rs P_EVENTS;  echo
printf 'events_reader: '; read -rs P_READER;  echo
printf 'postgres: '; read -rs P_ADMIN;   echo

export DATABASE_URL="postgresql+psycopg://seatall_app:${P_APP}@localhost:5433/seatall"
export BOOKING_DATABASE_URL="postgresql+psycopg://booking_app:${P_BOOKING}@localhost:5433/seatall"
export BOOKING_ADMIN_DATABASE_URL="postgresql+psycopg://postgres:${P_ADMIN}@localhost:5433/seatall"
export EVENTS_DATABASE_URL="postgresql+psycopg://events_app:${P_EVENTS}@localhost:5433/seatall"
export EVENTS_READER_DATABASE_URL="postgresql+psycopg://events_reader:${P_READER}@localhost:5433/seatall"
export EVENTS_ADMIN_DATABASE_URL="postgresql+psycopg://postgres:${P_ADMIN}@localhost:5433/seatall"
export EVENTS_ENV=prod BOOKING_ENV=prod
```

The URLs you store in Secret Manager for Cloud Run are **different**: they reach the database through the socket Cloud Run provides, e.g.
`postgresql+psycopg://booking_app:<password>@/seatall?host=/cloudsql/<CONNECTION_NAME>` (same password). Whether the code accepts that form has not been tried;
Phase 3 checks it on the first deploy.

Safety check: print where each tool would connect (host, port and database only, never the password):

```bash
for v in DATABASE_URL BOOKING_DATABASE_URL EVENTS_DATABASE_URL EVENTS_ADMIN_DATABASE_URL; do echo "$v -> $(printenv $v | sed 's/.*@//')"; done
```

All four must end in `localhost:5433/seatall`. If one does not, stop.

## 2.4 Run the migrations (from the repo root, same terminal)

```bash
# SeatAll's own tables, then the agent's memory tables
( cd apps/api && .venv/bin/python -m alembic upgrade head && .venv/bin/python -m alembic current \
  && .venv/bin/python -m scripts.setup_langgraph )

# booking service: creates role booking_app and schema booking (admin URL), then its migrations (its own role)
( cd apps/fake_booking && .venv/bin/python -m scripts.setup_database && .venv/bin/python -m alembic upgrade head && .venv/bin/python -m alembic current )

# events service: creates roles events_app and events_reader and schema events, then its migrations
( cd apps/events && .venv/bin/python -m scripts.setup_database && .venv/bin/python -m alembic upgrade head && .venv/bin/python -m alembic current )
```

(The booking and events virtualenvs are `apps/fake_booking/.venv` and `apps/events/.venv`; `make migrate` creates them. `make migrate` itself is for the local database only.)

Expected `alembic current`: the API at `0012_participant_seen_at` (check `ls apps/api/migrations/versions | tail -1`), events at `0008`.

## 2.5 Check, then back up

```bash
psql "host=127.0.0.1 port=5433 user=postgres dbname=seatall" -c '\dn' -c '\du' \
  -c "select schemaname, count(*) from pg_tables where schemaname in ('public','langgraph','booking','events') group by 1"
gcloud sql backups create --instance=seatall-db --description="after Phase 2 migrations"
```

The schemas `public`, `langgraph`, `booking`, `events` and the roles `seatall_app`, `booking_app`, `events_app`, `events_reader` must all be listed.

**Data.** Do not run `make seed` against production. It creates 12 invented people and demo groups. Production gets only the five people who sign in, created in 2.6.
(If you want a demo-only environment later, that is a separate decision.)

## 2.6 Create the five sign-in accounts (same terminal, proxy still running)

Alberto, Beste, Minhae, Anu and Sam sign in with their email and one shared password. The script creates them (with their private SeatAll chat and each other as friends)
and stores only the password's hash. Emails come from `apps/api/seed/accounts.local.json` (git-ignored: one real address per handle; it refuses `@example.com`).
`make prod-accounts` uses the project's Python (not the system one) and refuses to run unless `DATABASE_URL` is set in this shell, so it can never fall back to your local database.

```bash
make prod-accounts ARGS=--dry-run      # shows the database and the five emails, changes nothing
```

The database line must say `localhost:5433/seatall` and the emails must be the real ones. Then run it for real: it asks you to type the database name, then the password twice
(12 or more characters; it never reads `.env`, so the local dev password cannot slip in). Keep that password in your password manager and share it with the team in a direct message,
never in git or a group channel.

```bash
make prod-accounts
```

It is safe to run again: a new password or email only updates that account, and a new password signs that person out everywhere. Back up again afterwards if you like (2.5).

```bash
unset P_APP P_BOOKING P_EVENTS P_READER P_ADMIN DATABASE_URL BOOKING_DATABASE_URL BOOKING_ADMIN_DATABASE_URL EVENTS_DATABASE_URL EVENTS_READER_DATABASE_URL EVENTS_ADMIN_DATABASE_URL
```

Then close the terminal. Undo: `gcloud sql instances restore-backup` or, for an empty database, drop and recreate it (`gcloud sql databases delete seatall --instance=seatall-db`).

---

# Phase 3: the services

Order: booking, API (it serves the web app too), jobs. Everything private. About 20 minutes plus build time.

**Deploy as the deployer.** The project owners did not give the person deploying Owner or Cloud Run rights. They allowed acting as `seatall-deployer` (Token Creator), which holds Cloud Run Admin and
Artifact Registry Writer. Every command below that creates or changes something carries `$IMP`:

```bash
export SA_DEPLOYER="seatall-deployer@${PROJECT_ID}.iam.gserviceaccount.com"
export IMP="--impersonate-service-account=${SA_DEPLOYER}"
gcloud auth print-access-token $IMP >/dev/null && echo "can act as the deployer"      # check
```

Cloud Run Admin includes setting who may call a service, so the invoker grants below, and making the API public, also go through `$IMP`. Reading things (`describe`, `logs`) works as yourself.
The services also need the roles listed in `DEPLOYMENT_RUNBOOK.md` section 4 ("Still to be granted": Cloud SQL Client, Vertex AI User, the KMS key, Cloud Scheduler Admin): a 403 on the database or on Gemini means one is missing.

## 3.1 Build and push the images

On an Apple-silicon Mac, build for `linux/amd64`, or Cloud Run will not start the image.

```bash
gcloud auth configure-docker "${REGION}-docker.pkg.dev"
# if a push is refused, log Docker in as the deployer instead:
#   gcloud auth print-access-token $IMP | docker login -u oauth2accesstoken --password-stdin "${REGION}-docker.pkg.dev"
export TAG=$(git rev-parse --short HEAD)
export REPO="${REGION}-docker.pkg.dev/${PROJECT_ID}/seatall"

# the API image also builds the web app, so it is built from the REPO ROOT (it needs apps/api and apps/mobile) and takes longer
docker build --platform linux/amd64 -f apps/api/Dockerfile -t "$REPO/api:$TAG" . && docker push "$REPO/api:$TAG"

for svc in booking:apps/fake_booking events:apps/events; do
  name=${svc%%:*}; dir=${svc##*:}
  docker build --platform linux/amd64 -t "$REPO/$name:$TAG" "$dir" && docker push "$REPO/$name:$TAG"
done
```

There is no separate web image: the web app is inside the API image.

## 3.2 Booking service

```bash
export SA_BOOKING="seatall-booking@${PROJECT_ID}.iam.gserviceaccount.com"
export SA_API="seatall-api@${PROJECT_ID}.iam.gserviceaccount.com"

gcloud run deploy seatall-booking $IMP --region "$REGION" --image "$REPO/booking:$TAG" \
  --service-account "$SA_BOOKING" --add-cloudsql-instances "$CONN" \
  --set-env-vars BOOKING_ENV=prod,BOOKING_DB_POOL_SIZE=2,BOOKING_DB_MAX_OVERFLOW=1 \
  --set-secrets BOOKING_DATABASE_URL=BOOKING_DATABASE_URL:latest,BOOKING_API_KEY=BOOKING_API_KEY:latest \
  --min-instances 0 --max-instances 2 --no-allow-unauthenticated
```

`--no-allow-unauthenticated` makes it private: callers need a Google ID token. The API sends one when `BOOKING_PROVIDER_AUTH=google` is set (section 3.3; code in
`booking_provider.py`, gap 1 in `DEPLOYMENT_CONFIG.md`), in addition to its service key. Let the API's account call the service:

```bash
gcloud run services add-iam-policy-binding seatall-booking $IMP --region "$REGION" --member="serviceAccount:$SA_API" --role=roles/run.invoker
```

Fallback if the token cannot be made to work: redeploy booking with `--allow-unauthenticated` and leave `BOOKING_PROVIDER_AUTH` unset; the service key is then the only lock (a demo provider, but reachable by URL).

Check: `gcloud run services proxy seatall-booking --region "$REGION" --port 8090` in another tab, then `curl localhost:8090/health/ready` returns `{"status":"ready",...}`.

## 3.3 API and agent

```bash
export BOOKING_URL=$(gcloud run services describe seatall-booking --region "$REGION" --format="value(status.url)")

gcloud run deploy seatall-api $IMP --region "$REGION" --image "$REPO/api:$TAG" \
  --service-account "$SA_API" --add-cloudsql-instances "$CONN" \
  --no-cpu-throttling --min-instances 1 --max-instances 2 --timeout 3600 \
  --no-allow-unauthenticated \
  --set-env-vars "SEATALL_ENV=prod,GCP_PROJECT_ID=${PROJECT_ID},GCP_LOCATION=${REGION},BOOKING_PROVIDER_URL=${BOOKING_URL},BOOKING_PROVIDER_AUTH=google,SEATALL_KMS_KEY=projects/${PROJECT_ID}/locations/${REGION}/keyRings/seatall/cryptoKeys/calendar-tokens,LANGSMITH_TRACING=false,DB_POOL_SIZE=3,DB_MAX_OVERFLOW=2,SEATALL_CHECKPOINT_POOL_SIZE=3,SEATALL_STORE_POOL_SIZE=3" \
  --set-secrets "DATABASE_URL=DATABASE_URL:latest,EVENTS_READER_DATABASE_URL=EVENTS_READER_DATABASE_URL:latest,BOOKING_PROVIDER_KEY=BOOKING_API_KEY:latest,JEV_API=JEV_API_KEY:latest,GOOGLE_PLACES_API_KEY=GOOGLE_PLACES_API_KEY:latest,SEATALL_OAUTH_STATE_SECRET=SEATALL_OAUTH_STATE_SECRET:latest"
```

The four `*_POOL_*` settings keep each instance to about 16 database connections at worst (measured below the cap on a 60-request burst; see `DEPLOYMENT_CONFIG.md` gap 8 for the whole budget).
Why these flags: CPU always allocated and one instance minimum, because an agent run finishes after the HTTP response and the live-chat listener runs in the background; a one-hour timeout, because
the live chat is a long-lived stream. `SEATALL_OAUTH_STATE_SECRET` is created in Phase 1 (section 5); add `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` and `GOOGLE_OAUTH_REDIRECT_URI` when you turn Calendar on.
Leave `SEATALL_DEMO_TOOLS`, `SEATALL_ALLOW_USER_ID_PARAM` and `SEATALL_WEB_ORIGINS` unset.

**If the revision fails to deploy,** read its log first: in production the API checks its settings at start (`app/startup_checks.py`) and prints every missing one by name (never the value), for example
`EVENTS_READER_DATABASE_URL is not set`. Fix the setting and deploy again; the old revision keeps serving until a new one starts.

Check (private tunnel, nothing public):

```bash
# first, the real connection limit of the instance (through the proxy of 2.1); compare it with the budget in DEPLOYMENT_CONFIG.md gap 8
psql "host=127.0.0.1 port=5433 user=postgres dbname=seatall" -c 'show max_connections'
gcloud run services proxy seatall-api --region "$REGION" --port 8080          # leave running
curl -s localhost:8080/health            # {"status":"ok"}
curl -s localhost:8080/health/ready      # {"status":"ready","database":"ok"}  proves the socket URL and the database
gcloud run services logs read seatall-api --region "$REGION" --limit 50       # look for tracebacks
```

If `/health/ready` fails, the likely causes are the socket-form URL (section 2.3), a missing `--add-cloudsql-instances`, or a wrong password in the secret.

## 3.4 The web app (served by the API)

There is nothing to deploy: the API image contains the web app and serves it at the API's own address, so the page and the data share one address and the sign-in cookie works.
Open it through the tunnel from 3.3 (leave the tunnel running):

```bash
open http://localhost:8080          # use Chrome: the production cookie is Secure, which Chrome accepts on localhost and Safari does not
```

Sign in as one of the five (2.6), reload a deep link such as `/plans`, and check you stay signed in.

**Going public is a separate decision** (not a step here). When the smoke test (3.6) has passed and the team agrees, the change is one command: allow unauthenticated callers on `seatall-api`
(`gcloud run services add-iam-policy-binding seatall-api $IMP --region "$REGION" --member=allUsers --role=roles/run.invoker`). Before that, check: the five accounts exist with a strong password,
`SEATALL_DEMO_TOOLS`, `SEATALL_WEB_ORIGINS` and `SEATALL_ALLOW_USER_ID_PARAM` are unset, tracing is off, and the booking service is still private.

## 3.5 Jobs and schedules (events and nudges)

```bash
export SA_EVENTS="seatall-events@${PROJECT_ID}.iam.gserviceaccount.com"

# events: one job per task, same image; arguments after the image start with the Python module (the image's entrypoint is `python -m`)
gcloud run jobs create events-compile $IMP --region "$REGION" --image "$REPO/events:$TAG" \
  --service-account "$SA_EVENTS" --set-cloudsql-instances "$CONN" \
  --set-env-vars "GCP_PROJECT_ID=${PROJECT_ID},GCP_LOCATION=${REGION}" \
  --set-secrets "EVENTS_DATABASE_URL=EVENTS_DATABASE_URL:latest" --args="app.compile"
gcloud run jobs create events-ingest-seatgeek $IMP --region "$REGION" --image "$REPO/events:$TAG" \
  --service-account "$SA_EVENTS" --set-cloudsql-instances "$CONN" \
  --set-env-vars "GCP_PROJECT_ID=${PROJECT_ID},GCP_LOCATION=${REGION}" \
  --set-secrets "EVENTS_DATABASE_URL=EVENTS_DATABASE_URL:latest,SEATGEEK_CLIENT_ID=SEATGEEK_CLIENT_ID:latest" \
  --args="app.ingest,--source,seatgeek"

# the nudges (gap 2): the API image, another command
gcloud run jobs create seatall-triggers $IMP --region "$REGION" --image "$REPO/api:$TAG" \
  --service-account "$SA_API" --set-cloudsql-instances "$CONN" \
  --task-timeout 10m --max-retries 0 --parallelism 1 \
  --set-env-vars "SEATALL_ENV=prod,GCP_PROJECT_ID=${PROJECT_ID},GCP_LOCATION=${REGION},BOOKING_PROVIDER_URL=${BOOKING_URL},BOOKING_PROVIDER_AUTH=google,SEATALL_KMS_KEY=projects/${PROJECT_ID}/locations/${REGION}/keyRings/seatall/cryptoKeys/calendar-tokens,DB_POOL_SIZE=3,DB_MAX_OVERFLOW=2,SEATALL_CHECKPOINT_POOL_SIZE=3,SEATALL_STORE_POOL_SIZE=3" \
  --set-secrets "DATABASE_URL=DATABASE_URL:latest,BOOKING_PROVIDER_KEY=BOOKING_API_KEY:latest,JEV_API=JEV_API_KEY:latest,SEATALL_OAUTH_STATE_SECRET=SEATALL_OAUTH_STATE_SECRET:latest" \
  --command=python --args="-m,scripts.run_agent_triggers,once"
```

The nudges job is one pass (`once`) over every open group plan, then it exits. A pass that overlaps the next scheduled one is harmless: each nudge is claimed with a unique key, so it fires once
(`app/agents/triggers.py`). `--max-retries 0` because the next scheduled run is the retry.

Run each once by hand and read its log before scheduling anything:

```bash
gcloud run jobs execute events-compile $IMP --region "$REGION" --wait
gcloud run jobs execute events-ingest-seatgeek $IMP --region "$REGION" --wait     # SeatGeek: only after their terms are settled (plan section 2)
gcloud run jobs execute seatall-triggers $IMP --region "$REGION" --wait
```

**Schedules come last, and only for what is allowed.** A schedule runs a job as a service account. We reuse a runtime account (`seatall-api`, which runs this job's image anyway) as the
identity instead of making a new one: the project owner confirmed the deployer may act as it and may grant it Run Invoker on this one job.

```bash
gcloud run jobs add-iam-policy-binding seatall-triggers $IMP --region "$REGION" \
  --member="serviceAccount:${SA_API}" --role=roles/run.invoker
gcloud scheduler jobs create http seatall-triggers-every-5-min $IMP --location "$REGION" --schedule="*/5 * * * *" \
  --uri="https://run.googleapis.com/v2/projects/${PROJECT_ID}/locations/${REGION}/jobs/seatall-triggers:run" --http-method=POST \
  --oauth-service-account-email="${SA_API}"
```

The API account can then run that one job and nothing else new. If you would rather keep the identities apart, ask the owner for a separate invoker account.

Do not schedule the Choose Chicago, SeatGeek or Grok ingests until the event data terms are settled and, for Grok, a budget is agreed (it is paid per call). The Muse webhook
(`uvicorn webhook.main:app` from the events image, public by URL token) is a Phase 5 step after S12.

## 3.6 Smoke test and rollback

Smoke test, through the tunnels: open `http://localhost:8080` in Chrome, sign in as one of the five, send `@SeatAll hello`, check the reply, a vote and the plan screen. Then TEST_001 and scenarios A, B, C from
[`QA_TEST_PLAN.md`](./QA_TEST_PLAN.md).

**Roll back a service** (Cloud Run keeps old revisions):

```bash
gcloud run revisions list --service seatall-api --region "$REGION"
gcloud run services update-traffic seatall-api $IMP --region "$REGION" --to-revisions <PREVIOUS_REVISION>=100
```

**Roll back the database:** `gcloud sql backups list --instance=seatall-db`, then `gcloud sql backups restore <ID> --restore-instance=seatall-db`. A restore replaces the data, so only do it if the
current data does not matter.

**Stop the spending:** `gcloud run services update seatall-api --region "$REGION" --min-instances 0` (the agent's background work then pauses when idle), or delete a service/job. The database keeps
billing until stopped (`gcloud sql instances patch seatall-db --activation-policy=NEVER`) or deleted.

---

# What the first real run taught us (2026-11-30)

Phases 2 and 3 were run for real on `seatall-db`. Everything above works; these are the places where the plain steps are not enough. Read them before you start.

## Before Phase 2

- **Work in a shell where `gcloud config get-value project` is `spring-2026-seatall`.** A default project of another team made `gcloud run deploy` try to enable Cloud Run there. Set it once with `gcloud config set project spring-2026-seatall`, or add `--project` to every command. Never answer `y` to "enable the API?" for another project.
- **Start the proxy with `--gcloud-auth`** (`cloud-sql-proxy --gcloud-auth "$CONN" --port 5433`). Without it the proxy uses Application Default Credentials, which expire separately from `gcloud auth login` and fail with `invalid_rapt`.
- **Install `psql` on its own** (`brew install libpq`; it is not on the PATH, so call `/opt/homebrew/opt/libpq/bin/psql` or add that folder to the PATH) and use `PAGER=cat` so a long result does not sit in a pager.
- **Passwords are letters and digits only, 20 or more.** A `@`, `:`, `/`, `#`, `?` or `%` breaks the connection URL (`@` made Python try to resolve the host `2026@localhost`), and `%` also breaks Alembic's config.
- **An unset password variable becomes an empty string silently.** Write `${P_BOOKING:?empty}` in any command that puts a password into a URL: it stops with an error instead. (Without it the Secret Manager URLs were stored with no password and the service failed with `fe_sendauth: no password supplied`.)

## 2.4 on Cloud SQL

`postgres` on Cloud SQL is not a true superuser, so `CREATE SCHEMA … AUTHORIZATION <role>` is refused until it belongs to that role. After the setup script has created the role (it creates the role first, then fails at the schema), run once:

```bash
psql "host=127.0.0.1 port=5433 user=postgres dbname=seatall" -c 'GRANT booking_app TO postgres;'     # then the booking setup again
psql "host=127.0.0.1 port=5433 user=postgres dbname=seatall" -c 'GRANT events_app TO postgres;'      # then the events setup again
```

Both scripts can be re-run safely.

## 2.6 the accounts

If the sign-in says "Email or password is wrong" and the `users` table has no rows, `make prod-accounts` did not write to this database. Check with the masked query below (it prints two letters of each address) and re-run it with `DATABASE_URL` set.

```sql
select handle, left(email,2)||'***@'||split_part(email,'@',2) as email, (password_hash is not null) as has_password, status from users order by handle;
```

## Secrets

- **Never create a generated secret with a trailing newline.** `openssl rand … | gcloud secrets versions add` stores the newline; a header value with a newline is invalid, and the HTTP error message printed the value into the log. Use `openssl rand -base64 36 | tr -d '\n' | gcloud secrets versions add BOOKING_API_KEY --data-file=-`. Rotate by adding a version, disabling the old one, then giving both services a new revision (`gcloud run services update … --update-env-vars SOMETHING_REV=2`; a running instance keeps the value it started with).
- **A person's account cannot read secret values** (only the runtime service accounts can), so a wrong value cannot be checked from the laptop; check what the service logs instead. Booking's `/health/ready` now logs the error type and first line when it returns 503.
- A key can be copied from a local `.env` into Secret Manager without printing it: `sed -n 's/^NAME=//p' apps/events/.env | tr -d '\r\n" ' | gcloud secrets versions add NAME --data-file=- --project=…`.

## 3.5 events jobs and schedules, as built

One Cloud Run job per source, all from the events image, as `seatall-events`, no retries (a retry of a paid call would pay twice):

| Job | Arguments | Timeout | Schedule (Chicago) |
|---|---|---|---|
| `events-ingest-seatgeek` | `app.ingest --source seatgeek --limit 100` | 15 min | 05:00 daily |
| `events-ingest-choose-chicago` | `app.ingest --source choose_chicago` | 30 min (20 s pause between requests) | 05:30 daily |
| `events-ingest-luma` | `app.ingest --source luma`, `LUMA_TOKEN_STORE=gcp` | 30 min | 06:00 daily |
| `events-ingest-grok` | `app.ingest --source grok` (paid, $2.00 daily cap in the code) | 30 min | 06:30, paused until the xAI account has credit |

Each schedule is a Cloud Scheduler HTTP job that posts to `https://run.googleapis.com/v2/projects/<project>/locations/us-central1/jobs/<job>:run` as `seatall-events`, which holds Run Invoker on that one job. They are staggered because only one compile runs at a time. Do not build the job commands from shell variables in zsh (an unquoted variable is not split into words); write the flags out.

**Luma.** The token comes from one browser sign-in as the SeatAll Luma account. `scripts/luma_authorize` also reads the secret, which a person's account may not do; where only adding versions is allowed, use the same sign-in with a store that only writes (it keeps the entries of that run in memory and adds them as a new version of `LUMA_OAUTH`). The job renews the token and saves it back as a new version, so `seatall-events` needs Secret Version Adder on `LUMA_OAUTH`; ask the project owners for it, otherwise the job can fail once the saved token expires and the sign-in has to be repeated.

## Database encryption

`gcloud sql instances patch seatall-db --ssl-mode=ENCRYPTED_ONLY` (done 2026-11-30). The Cloud Run socket and the Auth Proxy already use TLS, so nothing changed for the services.
