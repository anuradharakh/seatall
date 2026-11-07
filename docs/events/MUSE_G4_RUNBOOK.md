# G4 runbook: the Muse webhook on Cloud Run (needs Anu's approval)

**Status:** written 2026-11-06 (Alberto), **not run**. Step G4 of `MUSE_HOSTING_PLAN.md`. G1–G3 (the image, bucket mode,
`muse-pull`) are committed and tested locally. Nothing below has been created in GCP.

**What it creates** in the team project, region `us-central1`. All of it can be removed with the last section.

| What | Name | Access |
|---|---|---|
| Bucket | `<PROJECT>-muse-inbox` | private: uniform access, public access prevention; `muse/done/` files deleted after 90 days |
| Secret | `MUSE_WEBHOOK_TOKEN` | a new random 43-character token (not the test token used with ngrok) |
| Service account | `muse-webhook@<PROJECT>.iam.gserviceaccount.com` | create files in that bucket, read that one secret. Nothing else: no database, no other secret, no Vertex |
| Cloud Run service | `muse-webhook` | public URL (Muse can't sign in to Google; the token is the lock), at most 2 instances, 512 MiB, 30 s timeout, scales to zero |
| Pull access | Alberto's Google account | Storage Object User on that bucket only (read, move, delete files) |
| APIs | Cloud Run, Cloud Build, Artifact Registry, Secret Manager, Cloud Storage | `--source` builds the image with Cloud Build and keeps it in Artifact Registry (`cloud-run-source-deploy`) |

**Cost:** at our volume (a few deliveries a day), within the free tiers of Cloud Run, Cloud Storage, Secret Manager and
Cloud Build. `--max-instances 2` caps it if the URL is flooded.

Run from the repo root on `feature/muse-v2` (macOS terminal, or Git Bash on Windows), signed in with `gcloud auth login`.

## 0. Set the names and look first (read-only)

```bash
PROJECT=<the team project id>
REGION=us-central1
BUCKET="$PROJECT-muse-inbox"
SA="muse-webhook@$PROJECT.iam.gserviceaccount.com"
PULLER="user:<Alberto's Google account>"

gcloud config set project "$PROJECT"
gcloud services list --enabled --format="value(config.name)" | grep -E "run|cloudbuild|artifactregistry|secretmanager|storage"
gcloud storage buckets describe "gs://$BUCKET"          # expected: not found
gcloud secrets describe MUSE_WEBHOOK_TOKEN              # expected: not found (if it exists, use "versions add" in step 3)
gcloud iam service-accounts describe "$SA"              # expected: not found
```

## 1. APIs

```bash
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  secretmanager.googleapis.com storage.googleapis.com
```

## 2. The bucket

```bash
gcloud storage buckets create "gs://$BUCKET" --location="$REGION" --uniform-bucket-level-access --public-access-prevention
printf '%s' '{"rule":[{"action":{"type":"Delete"},"condition":{"age":90,"matchesPrefix":["muse/done/"]}}]}' > muse-lifecycle.json
gcloud storage buckets update "gs://$BUCKET" --lifecycle-file=muse-lifecycle.json && rm muse-lifecycle.json
```

## 3. The secret (the value is generated and stored without being shown)

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32), end='')" | \
  gcloud secrets create MUSE_WEBHOOK_TOKEN --replication-policy=automatic --data-file=-
```

## 4. The service account and its two permissions

```bash
gcloud iam service-accounts create muse-webhook --display-name="Muse webhook (Cloud Run)"
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member="serviceAccount:$SA" --role=roles/storage.objectCreator
gcloud secrets add-iam-policy-binding MUSE_WEBHOOK_TOKEN --member="serviceAccount:$SA" --role=roles/secretmanager.secretAccessor
```

## 5. Alberto's access for `muse-pull`

```bash
gcloud storage buckets add-iam-policy-binding "gs://$BUCKET" --member="$PULLER" --role=roles/storage.objectUser
```

## 6. Deploy

```bash
gcloud run deploy muse-webhook --source apps/events --region "$REGION" \
  --service-account "$SA" --allow-unauthenticated \
  --max-instances 2 --memory 512Mi --timeout 30 \
  --set-env-vars "MUSE_INBOX=gcs,MUSE_INBOX_BUCKET=$BUCKET,EVENTS_SECRETS=env" \
  --set-secrets "MUSE_WEBHOOK_TOKEN=MUSE_WEBHOOK_TOKEN:latest"
```

- `--source` uploads `apps/events` to Cloud Build. With no `.gcloudignore` it skips what `apps/events/.gitignore`
  lists, so `.env`, `.luma_tokens/`, `data/` and `.venv/` never leave the laptop; the image itself takes only the code
  (`.dockerignore`, checked in G1).
- The first `--source` deploy asks to create the Artifact Registry repository `cloud-run-source-deploy`: answer yes.
- `EVENTS_SECRETS=env`: the token arrives as a variable (`--set-secrets`), so the service never calls Secret Manager itself.
- If the build fails on a permission, the error names the missing role for the build's service account; grant only that.
- If the deploy says it **couldn't make the service public** (an organization policy blocks `allUsers`), stop and tell
  Alberto. Cloud Run's `--no-invoker-iam-check` is the usual way around it, but it's a separate decision.
- A bad setting (unknown `MUSE_INBOX`, no bucket) makes the new revision fail to start; the deploy reports it and no
  traffic moves to it.

## 7. Check it

```bash
URL=$(gcloud run services describe muse-webhook --region "$REGION" --format="value(status.url)")
curl -s "$URL/health"                                                                        # {"status":"ok"}
curl -s -o /dev/null -w "%{http_code}\n" -X POST "$URL/v1/inbox/not-the-token-not-the-token-not-the-token" -d x  # 401
gcloud run services logs read muse-webhook --region "$REGION" --limit 10                     # "muse delivery refused: invalid_token", no body
```

Then Alberto, with his own login (`gcloud auth application-default login`), from `apps/events`:

```bash
.venv/Scripts/python.exe -m scripts.muse_pull --bucket "$BUCKET" --dry-run                   # "0 delivery(ies) waiting"
```

The real delivery from Muse, and giving Muse the URL, are G5. The token for Muse's URL is read with
`gcloud secrets versions access latest --secret=MUSE_WEBHOOK_TOKEN`: it goes into Muse's webhook setting only, never into
chat, a doc or git. Muse's URL is `$URL/v1/inbox/<token>`.

## Changing the token later

```bash
python3 -c "import secrets; print(secrets.token_urlsafe(32), end='')" | gcloud secrets versions add MUSE_WEBHOOK_TOKEN --data-file=-
gcloud run services update muse-webhook --region "$REGION" --update-env-vars TOKEN_ROTATED="$(date +%Y%m%d%H%M)"   # a new revision reads the new version
```

Then update Muse's URL, and disable the old version (`gcloud secrets versions disable <n> --secret=MUSE_WEBHOOK_TOKEN`).

## Undo everything

```bash
gcloud run services delete muse-webhook --region "$REGION"
gcloud storage rm --recursive "gs://$BUCKET"
gcloud secrets delete MUSE_WEBHOOK_TOKEN
gcloud iam service-accounts delete "$SA"
```

(The built images stay in Artifact Registry `cloud-run-source-deploy` until deleted there; the APIs can stay enabled.)
