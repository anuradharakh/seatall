# Deploying SeatAll on GCP: Phase 1 runbook (foundations)

Companion to [`DEPLOYMENT_PLAN.md`](./DEPLOYMENT_PLAN.md). This is the copy-paste list for **Phase 1**: inventory, APIs, container registry,
service accounts, secrets, a KMS key and the Cloud SQL instance. **Nothing here has been run.** Each block says what it changes and how to check it.

**This file is written to be public.** It uses placeholders (`<PROJECT_ID>`) and never contains a secret value, a project number or a real address.
Keep your filled-in copy (real project id, account emails, passwords) out of git.

## 0. Before you start

- Run these yourself, in order, from a terminal where you are signed in as a person who is allowed to administer the project (`gcloud auth login`).
- Stop at the first error and read it; most later steps assume the earlier ones worked.
- Nothing is public yet: do **not** create a public service or open the database to the internet before S12 (login) exists.

```bash
export PROJECT_ID=<PROJECT_ID>
export REGION=us-central1                      # the same region as the existing secrets
gcloud config set project "$PROJECT_ID"
gcloud config get-value project                # check: prints your project id
```

## 1. Look first (read-only, changes nothing)

We do not know what already exists in the project. Run these and keep the output for yourself.

```bash
gcloud services list --enabled
gcloud sql instances list
gcloud run services list --region "$REGION"
gcloud run jobs list --region "$REGION"
gcloud artifacts repositories list
gcloud iam service-accounts list
gcloud secrets list
gcloud billing projects describe "$PROJECT_ID"   # is billing on? (Cloud SQL and Cloud Run need it)
```

If a Cloud SQL instance named `seatall-db`, or a service account named below, already exists, skip that creation step and check what it holds.

## 2. Turn on the APIs

Changes: enables services (free to enable; you pay only for use).

```bash
gcloud services enable \
  run.googleapis.com sqladmin.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com cloudscheduler.googleapis.com cloudbuild.googleapis.com \
  iam.googleapis.com iamcredentials.googleapis.com aiplatform.googleapis.com cloudkms.googleapis.com
```

## 3. Container registry

```bash
gcloud artifacts repositories create seatall --repository-format=docker --location="$REGION" \
  --description="SeatAll images"
gcloud artifacts repositories list --location="$REGION"     # check
```

## 4. Service accounts (one per service)

Why separate: a leak in one service (the Muse webhook is reachable by URL) must not expose another's secrets. Four accounts:

| Account | Used by |
|---|---|
| `seatall-api` | the API and agent |
| `seatall-booking` | the booking service |
| `seatall-events` | the events ingest job and the Muse webhook |
| `seatall-deployer` | GitHub Actions, later (Phase 4) |

Never use the default Compute Engine account: it usually has broad Editor rights.

```bash
for sa in seatall-api seatall-booking seatall-events seatall-deployer; do
  gcloud iam service-accounts create "$sa" --display-name="$sa"
done

export SA_API="seatall-api@${PROJECT_ID}.iam.gserviceaccount.com"
export SA_BOOKING="seatall-booking@${PROJECT_ID}.iam.gserviceaccount.com"
export SA_EVENTS="seatall-events@${PROJECT_ID}.iam.gserviceaccount.com"
export SA_DEPLOYER="seatall-deployer@${PROJECT_ID}.iam.gserviceaccount.com"
```

Project-level roles (only what each needs):

```bash
bind() { gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$1" --role="$2" --condition=None >/dev/null; }

for sa in "$SA_API" "$SA_BOOKING" "$SA_EVENTS"; do bind "$sa" roles/cloudsql.client; done   # connect to Cloud SQL
for sa in "$SA_API" "$SA_EVENTS"; do bind "$sa" roles/aiplatform.user; done                 # Gemini and embeddings on Vertex AI
```

Check: `gcloud projects get-iam-policy "$PROJECT_ID" --flatten=bindings --filter="bindings.members:serviceAccount:seatall-" --format="table(bindings.role,bindings.members)"`

### What was actually granted (2026-11-16)

The project owners did not give anyone Owner. They granted these directly:

