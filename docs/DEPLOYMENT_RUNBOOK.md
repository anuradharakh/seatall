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

The deployer's roles come in Phase 4, when the deploy workflow exists.

## 5. Secrets: create them empty, then grant each service only its own

Names come from section 4 of the plan. Create the secret (empty), then add the value yourself; never type a value into a command that lands in your shell history.

```bash
for s in DATABASE_URL EVENTS_READER_DATABASE_URL BOOKING_DATABASE_URL BOOKING_API_KEY EVENTS_DATABASE_URL \
         EVENTS_ADMIN_DATABASE_URL XAI_API_KEY SEATGEEK_CLIENT_ID JEV_API_KEY GOOGLE_PLACES_API_KEY LUMA_OAUTH; do
  gcloud secrets describe "$s" >/dev/null 2>&1 || gcloud secrets create "$s" --replication-policy=automatic
done

# add a value without it showing on screen or in history (repeat per secret)
read -rs VALUE; printf '%s' "$VALUE" | gcloud secrets versions add DATABASE_URL --data-file=-; unset VALUE
```

Who may read which secret:

```bash
allow() { gcloud secrets add-iam-policy-binding "$2" --member="serviceAccount:$1" --role=roles/secretmanager.secretAccessor >/dev/null; }

for s in DATABASE_URL EVENTS_READER_DATABASE_URL BOOKING_API_KEY JEV_API_KEY GOOGLE_PLACES_API_KEY; do allow "$SA_API" "$s"; done
for s in BOOKING_DATABASE_URL BOOKING_API_KEY; do allow "$SA_BOOKING" "$s"; done
for s in EVENTS_DATABASE_URL XAI_API_KEY SEATGEEK_CLIENT_ID LUMA_OAUTH; do allow "$SA_EVENTS" "$s"; done

# the events job renews the Luma sign-in, so it may also write new versions of that one secret
gcloud secrets add-iam-policy-binding LUMA_OAUTH --member="serviceAccount:$SA_EVENTS" --role=roles/secretmanager.secretVersionAdder
```

`EVENTS_ADMIN_DATABASE_URL` (used only to run the events migrations) is deliberately given to **no** service account: run the migrations as a
one-off job from your own account in Phase 2, so a running service never holds database-admin rights.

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
  --backup-start-time=03:00 --enable-point-in-time-recovery \
  --no-assign-ip --network=default          # private address only; see the note below
gcloud sql databases create seatall --instance=seatall-db
```

Note on networking: `--no-assign-ip` needs a private-services connection on the VPC, and Cloud Run then reaches the database through a VPC connector
or direct VPC egress. If that is more setup than you want for the first deploy, the alternative is Cloud Run's built-in Cloud SQL connection
(`--add-cloudsql-instances`), which uses the instance connection name over an authenticated socket and does not need a public IP either; decide in Phase 2.

Database users, one per role the code expects. Passwords are prompted, never typed into the command:

```bash
for u in seatall_app booking_app events_app events_reader; do
  read -rs -p "password for $u: " PW; echo
  gcloud sql users create "$u" --instance=seatall-db --password="$PW"; unset PW
done
```

Put each connection URL into its secret from step 5. pgvector is switched on per database with `CREATE EXTENSION vector;` (run by the migrations in Phase 2).
Role grants and schemas come from `apps/events/scripts/setup_database.py` and the booking setup script, not from here.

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
| Cloud SQL | `gcloud sql instances delete seatall-db` (turn off deletion protection first if set); take a backup before deleting anything with data |