| Who | What |
|---|---|
| `seatall-deployer` | Cloud Run Admin and Artifact Registry Writer (project level), and Service Account User on the four runtime accounts |
| `seatall-api`, `seatall-booking`, `seatall-events`, `muse-webhook` (and the default Compute and Workbench accounts) | Secret Manager Secret Accessor, **project-wide** |
| `seatall-api`, `seatall-booking`, `seatall-events` | Cloud Datastore User (Firestore): not needed, we use Postgres only |
| the person deploying | Service Account Token Creator on `seatall-deployer`: deploy as it with `--impersonate-service-account` (Phase 3) |

Requested and still to be granted: **Cloud SQL Client** (the API, booking and events accounts, and the person running the migrations), **Vertex AI User** (API and events),
**Cloud KMS CryptoKey Encrypter/Decrypter** on the `calendar-tokens` key (API) and **Cloud Scheduler Admin** (deployer). Until they are there the services cannot connect to the database or call Gemini.

So the `bind` commands above and the per-secret `allow` commands in section 5 are not run by us: the owners' grants replace them. They stay here as the least-privilege version.
The deployer's other roles come in Phase 4 ([`DEPLOYMENT_RUNBOOK_PHASE_4.md`](./DEPLOYMENT_RUNBOOK_PHASE_4.md)), when the deploy workflow is switched on.

## 5. Secrets: create them empty, then grant each service only its own

Names come from section 4 of the plan. Create the secret (empty), then add the value yourself; never type a value into a command that lands in your shell history.

```bash
for s in DATABASE_URL EVENTS_READER_DATABASE_URL BOOKING_DATABASE_URL BOOKING_API_KEY EVENTS_DATABASE_URL \
         EVENTS_ADMIN_DATABASE_URL XAI_API_KEY SEATGEEK_CLIENT_ID JEV_API_KEY GOOGLE_PLACES_API_KEY LUMA_OAUTH \
         SEATALL_OAUTH_STATE_SECRET GOOGLE_OAUTH_CLIENT_ID GOOGLE_OAUTH_CLIENT_SECRET; do
  gcloud secrets describe "$s" >/dev/null 2>&1 || gcloud secrets create "$s" --replication-policy=user-managed --locations="$REGION"
done

# add a value without it showing on screen or in history (repeat per secret)
read -rs VALUE; printf '%s' "$VALUE" | gcloud secrets versions add DATABASE_URL --data-file=-; unset VALUE

# two values are random strings you never need to see: generate them straight into Secret Manager
openssl rand -base64 48 | gcloud secrets versions add SEATALL_OAUTH_STATE_SECRET --data-file=-     # signs the calendar sign-in's state
openssl rand -base64 36 | gcloud secrets versions add BOOKING_API_KEY --data-file=-                 # the API sends it, the booking service requires it
```

`GOOGLE_OAUTH_CLIENT_ID` and `GOOGLE_OAUTH_CLIENT_SECRET` are the Google Calendar OAuth client (Google Cloud console, APIs & Services, Credentials). Leave them empty until you turn Calendar on;
the API starts without them and the Calendar connect button simply does not work yet. `SEATALL_OAUTH_STATE_SECRET` is **required**: in production the API refuses to start without it.

Who may read which secret:

```bash
allow() { gcloud secrets add-iam-policy-binding "$2" --member="serviceAccount:$1" --role=roles/secretmanager.secretAccessor >/dev/null; }

for s in DATABASE_URL EVENTS_READER_DATABASE_URL BOOKING_API_KEY JEV_API_KEY GOOGLE_PLACES_API_KEY \
         SEATALL_OAUTH_STATE_SECRET GOOGLE_OAUTH_CLIENT_ID GOOGLE_OAUTH_CLIENT_SECRET; do allow "$SA_API" "$s"; done
for s in BOOKING_DATABASE_URL BOOKING_API_KEY; do allow "$SA_BOOKING" "$s"; done
for s in EVENTS_DATABASE_URL XAI_API_KEY SEATGEEK_CLIENT_ID LUMA_OAUTH; do allow "$SA_EVENTS" "$s"; done

# the events job renews the Luma sign-in, so it may also write new versions of that one secret
gcloud secrets add-iam-policy-binding LUMA_OAUTH --member="serviceAccount:$SA_EVENTS" --role=roles/secretmanager.secretVersionAdder
```

`EVENTS_ADMIN_DATABASE_URL` (used only to run the events migrations) stays **empty**: Secret Accessor is granted project-wide, so any service could read a value put there.
Run the migrations from your own laptop with the admin URL in your shell environment (Phase 2), so a running service never holds database-admin rights.

Check: `gcloud secrets get-iam-policy BOOKING_API_KEY` lists exactly two service accounts.

## 6. A key for the calendar tokens (Cloud KMS)

The API stores each person's Google Calendar refresh token encrypted; in production the key lives in KMS (`SEATALL_KMS_KEY`).

```bash
gcloud kms keyrings create seatall --location="$REGION"
gcloud kms keys create calendar-tokens --keyring=seatall --location="$REGION" --purpose=encryption
gcloud kms keys add-iam-policy-binding calendar-tokens --keyring=seatall --location="$REGION" \
  --member="serviceAccount:$SA_API" --role=roles/cloudkms.cryptoKeyEncrypterDecrypter
```

A key and key ring cannot be deleted later (only their versions can be destroyed), so choose the names deliberately.

## 7. The database (Cloud SQL, PostgreSQL 16)

Changes: creates a billed instance (the main cost of the deployment; the smallest tier below is a starting point, not a measured need).

```bash
gcloud sql instances create seatall-db \
  --database-version=POSTGRES_16 --edition=ENTERPRISE --tier=db-custom-1-3840 --region="$REGION" \
  --backup-start-time=03:00 --enable-point-in-time-recovery --deletion-protection
gcloud sql databases create seatall --instance=seatall-db
```

Networking: the instance gets a public address but **no authorized networks**, so nothing can connect directly. Every connection goes through the
Cloud SQL Auth Proxy (from your laptop in Phase 2) or Cloud Run's built-in Cloud SQL connection (the services), and both are checked against IAM
(`roles/cloudsql.client`). A private-only instance (`--no-assign-ip` plus a VPC connection) is stricter but needs a VPC connector, and your laptop could
not reach it for the migrations; it is a reasonable later step. Do not add `0.0.0.0/0` to authorized networks.

Database users. Only two are made here; the other three roles (`booking_app`, `events_app`, `events_reader`) are created, with the password taken from
their connection URL, by the setup scripts in Phase 2, so do not create those with `gcloud`. Passwords are prompted, never typed into the command:

```bash
printf 'password for the built-in admin user postgres: '; read -rs PW; echo
gcloud sql users set-password postgres --instance=seatall-db --password="$PW"; unset PW      # used only for setup, from your own machine

printf 'password for seatall_app: '; read -rs PW; echo
gcloud sql users create seatall_app --instance=seatall-db --password="$PW"; unset PW        # the API's role
```

Choose the passwords for `booking_app`, `events_app` and `events_reader` now too (a password manager is fine), and put the full connection URLs into
their secrets from step 5. Phase 2 reads the passwords out of those URLs. `postgres` is the Cloud SQL admin (member of `cloudsqlsuperuser`); no service
ever gets its password.

Check: `gcloud sql instances describe seatall-db --format="value(state,settings.backupConfiguration.enabled)"` prints `RUNNABLE True`.

## 8. What to hand back

When Phase 1 is done, note (privately) the project id, region, instance connection name (`gcloud sql instances describe seatall-db --format="value(connectionName)"`),
and the four service-account addresses. Phase 2 (migrations on the empty database) starts from those.

## Undoing a step

| Step | Undo |
|---|---|
| APIs | `gcloud services disable <api>` |
| Registry | `gcloud artifacts repositories delete seatall --location="$REGION"` |
| Service accounts | `gcloud iam service-accounts delete <address>` |
| Secrets | `gcloud secrets delete <NAME>` |
| KMS key | not deletable; destroy its versions (`gcloud kms keys versions destroy`) |
| Cloud SQL | `gcloud sql instances delete seatall-db` (turn off deletion protection first: `gcloud sql instances patch seatall-db --no-deletion-protection`); take a backup before deleting anything with data |
